"""Automações: a criação, uma rodada do agente em nome do dono, a retomada depois que a pessoa responde e as pendências.
As rotas ficam em `rotas/automacoes.py`; a criação pelo chat (ferramenta `criar_automacao`), em `automacoes_do_chat.py`.

Este módulo não importa `rotas/conversas.py`: é o chat que chama `atualizar_execucao_da_conversa` daqui.
"""

import logging
import re
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

from ferramentas import catalogo, confirmacoes, envio_automatico, mascara
from ferramentas.automacoes_da_plataforma import (
    LIMITE_DA_INSTRUCAO,
    LIMITE_DO_NOME,
    LIMITE_DO_QUANDO,
    MENSAGEM_DADO_PESSOAL,
    AutomacaoRecusada,
)
from seguranca import permissoes as seg
from seguranca.permissoes import AcessoNegado
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import agenda, models
from app.agentes_do_pedido import AgentesDoPedido
from app.config import configuracao
from app.datas import em_brasilia
from app.db import SessaoLocal
from app.mensagens import TAMANHO_DO_TITULO, mensagem_do_agente, mensagens_da_conversa, novo_id
from app.orquestrador import UsoDoTurno, configuracao_do_agente, executar_agente
from app.permissoes import Acesso, AcessoRecusado, DiretorioIndisponivel, montar_acesso
from app.registro import gravar_evento

logger = logging.getLogger(__name__)

RODANDO = "rodando"
CONCLUIDA = "concluida"
SEM_NOVIDADES = "sem_novidades"
AGUARDANDO_VOCE = "aguardando_voce"
FALHOU = "falhou"
NEGADA = "negada"

ORIGEM_AGENDA = "agenda"
ORIGEM_MANUAL = "manual"
ORIGEM_DA_CONVERSA = confirmacoes.ORIGEM_AUTOMACAO

PAUSA_MANUAL = "manual"
PAUSA_FALHAS_SEGUIDAS = "falhas_seguidas"
PAUSA_SEM_ACESSO = "sem_acesso"
PAUSA_CONCLUIDA = "concluida"  # só na agenda uma_vez: já rodou
PAUSA_PERDIDA = "perdida"  # só na agenda uma_vez: a API estava fora e o prazo de rodar atrasada passou

MOTIVO_SEM_ACESSO = "sem_acesso"
MOTIVO_ERRO_INTERNO = "erro_interno"
MOTIVO_DIRETORIO = "diretorio_indisponivel"
MOTIVO_REGISTRO_DE_USO = "registro_de_uso"
MOTIVO_PREVIA_PERDIDA = "previa_perdida"
MOTIVO_REINICIO = "reinicio"

CRIADA_PELA_TELA = "tela"
CRIADA_PELO_CHAT = "chat"

ACAO_ENVIO_SOZINHO = "AUTOMACAO_ENVIO_SOZINHO"

LIMITE_DE_ATIVAS = 10
ATRASO_QUE_AINDA_RODA = timedelta(hours=24)  # a execução única que venceu com a API fora ainda roda até esse atraso
FALHAS_PARA_PAUSAR = 3
EXECUCOES_NO_DETALHE = 20
RODANDO_VALE_POR = timedelta(hours=1)  # "rodando" mais velho que isso é linha esquecida, não uma rodada em andamento

TIPO_PERGUNTA = "pergunta"
TIPO_CONFIRMACAO = "confirmacao"
PADRAO_SEM_NOVIDADES = re.compile(r"\W*SEM NOVIDADES\b")

MENSAGEM_NOME_VAZIO = "Dê um nome para a automação."
MENSAGEM_NOME_LONGO = f"O nome pode ter até {LIMITE_DO_NOME} caracteres."
MENSAGEM_INSTRUCAO_VAZIA = "Escreva o que o agente deve fazer."
MENSAGEM_INSTRUCAO_LONGA = f"A instrução pode ter até {LIMITE_DA_INSTRUCAO} caracteres."
MENSAGEM_QUANDO_VAZIO = "Diga quando a automação deve rodar."
MENSAGEM_QUANDO_LONGO = f"O quando pode ter até {LIMITE_DO_QUANDO} caracteres."
MENSAGEM_LIMITE_DE_ATIVAS = f"Você já tem {LIMITE_DE_ATIVAS} automações ativas. Pause uma para ativar outra."
MENSAGEM_ENVIO_SEM_DESTINO = "Escolha para onde enviar: um e-mail, um canal do Slack ou um chat do Telegram."
MENSAGEM_ENVIO_SEM_FORMA = "Diga para onde o envio vai: e-mail, Slack ou Telegram."

