"""Criação guiada de agentes (frontend/CONTRATO_API.md, §6.4): as regras, sem HTTP.

Um rascunho guarda a proposta (nome, objetivo, roteiro e ferramentas) até a pessoa criar o agente. A proposta vem do
modelo, com as regras do catálogo como plano B (`agentes/criacao/proposta.py`). Tudo o que entra é conferido aqui:
texto sem dado pessoal, ferramenta que a pessoa usa de verdade, e o agente só nasce pela `Plataforma` (evento CRIAR).
"""

import logging
import uuid
from dataclasses import replace
from datetime import UTC, datetime

from agentes.agente_atendimento.agente import MAX_PASSOS, rodar_turno
from agentes.criacao import proposta as propostas
from agentes.criacao.proposta import DA_PLATAFORMA, FERRAMENTA_QUE_FALTA, Proposta
from ferramentas import catalogo, mascara
from ferramentas.automacoes_da_plataforma import MENSAGEM_DADO_PESSOAL
from seguranca import permissoes as seg
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models
from app.agentes_do_pedido import AgentesDoPedido
from app.config import configuracao
from app.datas import iso
from app.orquestrador import UsoDoTurno, prompt_do_agente
from app.permissoes import Acesso, nome_da_area
from app.registro import custo_simulado, gravar_evento, gravar_uso

logger = logging.getLogger(__name__)

ETAPA_PROPOSTA = "proposta"
ETAPA_APROVADO = "aprovado"
VISIBILIDADES_NA_CRIACAO = ("privado", "publico")  # convidados pedem a rota de convites, que ainda não existe
MODO_MOCK = "mock"
MOTIVOS_DE_MODELO = frozenset({"modelo_indisponivel", "tempo"})  # os mesmos de rotas/conversas.py

TAMANHO_MINIMO_DA_DESCRICAO = 15
LIMITE_DO_EXEMPLO = 2000
MAXIMO_NA_FICHA = 20
USOS_PADRAO = 50
USOS_MAXIMOS = 1000
# Medido em 08/12 com o Qwen3: um turno de 10 passos e 5 ferramentas gastou 30,8 mil tokens, cerca de 3,1 mil por passo
# (cada passo reenvia o prompt e o que já foi lido). O turno lê o índice, a área e a ficha, usa cada ferramenta e
# responde, e o motor para em MAX_PASSOS.
TOKENS_POR_PASSO = 3100
# Parte de cada passo que o modelo escreve (a ação pedida ou a resposta); o resto é prompt reenviado. Estimativa:
# medir no Qwen real com a média de `uso_modelo.tokens_saida` por chamada. Pesa porque a saída custa 5x a entrada.
TOKENS_DE_SAIDA_POR_PASSO = 100
PASSOS_SEM_FERRAMENTA = 4
MINUTOS_POUPADOS_POR_USO = 15
TEMPO_DO_MODELO = 60.0
CONVERSA_DA_PROPOSTA = "proposta-de-agente"  # `uso_modelo.conversa_id` das chamadas que escrevem a proposta
CONVERSA_DA_SIMULACAO = "teste-de-agente"  # e das que rodam o teste do rascunho
NOMES_PADRAO_DA_AREA = {"atendimento": "Assistente de Atendimento", "financeiro": "Assistente Financeiro"}

