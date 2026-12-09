"""As sugestões da tela Automações: pedidos recorrentes de cada área, prontos para a pessoa ajustar e criar.

São modelos fixos, tirados dos pedidos de onboarding do DOC-MOCK §9 e dos casos de uso do mock. Cada pessoa recebe, de 3 a
6, os da área do cargo dela que ela consegue rodar: toda ferramenta que o pedido usa precisa estar liberada para o cargo.
O agente de cada sugestão é um que a pessoa executa e que tem essas ferramentas, escolhido como em
`POST /automacoes/interpretar`; sem um que combine, o agente geral.

Os textos não levam dado pessoal. Onde o pedido precisa de lojistas, os códigos são os do mock (`M00003`...), e a descrição
diz para a pessoa trocá-los pelos que ela acompanha.
"""

from dataclasses import dataclass

from ferramentas import catalogo
from sqlalchemy.orm import Session

from app import agenda, interpretar_automacao
from app.agentes_do_pedido import AgentesDoPedido
from app.permissoes import Acesso

MAXIMO_DE_SUGESTOES = 6
AREA_FINANCEIRO = "financeiro"
AREA_ATENDIMENTO = "atendimento"
SEGUNDA, SEXTA = 0, 4
AVISO_DOS_CODIGOS = "Troque os códigos de exemplo pelos lojistas que você acompanha."


@dataclass(frozen=True)
class Modelo:
    id: str
    area: str
    titulo: str
    descricao: str
    instrucao: str
    frequencia: str
    dias_semana: tuple[int, ...]
    hora: str
    ferramentas: tuple[str, ...]  # as que o pedido usa: o cargo precisa alcançar todas


# Dentro de cada área, a ordem é a prioridade: com mais de 6 possíveis, ficam as primeiras.
MODELOS = (
    Modelo(
        "cobranca-faturas-vencidas",
        AREA_FINANCEIRO,
        "Cobrança das faturas vencidas",
        f"Toda segunda, as faturas em atraso dos lojistas que você cobra. {AVISO_DOS_CODIGOS}",
        "Liste as faturas vencidas dos lojistas M00003, M00010 e M00013: para cada lojista, o código de cada fatura, o "
        "valor, os dias de atraso e o total em aberto. Diga quem tem o maior atraso e feche com a ordem em que vale "
        "cobrar.",
        agenda.SEMANAL,
        (SEGUNDA,),
        "09:00",
        ("listar_faturas_em_atraso",),
    ),
    Modelo(
        "contestacoes-perto-do-prazo",
        AREA_FINANCEIRO,
        "Contestações perto do prazo",
        f"Todo dia útil, os chargebacks e devoluções de Pix com o prazo de defesa chegando. {AVISO_DOS_CODIGOS}",
        "Confira os chargebacks e os pedidos de devolução de Pix dos lojistas M00002, M00006 e M00008 e liste os que "
        "têm menos de 5 dias para o prazo de defesa: lojista, código da contestação, prazo, dias que faltam, "
        "documentos que ainda faltam e valor retido.",
        agenda.DIAS_UTEIS,
        (),
        "08:30",
        ("listar_contestacoes_cliente",),
    ),
    Modelo(
        "liquidacoes-que-falharam",
        AREA_FINANCEIRO,
        "Liquidações que falharam",
        f"Todo dia útil, os depósitos que não bateram com a agenda. {AVISO_DOS_CODIGOS}",
        "Confira as liquidações dos últimos 7 dias dos lojistas M00001 e M00015 e liste as divergências: o dia, quanto "
        "a agenda mandava, quanto foi pago e a explicação. Quando o depósito falhou, diga o motivo.",
        agenda.DIAS_UTEIS,
        (),
        "09:00",
        ("conferir_liquidacoes",),
    ),
    Modelo(
        "acordos-esperando-aprovacao",
        AREA_FINANCEIRO,
        "Acordos esperando aprovação",
        "Todo dia útil, os acordos de renegociação que ainda esperam quem aprova.",
        "Liste os acordos com situação pendente_aprovacao: código, lojista, valor renegociado, número de parcelas e a "
        "alçada de quem aprova. Destaque os de dupla aprovação.",
        agenda.DIAS_UTEIS,
        (),
        "09:00",
        ("listar_acordos",),
    ),
    Modelo(
        "relatorio-semanal-de-receita",
        AREA_FINANCEIRO,
        "Relatório semanal de receita",
        "Toda sexta, o resultado da semana: receitas, perdas e a maior venda.",
        "Resuma a semana da Stone: receitas (MDR, aluguel e tarifas), perdas (inadimplência, concessões em acordos e "
        "chargebacks perdidos), o resultado e a maior venda do período. Diga a data de corte da base e use os valores "
        "como a ferramenta devolve.",
        agenda.SEMANAL,
        (SEXTA,),
        "17:00",
        ("resumir_receita_periodo",),
    ),
    Modelo(
        "taxa-de-chargeback-do-mes",
        AREA_FINANCEIRO,
        "Taxa de chargeback da Stone",
        "Toda segunda, a taxa de chargeback dos últimos meses e para onde ela vai.",
        "Mostre a taxa de chargeback da Stone mês a mês nos últimos 6 meses e diga se a tendência está subindo, caindo "
        "ou estável. Lembre que o limite de 1% vale para cada lojista, não para a empresa.",
        agenda.SEMANAL,
        (SEGUNDA,),
        "09:00",
        ("consultar_taxa_contestacao_mensal",),
    ),
    Modelo(
        "taxa-de-contestacao-dos-lojistas",
        AREA_FINANCEIRO,
        "Taxa de contestação dos lojistas",
        f"Toda segunda, quem passou do limite de 1% de contestação. {AVISO_DOS_CODIGOS}",
        "Consulte a taxa de contestação dos lojistas M00002, M00006 e M00010 e destaque os que passaram do limite de 1% "
        "do monitoramento, com a taxa de cada um.",
        agenda.SEMANAL,
        (SEGUNDA,),
        "09:00",
        ("consultar_taxa_contestacao_cliente",),
    ),
    Modelo(
        "saldo-retido-na-agenda",
        AREA_FINANCEIRO,
        "Saldo retido na agenda",
        f"Todo dia útil, quanto está retido ou bloqueado na agenda dos lojistas. {AVISO_DOS_CODIGOS}",
        "Consulte o saldo da agenda dos lojistas M00001 e M00015 e diga quanto está retido e quanto está bloqueado, com "
        "a data base. Destaque quem tem valor retido.",
        agenda.DIAS_UTEIS,
        (),
        "10:00",
        ("consultar_saldo_agenda",),
    ),
    Modelo(
        "fila-perto-do-prazo",
        AREA_ATENDIMENTO,
        "Chamados da minha fila perto do prazo",
        "Todo dia útil, o que da sua fila precisa de atenção primeiro.",
        "Liste os chamados abertos da minha fila que já estouraram o prazo ou vencem em até 2 dias, do mais urgente "
        "para o menos: protocolo, lojista, categoria, prioridade e dias em aberto. Diga quantos estão atrasados.",
        agenda.DIAS_UTEIS,
        (),
        "08:30",
        ("listar_meus_chamados",),
    ),
    Modelo(
        "lojistas-sem-contato-recente",
        AREA_ATENDIMENTO,
        "Lojistas sem contato recente",
        "Toda segunda, os lojistas da sua fila que estão sem resposta há dias.",
        "Pegue até 3 lojistas dos chamados da minha fila. Para cada um, veja a última mensagem do chamado aberto e "
        "liste os que estão sem mensagem há mais de 5 dias: lojista, protocolo, data da última mensagem e quem "
        "escreveu por último. Sugira qual vale procurar primeiro.",
        agenda.SEMANAL,
        (SEGUNDA,),
        "09:00",
        ("listar_meus_chamados", "consultar_historico_contato"),
    ),
    Modelo(
        "resumo-semanal-da-fila",
        AREA_ATENDIMENTO,
        "Resumo semanal da minha fila",
        "Toda sexta, como a sua fila fecha a semana e o que vence na próxima.",
        "Resuma a minha fila para a semana que vem: quantos chamados abertos, quantos com o prazo estourado e quais "
        "vencem nos próximos 5 dias úteis, com protocolo, lojista e prioridade.",
        agenda.SEMANAL,
        (SEXTA,),
        "16:30",
        ("listar_meus_chamados",),
    ),
    Modelo(
        "resumo-semanal-de-chamados",
        AREA_ATENDIMENTO,
        "Resumo semanal dos chamados",
        "Toda sexta, os chamados da equipe por fila: abertos, resolvidos e fora do prazo.",
        "Resuma a semana dos chamados por fila: quantos foram abertos, quantos foram resolvidos e quantos estouraram "
        "o prazo, destacando os críticos. Diga a data de corte da base.",
        agenda.SEMANAL,
        (SEXTA,),
        "17:00",
        ("resumir_volume_chamados",),
    ),
    Modelo(
        "notas-baixas-da-semana",
        AREA_ATENDIMENTO,
        "Notas baixas da semana",
        "Toda sexta, o que os lojistas reclamaram nas pesquisas de satisfação.",
        "Resuma a satisfação da semana: a média das notas e os comentários com nota 1 ou 2, agrupados por assunto "
        "(demora, maquininha, depósito), citando o chamado de cada comentário.",
        agenda.SEMANAL,
        (SEXTA,),
        "16:00",
        ("resumir_satisfacao",),
    ),
)