# Vai depois do prompt do agente (o motor não muda): a execução é agendada e ninguém está olhando agora.
AVISO_DE_AUTOMACAO = """Esta é uma execução agendada de uma automação: ninguém está olhando agora.
- Use as ferramentas para ler e calcular. Qualquer envio ou alteração deve ficar só como prévia, para o dono confirmar depois.
- Se faltar um dado que só o dono sabe, use PERGUNTAR: a pergunta espera até ele responder.
- Não ofereça registrar pedido de ferramenta nova.
- Se não houver nada a relatar, comece o FINAL com "SEM NOVIDADES" e diga em uma frase o que foi conferido."""


class AutomacaoInvalida(AutomacaoRecusada):
    """Dado da automação que a pessoa precisa corrigir; a mensagem já é a que ela lê."""


# ---------------------------------------------------------------- validação
def texto_sem_dado_pessoal(texto: str, limite: int, mensagem_vazia: str, mensagem_longa: str) -> str:
    """O texto sem as pontas em branco e sem caractere de controle. Vazio, longo ou com CPF, cartão, e-mail ou telefone: AutomacaoInvalida.

    O código de lojista (`M00001`) passa: o catálogo confere a carteira a cada chamada."""
    texto = mascara.sem_caracteres_de_controle(texto).strip()
    if not texto:
        raise AutomacaoInvalida(mensagem_vazia)
    if len(texto) > limite:
        raise AutomacaoInvalida(mensagem_longa)
    if mascara.contem_dado_pessoal(texto):
        raise AutomacaoInvalida(MENSAGEM_DADO_PESSOAL)
    return texto


def validar_nome(nome: str) -> str:
    return texto_sem_dado_pessoal(nome, LIMITE_DO_NOME, MENSAGEM_NOME_VAZIO, MENSAGEM_NOME_LONGO)


def validar_instrucao(instrucao: str) -> str:
    return texto_sem_dado_pessoal(instrucao, LIMITE_DA_INSTRUCAO, MENSAGEM_INSTRUCAO_VAZIA, MENSAGEM_INSTRUCAO_LONGA)


def validar_quando(quando: str) -> str:
    return texto_sem_dado_pessoal(quando, LIMITE_DO_QUANDO, MENSAGEM_QUANDO_VAZIO, MENSAGEM_QUANDO_LONGO)


def validar_agenda(frequencia, dias_semana, hora, data=None) -> tuple[str, list[int], str, date | None]:
    """`(frequencia, dias_semana, hora, data)` normalizados. `data` só existe na agenda `uma_vez`."""
    try:
        frequencia, dias, hora = agenda.validar(frequencia, dias_semana, hora)
        return frequencia, dias, hora, agenda.validar_data(frequencia, data)
    except ValueError as erro:
        raise AutomacaoInvalida(str(erro)) from None


def validar_envio(envio: dict | None, atual: dict | None = None) -> dict | None:
    """O envio da automação pronto para guardar (`{sozinho, liberar_texto_de_terceiros, destinos}`), ou None se ela não
    fixa destino nenhum. Cada destino sai validado: e-mail bem formado, canal e chat da lista que a plataforma libera.
    A lista aceita vários destinos, também da mesma forma, sem repetir nenhum e até `envio_automatico.LIMITE_DE_DESTINOS`.

    Um destino sem valor mantém o que a automação já tem (`atual`): a API nunca devolve o endereço inteiro, então quem
    edita não o reenvia. `manter` é a posição do destino na lista guardada; sem ela, vale o único da mesma forma.
    Enviar sozinho sem destino é recusado."""
    if not envio:
        return None
    guardados = (atual or {}).get("destinos") or ()
    destinos = []
    for item in envio.get("destinos") or ():
        ferramenta = item.get("ferramenta")
        valor = item.get("destino") or _destino_guardado(guardados, ferramenta, item.get("manter"))
        if not valor:
            raise AutomacaoInvalida(MENSAGEM_ENVIO_SEM_DESTINO)
        try:
            destinos.append({"ferramenta": ferramenta, "destino": envio_automatico.validar_destino(ferramenta, valor)})
        except envio_automatico.DestinoInvalido as erro:
            raise AutomacaoInvalida(erro.mensagem) from None
    try:
        envio_automatico.exigir_lista_valida(destinos)
    except envio_automatico.DestinoInvalido as erro:
        raise AutomacaoInvalida(erro.mensagem) from None
    sozinho = bool(envio.get("sozinho"))
    if not destinos:
        if sozinho:
            raise AutomacaoInvalida(MENSAGEM_ENVIO_SEM_DESTINO)
        return None
    return {
        "sozinho": sozinho,
        "liberar_texto_de_terceiros": sozinho and bool(envio.get("liberar_texto_de_terceiros")),
        "destinos": destinos,
    }