MENSAGEM_RASCUNHO = "Rascunho não encontrado."
MENSAGEM_JA_VIROU_AGENTE = "Este rascunho já virou um agente."
MENSAGEM_DESCRICAO_VAZIA = "Descreva o problema que o agente deve resolver."
MENSAGEM_DESCRICAO_CURTA = (
    f"Descreva o problema com um pouco mais de detalhe (pelo menos {TAMANHO_MINIMO_DA_DESCRICAO} caracteres)."
)
MENSAGEM_DESCRICAO_LONGA = f"A descrição pode ter até {propostas.LIMITE_DA_DESCRICAO:,} caracteres.".replace(",", ".")
MENSAGEM_NOME_VAZIO = "Dê um nome para o agente."
MENSAGEM_NOME_LONGO = f"O nome pode ter até {propostas.LIMITE_DO_NOME} caracteres."
MENSAGEM_OBJETIVO_VAZIO = "Escreva o objetivo do agente."
MENSAGEM_OBJETIVO_LONGO = f"O objetivo pode ter até {propostas.LIMITE_DO_OBJETIVO} caracteres."
MENSAGEM_ROTEIRO_VAZIO = "Escreva o roteiro de trabalho do agente."
MENSAGEM_ROTEIRO_LONGO = (
    f"O roteiro pode ter até {propostas.LIMITE_DAS_INSTRUCOES:,} caracteres.".replace(",", ".")
)
MENSAGEM_AJUSTE_VAZIO = "Escreva o ajuste que você quer."
MENSAGEM_AJUSTE_LONGO = f"O ajuste pode ter até {propostas.LIMITE_DO_AJUSTE} caracteres."
MENSAGEM_EXEMPLO_VAZIO = "Escreva um pedido de exemplo."
MENSAGEM_EXEMPLO_LONGO = f"O exemplo pode ter até {LIMITE_DO_EXEMPLO:,} caracteres.".replace(",", ".")
MENSAGEM_USOS = f"A estimativa de usos por mês vai de 1 a {USOS_MAXIMOS}."
MENSAGEM_FERRAMENTAS_DEMAIS = f"A ficha pode ter até {MAXIMO_NA_FICHA} ferramentas."
MENSAGEM_RESPOSTA_INVALIDA = "Escolha uma das opções de cada pergunta."
MENSAGEM_VISIBILIDADE = "Escolha quem pode usar o agente: só você ou toda a Stone."
MENSAGEM_BLOQUEADAS = "A ficha tem ferramentas que não são liberadas para você. Remova-as antes de criar o agente."
MENSAGEM_SEM_TESTE = "Teste o agente ao menos uma vez antes de abri-lo para outras pessoas."
MENSAGEM_SEM_REGISTRO = "Não foi possível registrar o teste. Tente de novo em instantes."
MENSAGEM_MODELO = "O modelo não respondeu. Tente de novo."
MENSAGEM_SEM_MUDANCA = "Não encontrei o que mudar com esse pedido. Tente dizer de outro jeito."
MENSAGEM_E_EDICAO = "Este rascunho edita um agente que já existe. Use Salvar nova versão."
MENSAGEM_NAO_E_EDICAO = "Este rascunho cria um agente novo. Use Criar agente."
MENSAGEM_EDICAO_SALVA = "Esta edição já foi salva."
MENSAGEM_EDICAO_ABERTA = "Você está editando este agente. Mude o que quiser, teste e salve a nova versão."
MENSAGEM_AGENTE_DESATIVADO = "Este agente foi desativado e não pode ser editado."
MENSAGEM_EDITADO_DEPOIS = "Este agente foi editado depois que você abriu a edição. Abra a edição de novo para partir da versão atual."
MENSAGEM_NADA_MUDOU = "Nada mudou no agente. Altere o nome, o roteiro ou as ferramentas antes de salvar."
MENSAGEM_SEM_TESTE_NA_EDICAO = "Teste o agente ao menos uma vez com as mudanças antes de salvar: ele está aberto para outras pessoas."


class ErroDoRascunho(Exception):
    """O que a pessoa corrige ou o estado do rascunho impede. A mensagem já é a que ela lê; vira `status_http`."""

    def __init__(self, mensagem: str, status_http: int = 422):
        super().__init__(mensagem)
        self.status_http = status_http


# ---------------------------------------------------------------- validação
def _texto(valor: str, limite: int, vazia: str, longa: str) -> str:
    """O texto sem as pontas em branco e sem caractere de controle. Vazio, longo ou com CPF, cartão, e-mail ou telefone: `ErroDoRascunho`.

    O código de lojista (`M00001`) passa: o catálogo confere a carteira a cada chamada."""
    texto = mascara.sem_caracteres_de_controle((valor or "").replace("\r\n", "\n")).strip()
    if not texto:
        raise ErroDoRascunho(vazia)
    if len(texto) > limite:
        raise ErroDoRascunho(longa)
    if mascara.contem_dado_pessoal(texto):
        raise ErroDoRascunho(MENSAGEM_DADO_PESSOAL)
    return texto


def validar_descricao(descricao: str) -> str:
    texto = _texto(descricao, propostas.LIMITE_DA_DESCRICAO, MENSAGEM_DESCRICAO_VAZIA, MENSAGEM_DESCRICAO_LONGA)
    if len(texto) < TAMANHO_MINIMO_DA_DESCRICAO:
        raise ErroDoRascunho(MENSAGEM_DESCRICAO_CURTA)
    return texto


def validar_nome(nome: str) -> str:
    return _texto(nome, propostas.LIMITE_DO_NOME, MENSAGEM_NOME_VAZIO, MENSAGEM_NOME_LONGO)


def validar_objetivo(objetivo: str) -> str:
    return _texto(objetivo, propostas.LIMITE_DO_OBJETIVO, MENSAGEM_OBJETIVO_VAZIO, MENSAGEM_OBJETIVO_LONGO)


def validar_instrucoes(instrucoes: str) -> str:
    return _texto(instrucoes, propostas.LIMITE_DAS_INSTRUCOES, MENSAGEM_ROTEIRO_VAZIO, MENSAGEM_ROTEIRO_LONGO)


def validar_ajuste(texto: str) -> str:
    return _texto(texto, propostas.LIMITE_DO_AJUSTE, MENSAGEM_AJUSTE_VAZIO, MENSAGEM_AJUSTE_LONGO)


def validar_exemplo(texto: str) -> str:
    return _texto(texto, LIMITE_DO_EXEMPLO, MENSAGEM_EXEMPLO_VAZIO, MENSAGEM_EXEMPLO_LONGO)