def sugestoes_da_pessoa(sessao: Session, acesso: Acesso) -> list[dict]:
    """Até 6 sugestões da área do cargo, com o agente de cada uma. Só para quem usa ferramentas."""
    pessoa = acesso.ferramentas
    liberadas = set(catalogo.ferramentas_liberadas(pessoa, catalogo.nomes()))
    possiveis = [
        modelo for modelo in MODELOS if modelo.area == pessoa.area and liberadas.issuperset(modelo.ferramentas)
    ]
    agentes = AgentesDoPedido(sessao, acesso)
    candidatos, id_do_geral = interpretar_automacao.candidatos_executaveis(agentes)
    ferramentas_dos_agentes = {linha.id: set(agentes.ferramentas(linha)) for linha in agentes.linhas}

    sugestoes = []
    for modelo in possiveis:
        aptos = [c for c in candidatos if ferramentas_dos_agentes[c.id].issuperset(modelo.ferramentas)]
        agente = interpretar_automacao.agente_para_o_texto(f"{modelo.titulo} {modelo.instrucao}", aptos, id_do_geral)
        if agente is not None:
            sugestoes.append(_saida(modelo, agente))
        if len(sugestoes) == MAXIMO_DE_SUGESTOES:
            break
    return sugestoes


def _saida(modelo: Modelo, agente: interpretar_automacao.Candidato) -> dict:
    return {
        "id": modelo.id,
        "titulo": modelo.titulo,
        "descricao": modelo.descricao,
        "nome": modelo.titulo,
        "instrucao": modelo.instrucao,
        "frequencia": modelo.frequencia,
        "dias_semana": list(modelo.dias_semana),
        "hora": modelo.hora,
        "agente_id": agente.id,
        "agente_nome": agente.nome,
    }