def _destino_guardado(guardados: Sequence[dict], ferramenta: str | None, posicao: int | None) -> str | None:
    """O destino que a automação já tem: o da `posicao` na lista guardada (se for da mesma ferramenta) ou, sem posição,
    o único guardado da `ferramenta`."""
    if posicao is not None:
        item = guardados[posicao] if 0 <= posicao < len(guardados) else None
        return item["destino"] if item and item["ferramenta"] == ferramenta else None
    da_ferramenta = [item["destino"] for item in guardados if item["ferramenta"] == ferramenta]
    return da_ferramenta[0] if len(da_ferramenta) == 1 else None


def envio_saida(envio: dict | None) -> dict | None:
    """O envio como a API devolve: o e-mail sai mascarado e nenhum destino sai inteiro (LGPD)."""
    if not envio:
        return None
    return {
        "sozinho": envio["sozinho"],
        "liberar_texto_de_terceiros": envio["liberar_texto_de_terceiros"],
        "resumo": envio_automatico.descrever_envio(envio),
        "destinos": [
            {
                "ferramenta": item["ferramenta"],
                "destino_exibido": envio_automatico.destino_como_exibir(item["ferramenta"], item["destino"]),
                # canal e chat vêm de uma lista da plataforma e o formulário precisa deles para marcar a escolha;
                # o endereço de e-mail, que é dado de uma pessoa, nunca sai
                **({} if item["ferramenta"] == envio_automatico.FERRAMENTA_EMAIL else {"destino": item["destino"]}),
            }
            for item in envio["destinos"]
        ],
    }


def envio_da_automacao(automacao: models.Automacao) -> envio_automatico.EnvioDaExecucao | None:
    """O que a rodada pode enviar: os destinos fixados e se saem sozinhos. None se a automação não fixa destino."""
    envio = automacao.envio
    if not envio:
        return None
    return envio_automatico.EnvioDaExecucao(
        destinos=envio_automatico.agrupar_destinos(envio["destinos"]),
        sozinho=bool(envio["sozinho"]),
        liberar_texto_de_terceiros=bool(envio["liberar_texto_de_terceiros"]),
    )


def exigir_horario_adiante(frequencia: str, instante: datetime) -> None:
    """A execução única precisa estar à frente (`agenda.ANTECEDENCIA_MINIMA`); as recorrentes sempre estão."""
    if frequencia != agenda.UMA_VEZ:
        return
    try:
        agenda.exigir_adiante(instante, datetime.now(UTC))
    except ValueError as erro:
        raise AutomacaoInvalida(str(erro)) from None


def exigir_vaga(sessao: Session, dono_id: str) -> None:
    ativas = sessao.scalar(
        select(func.count()).select_from(models.Automacao).where(
            models.Automacao.dono_id == dono_id, models.Automacao.ativa.is_(True)
        )
    )
    if ativas >= LIMITE_DE_ATIVAS:
        raise AutomacaoInvalida(MENSAGEM_LIMITE_DE_ATIVAS)


def exigir_agente_executavel(sessao: Session, acesso: Acesso, agente_id: str) -> models.Agente:
    """A linha do agente, se a pessoa pode executá-lo. 404 se ela não o vê; 403 se vê mas não pode executar (como ao
    abrir uma conversa)."""
    agentes = AgentesDoPedido(sessao, acesso, [agente_id])
    linha = agentes.linha_visivel(agente_id)
    agentes.exigir_execucao(linha)
    return linha


def novo_id_de_automacao() -> str:
    return f"au_{uuid.uuid4().hex}"