def _ferramentas_validas(pedidas: list[str], atuais: list[str], fichas: list[dict]) -> list[str]:
    """A lista da ficha com a `solicitar_ferramenta_ausente` no fim. Ferramenta nova tem que existir e estar liberada
    para a pessoa agora; a que já estava na ficha fica mesmo se deixou de ser liberada (o aviso da ficha mostra isso)."""
    por_nome = {ficha["nome"]: ficha for ficha in fichas}
    nomes = list(dict.fromkeys(nome for nome in pedidas if nome != FERRAMENTA_QUE_FALTA))
    if len(nomes) > MAXIMO_NA_FICHA:
        raise ErroDoRascunho(MENSAGEM_FERRAMENTAS_DEMAIS)
    for nome in nomes:
        if nome in atuais:
            continue
        ficha = por_nome.get(nome)
        if ficha is None or nome in DA_PLATAFORMA:
            raise ErroDoRascunho(f"A ferramenta {nome} não existe no catálogo.")
        if not ficha["liberada"]:
            raise ErroDoRascunho(f"{nome} não está liberada para você: {ficha['motivo']}")
    return [*nomes, FERRAMENTA_QUE_FALTA]


# ---------------------------------------------------------------- a proposta
def fichas_da_pessoa(acesso: Acesso) -> list[dict]:
    """O catálogo marcado para esta pessoa: `liberada` e `motivo` valem agora, no cargo dela."""
    return catalogo.listar_fichas(acesso.ferramentas)


def propor(llm, acesso: Acesso, descricao: str, fichas: list[dict], respostas: tuple[str, ...] = ()) -> Proposta:
    """A proposta do modelo; sem ele (demonstração, falha ou resposta que não serve), a das regras do catálogo."""
    do_modelo = proposta_do_modelo(llm, acesso, descricao, fichas, respostas)
    return do_modelo or propostas.por_regras(descricao, fichas, _nome_padrao(acesso))


def proposta_do_modelo(
    llm,
    acesso: Acesso,
    descricao: str,
    fichas: list[dict],
    respostas: tuple[str, ...] = (),
    ficha_atual: dict | None = None,
    ajuste: str | None = None,
    conversa: tuple[tuple[str, str], ...] = (),
) -> Proposta | None:
    """A proposta que o modelo escreveu, uma chamada com prazo de 60 s e o uso gravado em `uso_modelo`.

    None no modo de demonstração e em qualquer falha: modelo fora, resposta sem o que a ficha pede, ferramenta que a
    pessoa não usa, ou texto com dado pessoal. Quem chama cai nas regras."""
    if configuracao.llm_modo == MODO_MOCK:
        return None
    try:
        sistema, prompt = propostas.pedido_ao_modelo(descricao, fichas, respostas, ficha_atual, ajuste, conversa)
        resposta = llm.gerar(prompt, sistema=sistema, tempo_limite=TEMPO_DO_MODELO)
        gravar_uso(
            resposta, usuario_id=acesso.conta.id, conversa_id=CONVERSA_DA_PROPOSTA, execucao_id=uuid.uuid4().hex
        )
        lida = propostas.ler_resposta(resposta.texto, fichas)
        if lida is None:
            return None
        validar_nome(lida.nome)
        validar_objetivo(lida.objetivo)
        validar_instrucoes(lida.instrucoes)
        if lida.resposta:  # a frase para a pessoa passa pela mesma checagem de dado pessoal
            lida = replace(lida, resposta=_texto(lida.resposta, propostas.LIMITE_DA_RESPOSTA, "", ""))
    except Exception as erro:  # noqa: BLE001
        logger.warning("proposta sem o modelo: tipo=%s", type(erro).__name__)
        return None
    removidas = propostas.bloqueadas_que_combinam(f"{descricao} {ajuste or ''}", fichas)
    mensagem = propostas.mensagem_da_proposta(bool(lida.ferramentas), bool(removidas), bool(lida.perguntas))
    return replace(lida, removidas=removidas, mensagem=mensagem)


def _nome_padrao(acesso: Acesso) -> str:
    return NOMES_PADRAO_DA_AREA.get(acesso.pessoa.area.slug, "Assistente")


def passos_por_uso(quantas_ferramentas: int) -> int:
    """Passos de um uso do agente: um por ferramenta, além da leitura e da resposta, até o teto do motor."""
    return min(MAX_PASSOS, PASSOS_SEM_FERRAMENTA + quantas_ferramentas)


def tokens_por_uso(quantas_ferramentas: int) -> int:
    return TOKENS_POR_PASSO * passos_por_uso(quantas_ferramentas)


def custo_por_uso(quantas_ferramentas: int) -> float:
    """Custo simulado de um uso, com a entrada e a saída de cada passo cobradas pelo seu preço."""
    passos = passos_por_uso(quantas_ferramentas)
    tokens_de_saida = passos * TOKENS_DE_SAIDA_POR_PASSO
    return custo_simulado(passos * TOKENS_POR_PASSO - tokens_de_saida, tokens_de_saida)


def ficha_da_proposta(proposta: Proposta, usos: int = USOS_PADRAO) -> dict:
    """O que o rascunho guarda: só nomes e textos. Risco, custo e permissões saem de `ficha_para_interface`."""
    return {
        "nome": proposta.nome,
        "objetivo": proposta.objetivo,
        "instrucoes": proposta.instrucoes,
        "ferramentas": [*proposta.ferramentas, FERRAMENTA_QUE_FALTA],
        "por_que": dict(proposta.por_que),
        "removidas": list(proposta.removidas),
        "usos_mes_estimados": usos,
    }