def proxima_execucao_de(automacao: models.Automacao, depois_de: datetime | None = None) -> datetime:
    return agenda.proxima_execucao(
        automacao.frequencia, automacao.dias_semana, automacao.hora, depois_de or datetime.now(UTC), automacao.data_unica
    )


def texto_da_agenda_de(automacao: models.Automacao) -> str:
    """"Todo dia às 09:00", "Amanhã, 09/12 às 09:00": a agenda como a pessoa lê."""
    return agenda.texto_da_agenda(
        automacao.frequencia, automacao.dias_semana, automacao.hora, automacao.data_unica, agenda.hoje_em_brasilia()
    )


def criar_automacao(
    sessao: Session,
    acesso: Acesso,
    *,
    nome: str,
    agente_id: str,
    instrucao: str,
    frequencia: str,
    dias_semana: list[int],
    hora: str,
    data: str | None = None,
    envio: dict | None = None,
    ativa: bool = True,
    criada_por: str = CRIADA_PELA_TELA,
) -> models.Automacao:
    """Cria a automação com as regras de toda criação (a rota `POST /automacoes` e a ferramenta `criar_automacao`):
    texto sem dado pessoal, agenda válida (e, na execução única, à frente), agente que a pessoa executa e vaga entre as
    ativas. Grava e devolve a linha."""
    nome = validar_nome(nome)
    instrucao = validar_instrucao(instrucao)
    frequencia, dias, hora, dia = validar_agenda(frequencia, dias_semana, hora, data)
    envio = validar_envio(envio)
    exigir_agente_executavel(sessao, acesso, agente_id)
    if ativa:
        exigir_vaga(sessao, acesso.conta.id)

    automacao = models.Automacao(
        id=novo_id_de_automacao(),
        dono_id=acesso.conta.id,
        agente_id=agente_id,
        nome=nome,
        instrucao=instrucao,
        frequencia=frequencia,
        dias_semana=dias,
        hora=hora,
        data_unica=dia,
        envio=envio,
        ativa=ativa,
        motivo_pausa=None if ativa else PAUSA_MANUAL,
        criada_por=criada_por,
    )
    automacao.proxima_execucao = proxima_execucao_de(automacao)
    if ativa:
        exigir_horario_adiante(frequencia, automacao.proxima_execucao)
    registrar_ciclo("AUTOMACAO_CRIADA", acesso.conta.id, automacao.id)
    sessao.add(automacao)
    sessao.commit()
    return automacao


# ---------------------------------------------------------------- auditoria do ciclo de vida
def registrar_ciclo(
    acao: str, id_usuario: str, automacao_id: str, execucao_id: str | None = None, permitido: bool = True
) -> None:
    """Um evento de auditoria do ciclo de vida (criar, editar, ativar, pausar, apagar, executar).

    Levanta se a gravação falhar: quem chama ainda não mudou nada, então sem rastro não há ação. Só ids no evento."""
    gravar_evento(seg.Evento(datetime.now(UTC), id_usuario, acao, automacao_id, permitido, execucao_id))


# ---------------------------------------------------------------- execução
def abrir_execucao(
    sessao: Session, automacao_id: str, origem: str, inicio: datetime | None = None
) -> models.AutomacaoExecucao:
    """A linha "rodando" de uma rodada, gravada antes de ela começar: quem olha a tela já vê que está em andamento."""
    execucao = models.AutomacaoExecucao(
        id=f"ae_{uuid.uuid4().hex}",
        automacao_id=automacao_id,
        execucao_id=uuid.uuid4().hex,
        origem=origem,
        situacao=RODANDO,
        inicio=inicio or datetime.now(UTC),
    )
    sessao.add(execucao)
    sessao.commit()
    return execucao


def executar_automacao(automacao_id: str, execucao_linha_id: str, llm) -> None:
    """Uma rodada da automação, com sessão própria. Não levanta: o que der errado vira `falhou` na linha da execução.

    Só ids e situação vão ao log, nunca a instrução nem a resposta."""
    with SessaoLocal() as sessao:
        automacao = sessao.get(models.Automacao, automacao_id)
        execucao = sessao.get(models.AutomacaoExecucao, execucao_linha_id)
        if automacao is None or execucao is None:
            return
        try:
            try:
                situacao, motivo = _rodar(sessao, automacao, execucao, llm)
            except Exception as erro:  # noqa: BLE001
                sessao.rollback()
                logger.error(
                    "automacao=%s execucao=%s rodada falhou: tipo=%s", automacao_id, execucao_linha_id, type(erro).__name__
                )
                situacao, motivo = FALHOU, MOTIVO_ERRO_INTERNO
            _encerrar(sessao, automacao, execucao, situacao, motivo)
        except Exception as erro:  # noqa: BLE001
            logger.error(
                "automacao=%s execucao=%s não foi possível encerrar a rodada: tipo=%s",
                automacao_id,
                execucao_linha_id,
                type(erro).__name__,
            )