# ---------------------------------------------------------------- o rascunho
def rascunho_da_pessoa(sessao: Session, rascunho_id: str, acesso: Acesso) -> models.Rascunho:
    """O rascunho, só se é da pessoa; de outra pessoa (ou que não existe) é 404, sem dizer qual dos dois."""
    rascunho = sessao.get(models.Rascunho, rascunho_id) if isinstance(rascunho_id, str) else None
    if rascunho is None or rascunho.dono_id != acesso.conta.id:
        raise ErroDoRascunho(MENSAGEM_RASCUNHO, 404)
    return rascunho


def _exigir_aberto(rascunho: models.Rascunho) -> None:
    if rascunho.etapa == ETAPA_APROVADO:
        raise ErroDoRascunho(MENSAGEM_EDICAO_SALVA if rascunho.agente_origem_id else MENSAGEM_JA_VIROU_AGENTE, 409)


def _guardar(
    sessao: Session, rascunho: models.Rascunho, ficha: dict, mensagem: str | None, conversa: list[dict] | None = None
) -> None:
    """Grava a ficha nova. Se ela mudou, o teste que valia para a anterior deixa de valer."""
    if ficha != rascunho.ficha:
        rascunho.testado = False
    rascunho.ficha = ficha
    rascunho.mensagem = mensagem
    if conversa is not None:
        rascunho.conversa = conversa
    rascunho.atualizado_em = datetime.now(UTC)
    sessao.commit()


def abrir_rascunho(sessao: Session, acesso: Acesso, llm, descricao: str) -> models.Rascunho:
    descricao = validar_descricao(descricao)
    proposta = propor(llm, acesso, descricao, fichas_da_pessoa(acesso))
    rascunho = models.Rascunho(
        id=f"rs_{uuid.uuid4().hex[:16]}",
        dono_id=acesso.conta.id,
        descricao=descricao,
        perguntas=list(proposta.perguntas),
        respostas={},
        ficha=ficha_da_proposta(proposta),
        mensagem=proposta.mensagem,
        testado=False,
    )
    sessao.add(rascunho)
    sessao.commit()
    return rascunho


def responder(
    sessao: Session, acesso: Acesso, llm, rascunho: models.Rascunho, respostas: dict[str, str | list[str]]
) -> None:
    """As respostas às perguntas da proposta; a proposta é escrita de novo com elas. Uma rodada de perguntas basta."""
    _exigir_aberto(rascunho)
    novas = _respostas_validas(rascunho.perguntas, respostas)
    todas = {**rascunho.respostas, **novas}
    textos = tuple(_texto_da_resposta(pergunta, todas[pergunta["id"]]) for pergunta in rascunho.perguntas if pergunta["id"] in todas)
    proposta = propor(llm, acesso, rascunho.descricao, fichas_da_pessoa(acesso), textos)
    rascunho.respostas = todas
    rascunho.perguntas = []
    _guardar(sessao, rascunho, ficha_da_proposta(proposta, rascunho.ficha["usos_mes_estimados"]), proposta.mensagem)


def _respostas_validas(perguntas: list[dict], respostas: dict[str, str | list[str]]) -> dict[str, str | list[str]]:
    por_id = {pergunta["id"]: pergunta for pergunta in perguntas}
    validas: dict[str, str | list[str]] = {}
    for pergunta_id, valor in respostas.items():
        pergunta = por_id.get(pergunta_id)
        if pergunta is None:
            raise ErroDoRascunho(MENSAGEM_RESPOSTA_INVALIDA)
        valores = valor if isinstance(valor, list) else [valor]
        aceitos = {opcao["valor"] for opcao in pergunta["opcoes"]}
        if not valores or not set(valores) <= aceitos or (not pergunta["multipla"] and len(valores) != 1):
            raise ErroDoRascunho(MENSAGEM_RESPOSTA_INVALIDA)
        validas[pergunta_id] = valores if pergunta["multipla"] else valores[0]
    return validas


def _texto_da_resposta(pergunta: dict, valor: str | list[str]) -> str:
    rotulos = {opcao["valor"]: opcao["rotulo"] for opcao in pergunta["opcoes"]}
    escolhidos = valor if isinstance(valor, list) else [valor]
    return f"{pergunta['texto']} {', '.join(rotulos[v] for v in escolhidos)}"