def _rodar(sessao: Session, automacao: models.Automacao, execucao: models.AutomacaoExecucao, llm) -> tuple[str, str | None]:
    """A rodada em si. Devolve `(situação, motivo)`; quem encerra grava o resto."""
    try:
        acesso = montar_acesso(sessao, automacao.dono_id)  # o dono é lido de novo a cada rodada
    except AcessoRecusado:
        return NEGADA, MOTIVO_SEM_ACESSO
    except DiretorioIndisponivel:
        return FALHOU, MOTIVO_DIRETORIO
    if acesso.ferramentas is None:  # o perfil mudou para um que não usa ferramentas
        return NEGADA, MOTIVO_SEM_ACESSO

    agentes = AgentesDoPedido(sessao, acesso, [automacao.agente_id])
    if not agentes.linhas:
        return NEGADA, MOTIVO_SEM_ACESSO
    linha = agentes.linhas[0]
    agente = agentes.agentes[linha.id]
    try:
        agentes.plataforma.autorizar(acesso.pessoa, seg.Acao.EXECUTAR, agente, execucao.execucao_id)
    except AcessoNegado:
        return NEGADA, MOTIVO_SEM_ACESSO

    conversa = _abrir_conversa(sessao, automacao, linha, execucao)
    ferramentas_salvas, prompt_sistema = configuracao_do_agente(
        agente, linha.ferramentas or (), linha.instrucoes, linha.objetivo
    )
    uso = UsoDoTurno(acesso.conta.id, conversa.id, execucao.execucao_id)
    envio = envio_da_automacao(automacao)
    if envio is not None and execucao.origem != ORIGEM_AGENDA:
        envio.sozinho = False  # "rodar agora" é teste: a prévia fica na fila para o dono ver o que sairia
    try:
        with confirmacoes.com_origem(ORIGEM_DA_CONVERSA), envio_automatico.com_envio(envio):
            turno = executar_agente(
                agentes.plataforma,
                acesso.pessoa,
                agente,
                execucao.execucao_id,
                pergunta=automacao.instrucao,
                usuario_ferramentas=acesso.ferramentas,
                ferramentas_do_agente=catalogo.ferramentas_para_automacao(ferramentas_salvas),
                prompt_sistema="\n\n".join(
                    filter(None, (prompt_sistema, AVISO_DE_AUTOMACAO, envio_automatico.instrucao_para_o_agente(envio)))
                ),
                chamar_modelo=llm.como_chamar_modelo(ao_responder=uso.registrar),
                historico=(),
                estado=None,
                segundos_por_turno=configuracao.turno_segundos,
                max_passos=configuracao.automacoes_max_passos,
            )
    except AcessoNegado:  # perdeu o acesso entre a conferência e o turno
        return NEGADA, MOTIVO_SEM_ACESSO

    enviados = []
    if envio is not None and turno.tipo == "final":
        enviados = envio_automatico.enviar_sozinhas(
            envio,
            execucao.execucao_id,
            acesso.ferramentas,
            antes_de_enviar=lambda ferramenta: registrar_ciclo(
                ACAO_ENVIO_SOZINHO, acesso.conta.id, automacao.id, execucao.execucao_id
            ),
        )
    confirmacao = None
    if turno.tipo != "limite":
        confirmacao = confirmacoes.confirmacao_da_execucao(execucao.execucao_id, acesso.ferramentas)
    resposta = mensagem_do_agente(conversa.id, 1, turno, uso.uso, execucao.execucao_id, confirmacao)
    if enviados:  # o texto do modelo diz "aguardando"; a plataforma conta o que de fato aconteceu
        resposta.texto = f"{resposta.texto}\n\n{_texto_dos_envios(enviados)}"
    sessao.add(resposta)
    conversa.estado = turno.estado if turno.tipo == "pergunta" else None
    conversa.atualizada_em = resposta.criada_em
    sessao.commit()
    return _situacao_do_turno(turno, confirmacao, uso)