def ajustar(sessao: Session, acesso: Acesso, llm, rascunho: models.Rascunho, texto: str) -> None:
    """O ajuste em linguagem simples ("sempre pergunte o código do lojista", "ficou comprido"). Vira mudança na ficha e uma
    mensagem, e os dois lados ficam na conversa do rascunho. Pedido vago não muda nada: a plataforma pergunta o que melhorar."""
    _exigir_aberto(rascunho)
    texto = validar_ajuste(texto)
    fichas = fichas_da_pessoa(acesso)
    atual = rascunho.ficha
    recentes = (rascunho.conversa or [])[-propostas.MENSAGENS_ENVIADAS_AO_MODELO :]
    do_modelo = proposta_do_modelo(
        llm, acesso, rascunho.descricao, fichas, ficha_atual=_ficha_para_o_modelo(atual), ajuste=texto,
        conversa=tuple((mensagem["autor"], mensagem["texto"]) for mensagem in recentes),
    )
    if do_modelo is not None:
        nova = {
            **atual,
            "nome": do_modelo.nome,
            "objetivo": do_modelo.objetivo,
            "instrucoes": do_modelo.instrucoes,
            "ferramentas": [*do_modelo.ferramentas, FERRAMENTA_QUE_FALTA],
            "por_que": {**atual["por_que"], **do_modelo.por_que},
            "removidas": list(do_modelo.removidas),
        }
        mudancas = _mudancas(atual, nova)
        resposta = _resposta_do_ajuste(do_modelo.resposta, mudancas)
    else:
        nova, mudancas = propostas.ajustar_por_regras(atual, texto, fichas)
        if mudancas:
            resposta = f"Feito: {'; '.join(mudancas)}."
        else:
            resposta = propostas.PERGUNTA_DO_AJUSTE_VAGO if propostas.so_reclama(texto) else MENSAGEM_SEM_MUDANCA
    validar_nome(nova["nome"])
    validar_instrucoes(nova["instrucoes"])
    _guardar(sessao, rascunho, nova, resposta, conversa=_conversa_com(rascunho, texto, resposta))


def _resposta_do_ajuste(resposta_do_modelo: str, mudancas: list[str]) -> str:
    """O que a plataforma diz depois de um ajuste. A frase do modelo vem primeiro; a lista do que de fato mudou vem sempre
    junto, porque é a ficha que a confirma (o modelo pode se enganar sobre o que mexeu)."""
    if not resposta_do_modelo:
        return f"Feito: {'; '.join(mudancas)}." if mudancas else MENSAGEM_SEM_MUDANCA
    return f"{resposta_do_modelo} Mudou: {'; '.join(mudancas)}." if mudancas else resposta_do_modelo


def _conversa_com(rascunho: models.Rascunho, texto: str, resposta: str) -> list[dict]:
    """A conversa do rascunho com mais uma troca. Só as mensagens mais recentes ficam guardadas."""
    mensagens = [*(rascunho.conversa or []), {"autor": "pessoa", "texto": texto}, {"autor": "plataforma", "texto": resposta}]
    return mensagens[-propostas.MENSAGENS_GUARDADAS :]


def _ficha_para_o_modelo(ficha: dict) -> dict:
    return {
        "nome": ficha["nome"],
        "objetivo": ficha["objetivo"],
        "instrucoes": ficha["instrucoes"],
        "ferramentas": [nome for nome in ficha["ferramentas"] if nome != FERRAMENTA_QUE_FALTA],
    }


def _mudancas(antes: dict, depois: dict) -> list[str]:
    """Uma frase por coisa que mudou entre duas fichas, para a mensagem do ajuste."""
    mudancas = []
    if depois["nome"] != antes["nome"]:
        mudancas.append(f'nome trocado para "{depois["nome"]}"')
    if depois["objetivo"] != antes["objetivo"]:
        mudancas.append("objetivo reescrito")
    mudancas += [f"{nome} entrou na ficha" for nome in depois["ferramentas"] if nome not in antes["ferramentas"]]
    mudancas += [f"{nome} saiu da ficha" for nome in antes["ferramentas"] if nome not in depois["ferramentas"]]
    if depois["instrucoes"] != antes["instrucoes"]:
        mudancas.append("roteiro reescrito")
    return mudancas


def editar(sessao: Session, acesso: Acesso, rascunho: models.Rascunho, campos: dict) -> None:
    """A edição direta da ficha pela tela. Só o que veio muda; ferramenta nova tem que ser liberada para a pessoa."""
    _exigir_aberto(rascunho)
    atual = rascunho.ficha
    nova = {**atual}
    if campos.get("nome") is not None:
        nova["nome"] = validar_nome(campos["nome"])
    if campos.get("objetivo") is not None:
        nova["objetivo"] = validar_objetivo(campos["objetivo"])
    if campos.get("instrucoes") is not None:
        nova["instrucoes"] = validar_instrucoes(campos["instrucoes"])
    if campos.get("ferramentas") is not None:
        nova["ferramentas"] = _ferramentas_validas(campos["ferramentas"], atual["ferramentas"], fichas_da_pessoa(acesso))
        nova["por_que"] = {nome: motivo for nome, motivo in atual["por_que"].items() if nome in nova["ferramentas"]}
    if campos.get("usos_mes_estimados") is not None:
        if not 1 <= campos["usos_mes_estimados"] <= USOS_MAXIMOS:
            raise ErroDoRascunho(MENSAGEM_USOS)
        nova["usos_mes_estimados"] = campos["usos_mes_estimados"]
    _guardar(sessao, rascunho, nova, None)