def _abrir_conversa(
    sessao: Session, automacao: models.Automacao, linha: models.Agente, execucao: models.AutomacaoExecucao
) -> models.Conversa:
    """A conversa desta rodada, com a instrução como mensagem da pessoa (a que o agente recebe)."""
    sufixo = f" · {em_brasilia(execucao.inicio):%d/%m %H:%M}"
    conversa = models.Conversa(
        id=novo_id("cv"),
        usuario_id=automacao.dono_id,
        agente_id=linha.id,
        titulo=automacao.nome[: TAMANHO_DO_TITULO - len(sufixo)] + sufixo,
        origem=ORIGEM_DA_CONVERSA,
        automacao_id=automacao.id,
    )
    sessao.add(conversa)
    sessao.add(
        models.Mensagem(
            id=novo_id("m"), conversa_id=conversa.id, ordem=0, autor="usuario", texto=automacao.instrucao
        )
    )
    execucao.conversa_id = conversa.id
    sessao.commit()
    return conversa


def _texto_dos_envios(enviados: list[envio_automatico.EnvioFeito]) -> str:
    """O que a plataforma enviou sozinha nesta rodada, uma linha por envio, sem o texto enviado."""
    linhas = []
    for envio in enviados:
        onde = f"{envio_automatico.NOMES[envio.ferramenta]} para {envio.destino}"
        linhas.append(f"Enviado sozinho ({onde}): {envio.mensagem}" if envio.saiu else f"Não saiu ({onde}): {envio.mensagem}")
    return "\n".join(linhas)


def _situacao_do_turno(turno, confirmacao: dict | None, uso: UsoDoTurno) -> tuple[str, str | None]:
    if uso.sem_registro:
        return FALHOU, MOTIVO_REGISTRO_DE_USO
    if turno.tipo == "limite":
        return FALHOU, turno.motivo
    if confirmacao is not None or turno.tipo == "pergunta":
        return AGUARDANDO_VOCE, None
    if PADRAO_SEM_NOVIDADES.match(turno.resposta.upper()):
        return SEM_NOVIDADES, None
    return CONCLUIDA, None


def _encerrar(
    sessao: Session, automacao: models.Automacao, execucao: models.AutomacaoExecucao, situacao: str, motivo: str | None
) -> None:
    """Fecha a linha da execução e aplica o que a situação pede: contar falha, pausar, descartar prévia."""
    agora = datetime.now(UTC)
    execucao.situacao = situacao
    execucao.motivo = motivo
    execucao.fim = None if situacao == AGUARDANDO_VOCE else agora
    automacao.falhas_seguidas = automacao.falhas_seguidas + 1 if situacao == FALHOU else 0
    pausa = None
    if situacao == NEGADA:
        pausa = PAUSA_SEM_ACESSO
    elif automacao.ativa and automacao.falhas_seguidas >= FALHAS_PARA_PAUSAR:
        pausa = PAUSA_FALHAS_SEGUIDAS
    if pausa is not None:
        automacao.ativa = False
        automacao.motivo_pausa = pausa
    sessao.commit()

    if situacao in (FALHOU, NEGADA):
        _descartar_previas_da_rodada(sessao, automacao, execucao, todas=situacao == NEGADA)
    logger.info("automacao=%s execucao=%s situacao=%s motivo=%s", automacao.id, execucao.id, situacao, motivo)
    registrar_ciclo(
        "AUTOMACAO_EXECUTADA", automacao.dono_id, automacao.id, execucao.execucao_id, permitido=situacao != NEGADA
    )
    if pausa is not None:
        registrar_ciclo(f"AUTOMACAO_PAUSADA_{pausa.upper()}", automacao.dono_id, automacao.id, execucao.execucao_id)


def _descartar_previas_da_rodada(
    sessao: Session, automacao: models.Automacao, execucao: models.AutomacaoExecucao, todas: bool
) -> None:
    """Nada espera a pessoa numa rodada que não deu certo (as prévias dela saem). Se o dono perdeu o acesso (`todas`),
    saem também as prévias das rodadas anteriores: sem acesso, ninguém as confirma."""
    try:
        if todas:
            descartar_previas(sessao, automacao.id, automacao.dono_id)
        else:
            _descartar(sessao, automacao.dono_id, {execucao.execucao_id}, _mensagens_do_agente(sessao, execucao.execucao_id))
        sessao.commit()
    except confirmacoes.DepositoIndisponivel:
        sessao.rollback()
        logger.error("automacao=%s execucao=%s prévia não descartada", automacao.id, execucao.id)


def encerrar_execucoes_interrompidas(sessao: Session) -> int:
    """Na subida: o que ficou "rodando" é de uma API que caiu no meio. Vira `falhou` com `motivo = "reinicio"`, sem contar
    como falha da automação (ela não errou). Devolve quantas eram."""
    presas = list(sessao.scalars(select(models.AutomacaoExecucao).where(models.AutomacaoExecucao.situacao == RODANDO)))
    agora = datetime.now(UTC)
    for execucao in presas:
        execucao.situacao = FALHOU
        execucao.motivo = MOTIVO_REINICIO
        execucao.fim = agora
    sessao.commit()
    return len(presas)


# ---------------------------------------------------------------- retomada e pendências
def cartao_pendente(mensagens: list[models.Mensagem], usuario) -> dict | None:
    """A prévia mais recente da conversa que ainda espera a pessoa, no estado de agora (`Confirmacao`, §4.9), ou None."""
    for mensagem in reversed(mensagens):
        if mensagem.autor == "agente" and mensagem.confirmacao:
            atual = confirmacoes.confirmacao_para_interface(mensagem.confirmacao.get("id"), usuario)
            if atual is not None:
                return atual
    return None


def _o_que_espera(mensagens: list[models.Mensagem], usuario) -> str | None:
    """`confirmacao` se a conversa tem prévia ainda na fila, `pergunta` se a última fala do agente é uma pergunta,
    ou None se nada espera a pessoa."""
    if cartao_pendente(mensagens, usuario) is not None:
        return TIPO_CONFIRMACAO
    ultima = mensagens[-1] if mensagens else None
    if ultima is not None and ultima.autor == "agente" and ultima.tipo == "pergunta":
        return TIPO_PERGUNTA
    return None


def previa_pendente_na_ultima_mensagem(mensagens: list[models.Mensagem], usuario) -> bool:
    """A última fala do agente é um cartão de confirmação que ainda espera a pessoa (está na fila)?"""
    ultima = mensagens[-1] if mensagens else None
    if ultima is None or ultima.autor != "agente" or not ultima.confirmacao:
        return False
    return confirmacoes.confirmacao_para_interface(ultima.confirmacao.get("id"), usuario) is not None


def atualizar_execucao_da_conversa(sessao: Session, conversa: models.Conversa, usuario) -> None:
    """Depois que a pessoa responde numa conversa automática, recalcula a situação da execução que a gerou: segue
    `aguardando_voce` se há nova pergunta ou prévia pendente, senão vira `concluida`. Em conversa comum não faz nada."""
    if conversa.origem != ORIGEM_DA_CONVERSA:
        return
    execucao = sessao.scalar(
        select(models.AutomacaoExecucao).where(
            models.AutomacaoExecucao.conversa_id == conversa.id,
            models.AutomacaoExecucao.situacao == AGUARDANDO_VOCE,
        )
    )
    if execucao is None or _o_que_espera(mensagens_da_conversa(sessao, conversa.id), usuario) is not None:
        return
    execucao.situacao = CONCLUIDA
    execucao.fim = datetime.now(UTC)
    sessao.commit()