# ---------------------------------------------------------------- o teste
def simular(sessao: Session, acesso: Acesso, llm, rascunho: models.Rascunho, exemplo: str) -> dict:
    """Roda o rascunho como se fosse o agente, com as permissões de quem o criou, só com leitura e cálculo.

    A escrita não roda: o teste não tem cartão de confirmação. A chamada fica no registro de ferramentas e o
    evento SIMULAR, na auditoria; se o registro falhar, o teste não roda (falha fechada)."""
    _exigir_aberto(rascunho)
    exemplo = validar_exemplo(exemplo)
    ficha = rascunho.ficha
    execucao_id = uuid.uuid4().hex
    try:
        gravar_evento(seg.Evento(datetime.now(UTC), acesso.conta.id, "SIMULAR", rascunho.id, True, execucao_id))
    except Exception:  # noqa: BLE001
        raise ErroDoRascunho(MENSAGEM_SEM_REGISTRO, 503) from None
    uso_do_turno = UsoDoTurno(acesso.conta.id, CONVERSA_DA_SIMULACAO, execucao_id)
    turno = rodar_turno(
        exemplo,
        acesso.ferramentas,
        catalogo.ferramentas_para_simulacao(ficha["ferramentas"]),
        chamar_modelo=llm.como_chamar_modelo(ao_responder=uso_do_turno.registrar),
        historico=(),
        estado=None,
        contexto={
            "execucao_id": execucao_id,
            "agente_id": rascunho.id,
            "segundos_por_turno": configuracao.turno_segundos,
        },
        prompt_sistema=prompt_do_agente(ficha["nome"], ficha["objetivo"], ficha["instrucoes"]),
    )
    if uso_do_turno.sem_registro:
        raise ErroDoRascunho(MENSAGEM_SEM_REGISTRO, 503)
    if turno.tipo == "limite" and turno.motivo in MOTIVOS_DE_MODELO:
        raise ErroDoRascunho(MENSAGEM_MODELO, 504)
    if turno.tipo != "limite":
        rascunho.testado = True
        sessao.commit()
    return {
        "resposta": turno.resposta,
        "tipo": turno.tipo,
        "trajetoria": list(turno.trajetoria),
        "uso": uso_do_turno.uso.como_dict(),
        "simulacao": True,
    }


# ---------------------------------------------------------------- criar o agente
def aprovar(sessao: Session, acesso: Acesso, rascunho: models.Rascunho, visibilidade: str) -> models.Agente:
    """Cria o agente: a pessoa é a dona, na área dela. Abrir para a Stone toda exige ter testado a ficha de agora.

    O agente nasce pela `Plataforma` (evento CRIAR na auditoria); a mesma checagem recusa perfil sem área."""
    _exigir_aberto(rascunho)
    if rascunho.agente_origem_id is not None:
        raise ErroDoRascunho(MENSAGEM_E_EDICAO, 409)
    if visibilidade not in VISIBILIDADES_NA_CRIACAO:
        raise ErroDoRascunho(MENSAGEM_VISIBILIDADE)
    ficha = rascunho.ficha
    validar_nome(ficha["nome"])
    validar_objetivo(ficha["objetivo"])
    validar_instrucoes(ficha["instrucoes"])
    if not ficha_para_interface(ficha, fichas_da_pessoa(acesso), acesso)["permissoes"]["ok"]:
        raise ErroDoRascunho(MENSAGEM_BLOQUEADAS, 403)
    if visibilidade != "privado" and not rascunho.testado:
        raise ErroDoRascunho(MENSAGEM_SEM_TESTE, 409)

    agente_id = f"ag-{uuid.uuid4().hex[:12]}"
    plataforma = seg.Plataforma(ao_registrar=gravar_evento)
    plataforma.cadastrar(acesso.pessoa)
    novo = seg.Agente(
        nome=ficha["nome"],
        area=acesso.pessoa.area,
        dono_id=acesso.pessoa.id,
        id=agente_id,
        visibilidade=visibilidade,
    )
    plataforma.registrar(novo, acesso.pessoa)  # AcessoNegado (403) se o perfil não cria agente

    linha = models.Agente(
        id=agente_id,
        nome=ficha["nome"],
        objetivo=ficha["objetivo"],
        area=acesso.pessoa.area.slug,
        dono_id=acesso.conta.id,
        visibilidade=visibilidade,
        instrucoes=ficha["instrucoes"],
        ferramentas=list(ficha["ferramentas"]),
        ativo=True,
    )
    sessao.add(linha)
    sessao.flush()
    sessao.add(
        models.AgenteHistorico(
            agente_id=agente_id,
            versao=1,
            autor_id=acesso.conta.id,
            motivo="criacao",
            nome=linha.nome,
            objetivo=linha.objetivo,
            instrucoes=linha.instrucoes,
            ferramentas=list(linha.ferramentas),
        )
    )
    rascunho.etapa = ETAPA_APROVADO
    rascunho.agente_id = agente_id
    rascunho.atualizado_em = datetime.now(UTC)
    sessao.commit()
    return linha


# ---------------------------------------------------------------- editar um agente que já existe
def ficha_do_agente(linha: models.Agente) -> dict:
    """A ficha de um agente que já existe, no formato do rascunho. Agente antigo pode não ter roteiro nem ferramenta de pedido."""
    ferramentas = [nome for nome in (linha.ferramentas or []) if nome != FERRAMENTA_QUE_FALTA]
    return {
        "nome": linha.nome,
        "objetivo": linha.objetivo or "",
        "instrucoes": linha.instrucoes or "",
        "ferramentas": [*ferramentas, FERRAMENTA_QUE_FALTA],
        "por_que": {},
        "removidas": [],
        "usos_mes_estimados": USOS_PADRAO,
    }


def _versao_atual(sessao: Session, agente_id: str) -> int:
    """A última versão gravada em `agente_historico`; 0 num agente antigo, que nasceu sem histórico."""
    return sessao.scalar(select(func.max(models.AgenteHistorico.versao)).where(models.AgenteHistorico.agente_id == agente_id)) or 0


def abrir_edicao(sessao: Session, acesso: Acesso, contexto: AgentesDoPedido, agente_id: str) -> models.Rascunho:
    """Abre a edição de um agente que já existe: um rascunho com a ficha dele, para mexer, conversar, testar e salvar.

    404 se a pessoa não vê o agente; 409 se ele foi desativado; `AcessoNegado` (403) se vê, mas a `seguranca/` não
    deixa editar (EDITAR). O agente só muda em `salvar_edicao`."""
    linha = contexto.linha_visivel(agente_id)
    if not linha.ativo:
        raise ErroDoRascunho(MENSAGEM_AGENTE_DESATIVADO, 409)
    if not contexto.pode(seg.Acao.EDITAR, agente_id):
        raise seg.AcessoNegado("EDITAR negado")
    rascunho = models.Rascunho(
        id=f"rs_{uuid.uuid4().hex[:16]}",
        dono_id=acesso.conta.id,
        descricao=linha.objetivo or linha.nome,
        perguntas=[],
        respostas={},
        conversa=[],
        ficha=ficha_do_agente(linha),
        mensagem=MENSAGEM_EDICAO_ABERTA,
        testado=False,
        agente_origem_id=linha.id,
        agente_versao_base=_versao_atual(sessao, linha.id),
    )
    sessao.add(rascunho)
    sessao.commit()
    return rascunho


def salvar_edicao(sessao: Session, acesso: Acesso, rascunho: models.Rascunho, contexto: AgentesDoPedido) -> models.Agente:
    """Grava a ficha do rascunho no agente e acrescenta uma versão ao histórico (motivo "edicao").

    A `visibilidade` e o dono não mudam aqui. Agente aberto para outras pessoas só muda depois de testado com as mudanças.
    Se outra pessoa editou o agente desde que esta edição abriu, ela precisa abrir de novo: nunca se grava por cima."""
    _exigir_aberto(rascunho)
    agente_id = rascunho.agente_origem_id
    if agente_id is None:
        raise ErroDoRascunho(MENSAGEM_NAO_E_EDICAO, 409)
    ficha = rascunho.ficha
    validar_nome(ficha["nome"])
    validar_objetivo(ficha["objetivo"])
    validar_instrucoes(ficha["instrucoes"])
    if not ficha_para_interface(ficha, fichas_da_pessoa(acesso), acesso)["permissoes"]["ok"]:
        raise ErroDoRascunho(MENSAGEM_BLOQUEADAS, 403)

    linha = contexto.linha_visivel(agente_id)
    if not linha.ativo:
        raise ErroDoRascunho(MENSAGEM_AGENTE_DESATIVADO, 409)
    execucao_id = uuid.uuid4().hex
    contexto.plataforma.autorizar(acesso.pessoa, seg.Acao.EDITAR, contexto.agentes[agente_id], execucao_id)  # 403 se negar

    if _versao_atual(sessao, agente_id) != rascunho.agente_versao_base:
        raise ErroDoRascunho(MENSAGEM_EDITADO_DEPOIS, 409)
    if ficha_do_agente(linha) == {**ficha, "por_que": {}, "removidas": [], "usos_mes_estimados": USOS_PADRAO}:
        raise ErroDoRascunho(MENSAGEM_NADA_MUDOU, 422)
    if linha.visibilidade != "privado" and not rascunho.testado:
        raise ErroDoRascunho(MENSAGEM_SEM_TESTE_NA_EDICAO, 409)

    linha.nome = ficha["nome"]
    linha.objetivo = ficha["objetivo"]
    linha.instrucoes = ficha["instrucoes"]
    linha.ferramentas = list(ficha["ferramentas"])
    sessao.add(
        models.AgenteHistorico(
            agente_id=agente_id,
            versao=rascunho.agente_versao_base + 1,
            autor_id=acesso.conta.id,
            motivo="edicao",
            nome=linha.nome,
            objetivo=linha.objetivo,
            instrucoes=linha.instrucoes,
            ferramentas=list(linha.ferramentas),
        )
    )
    rascunho.etapa = ETAPA_APROVADO
    rascunho.agente_id = agente_id
    rascunho.atualizado_em = datetime.now(UTC)
    try:
        sessao.commit()
    except IntegrityError:  # duas edições salvando juntas: a segunda bate na versão que a primeira gravou
        sessao.rollback()
        raise ErroDoRascunho(MENSAGEM_EDITADO_DEPOIS, 409) from None
    return linha