def pendencias_do_dono(sessao: Session, dono_id: str, usuario) -> list[dict]:
    """O que espera o dono nas automações dele, da mais antiga para a mais nova.

    Execução marcada `aguardando_voce` cuja pergunta ou prévia não existe mais (a API reiniciou sem `CHAVE_CREDENCIAIS`,
    por exemplo) é fechada aqui como `concluida` com `motivo = "previa_perdida"`, para não ficar na caixa para sempre."""
    linhas = sessao.execute(
        select(models.AutomacaoExecucao, models.Automacao.nome, models.Conversa)
        .join(models.Automacao, models.Automacao.id == models.AutomacaoExecucao.automacao_id)
        .join(models.Conversa, models.Conversa.id == models.AutomacaoExecucao.conversa_id)
        .where(models.Automacao.dono_id == dono_id, models.AutomacaoExecucao.situacao == AGUARDANDO_VOCE)
        .order_by(models.Conversa.atualizada_em)
    ).all()
    itens = []
    perdidas = False
    for execucao, nome, conversa in linhas:
        mensagens = mensagens_da_conversa(sessao, conversa.id)
        tipo = _o_que_espera(mensagens, usuario)
        if tipo is None:
            execucao.situacao = CONCLUIDA
            execucao.motivo = MOTIVO_PREVIA_PERDIDA
            execucao.fim = datetime.now(UTC)
            perdidas = True
            continue
        itens.append(
            {
                "automacao_id": execucao.automacao_id,
                "automacao_nome": nome,
                "execucao_id": execucao.id,
                "conversa_id": conversa.id,
                "tipo": tipo,
                "confirmacao": cartao_pendente(mensagens, usuario) if tipo == TIPO_CONFIRMACAO else None,
                "desde": conversa.atualizada_em,
            }
        )
    if perdidas:
        sessao.commit()
    return itens


def descartar_previas(sessao: Session, automacao_id: str, dono_id: str) -> int:
    """Descarta as prévias que as conversas desta automação deixaram esperando o dono (a automação foi apagada) e marca
    como `cancelada` o cartão de cada uma. `confirmacoes.DepositoIndisponivel` sobe se o depósito não apagar."""
    execucoes = set(
        sessao.scalars(
            select(models.AutomacaoExecucao.execucao_id).where(models.AutomacaoExecucao.automacao_id == automacao_id)
        )
    )
    mensagens = list(
        sessao.scalars(
            select(models.Mensagem)
            .join(models.Conversa, models.Conversa.id == models.Mensagem.conversa_id)
            .where(models.Conversa.automacao_id == automacao_id, models.Mensagem.autor == "agente")
        )
    )
    execucoes |= {mensagem.execucao_id for mensagem in mensagens if mensagem.execucao_id}
    return _descartar(sessao, dono_id, execucoes, mensagens)


def _mensagens_do_agente(sessao: Session, execucao_id: str) -> list[models.Mensagem]:
    return list(
        sessao.scalars(
            select(models.Mensagem).where(models.Mensagem.execucao_id == execucao_id, models.Mensagem.autor == "agente")
        )
    )


def _descartar(sessao: Session, dono_id: str, execucoes: set[str], mensagens: list[models.Mensagem]) -> int:
    """Tira as prévias da fila e do depósito e só depois marca os cartões como `cancelada`: o depósito grava com outra
    sessão, que não pode esbarrar numa escrita nossa ainda aberta."""
    descartadas = confirmacoes.descartar_da_execucao(execucoes, dono_id)
    for mensagem in mensagens:
        if mensagem.confirmacao and mensagem.confirmacao.get("situacao") == confirmacoes.PENDENTE:
            mensagem.confirmacao = {**mensagem.confirmacao, "situacao": confirmacoes.CANCELADA}
    return descartadas


# ---------------------------------------------------------------- consultas para a tela
def rodando_agora(sessao: Session, automacao_id: str, agora: datetime | None = None) -> bool:
    """Há uma rodada desta automação em andamento?"""
    desde = (agora or datetime.now(UTC)) - RODANDO_VALE_POR
    return (
        sessao.scalar(
            select(func.count())
            .select_from(models.AutomacaoExecucao)
            .where(
                models.AutomacaoExecucao.automacao_id == automacao_id,
                models.AutomacaoExecucao.situacao == RODANDO,
                models.AutomacaoExecucao.inicio >= desde,
            )
        )
        > 0
    )


def ultima_execucao(sessao: Session, automacao_id: str) -> models.AutomacaoExecucao | None:
    return sessao.scalar(
        select(models.AutomacaoExecucao)
        .where(models.AutomacaoExecucao.automacao_id == automacao_id)
        .order_by(models.AutomacaoExecucao.inicio.desc())
        .limit(1)
    )


def ultimas_execucoes(sessao: Session, automacao_id: str, limite: int = EXECUCOES_NO_DETALHE) -> list:
    return list(
        sessao.scalars(
            select(models.AutomacaoExecucao)
            .where(models.AutomacaoExecucao.automacao_id == automacao_id)
            .order_by(models.AutomacaoExecucao.inicio.desc())
            .limit(limite)
        )
    )