def _edicao_de(sessao: Session, rascunho: models.Rascunho, acesso: Acesso) -> dict | None:
    """De qual agente é a edição, e o que a mudança alcança. Só as automações da própria pessoa são contadas."""
    if rascunho.agente_origem_id is None:
        return None
    linha = sessao.get(models.Agente, rascunho.agente_origem_id)
    if linha is None:
        return None
    automacoes = sessao.scalar(
        select(func.count())
        .select_from(models.Automacao)
        .where(
            models.Automacao.agente_id == linha.id,
            models.Automacao.dono_id == acesso.conta.id,
            models.Automacao.ativa.is_(True),
        )
    )
    return {
        "agente_id": linha.id,
        "nome": linha.nome,
        "visibilidade": linha.visibilidade,
        "versao": rascunho.agente_versao_base or 0,
        "automacoes_suas": automacoes or 0,
        "mudancas": _mudancas(ficha_do_agente(linha), rascunho.ficha),  # o que muda se a pessoa salvar agora
    }


# ---------------------------------------------------------------- o que a interface recebe
def ficha_para_interface(ficha: dict, fichas: list[dict], acesso: Acesso) -> dict:
    """A `Ficha` do contrato (§6.4), calculada agora com o catálogo e o cargo da pessoa.

    Risco: "alto" com ferramenta de escrita; "medio" com dado pessoal ou sigiloso; senão "baixo". A `solicitar_ferramenta_ausente`
    não conta como escrita: ela só registra um pedido."""
    por_nome = {item["nome"]: item for item in fichas}
    ferramentas = [
        {**por_nome[nome], "por_que": ficha["por_que"].get(nome)} for nome in ficha["ferramentas"] if nome in por_nome
    ]
    removidas = [
        {"nome": nome, "descricao": por_nome[nome]["descricao"], "motivo": por_nome[nome]["motivo"]}
        for nome in ficha["removidas"]
        if nome in por_nome and not por_nome[nome]["liberada"] and nome not in ficha["ferramentas"]
    ]
    escrita = [f for f in ferramentas if f["acesso"] == "escrita" and f["nome"] != FERRAMENTA_QUE_FALTA]
    sensiveis = [f for f in ferramentas if f["sensibilidade"] in ("pessoal", "sigilosa")]
    risco = "alto" if escrita else "medio" if sensiveis else "baixo"

    avisos = []
    for item in ferramentas:
        if not item["liberada"]:
            nivel = "aviso" if item["status"] != "ativa" else "erro"
            avisos.append({"nivel": nivel, "texto": f"{item['nome']}: {item['motivo']}"})
    for item in escrita:
        avisos.append(
            {"nivel": "info", "texto": f"{item['nome']} é de escrita: cada uso pede a sua confirmação antes de executar."}
        )
    if sensiveis:
        avisos.append(
            {
                "nivel": "info",
                "texto": "Usa dados pessoais ou sigilosos: CPF, cartão e dados bancários são mascarados antes de chegar ao modelo.",
            }
        )
    usos = ficha["usos_mes_estimados"]
    ferramentas_de_uso = [f for f in ferramentas if f["nome"] != FERRAMENTA_QUE_FALTA]
    return {
        "nome": ficha["nome"],
        "objetivo": ficha["objetivo"],
        "area": nome_da_area(acesso.pessoa.area),
        "instrucoes": ficha["instrucoes"],
        "ferramentas": ferramentas,
        "removidas": removidas,
        "risco": risco,
        "usos_mes_estimados": usos,
        "custo_estimado_mes": round(custo_por_uso(len(ferramentas_de_uso)) * usos, 2),
        "economia_horas_mes": round(usos * MINUTOS_POUPADOS_POR_USO / 60),
        "permissoes": {"ok": all(f["liberada"] for f in ferramentas), "avisos": avisos},
    }


def rascunho_para_interface(rascunho: models.Rascunho, acesso: Acesso, sessao: Session) -> dict:
    """O `Rascunho` do contrato (§6.4)."""
    return {
        "id": rascunho.id,
        "etapa": rascunho.etapa,
        "descricao": rascunho.descricao,
        "area": nome_da_area(acesso.pessoa.area),
        "perguntas": rascunho.perguntas or [],
        "respostas": rascunho.respostas or {},
        "conversa": rascunho.conversa or [],
        "ficha": ficha_para_interface(rascunho.ficha, fichas_da_pessoa(acesso), acesso),
        "mensagem": rascunho.mensagem,
        "testado": rascunho.testado,
        "agente_id": rascunho.agente_id,
        "edicao_de": _edicao_de(sessao, rascunho, acesso),
        "criado_em": iso(rascunho.criado_em),
    }

