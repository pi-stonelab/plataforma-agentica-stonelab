"""Automações (frontend/CONTRATO_API.md, §6.7): agentes que rodam sozinhos numa agenda, em nome do dono.

Só perfis com ferramentas usam estas rotas (os outros recebem 403 genérico). A automação é só do dono: a de outra pessoa
responde 404. A regra de cada rodada está em `app/automacoes.py`; a agenda, em `app/agenda.py`.
"""

from collections import Counter
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from ferramentas import confirmacoes, envio_automatico
from pydantic import BaseModel, Field
from seguranca.permissoes import AcessoNegado
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app import agenda, automacoes, interpretar_automacao, models, sugestoes_automacao
from app.agendador import Agendador
from app.agentes_do_pedido import AgentesDoPedido
from app.auth import AcessoAtual
from app.config import configuracao
from app.datas import iso
from app.db import obter_sessao
from app.permissoes import Acesso
from app.rotas.conversas import obter_llm

router = APIRouter(tags=["automacoes"])

MENSAGEM_AUTOMACAO = "Automação não encontrada."
MENSAGEM_JA_RODANDO = "Esta automação já está rodando. Espere terminar para rodar de novo."
MENSAGEM_DEPOSITO = "Não foi possível descartar as prévias pendentes. Nada foi apagado; tente de novo em instantes."
MODO_MOCK = "mock"


class DestinoDoEnvio(BaseModel):
    ferramenta: str
    destino: str | None = None  # vazio: mantém o destino que a automação já tem (o da `manter`, ou o único desta forma)
    manter: int | None = Field(default=None, ge=0)  # posição, na lista guardada, do destino a manter


class EnvioDaAutomacao(BaseModel):
    sozinho: bool = False
    liberar_texto_de_terceiros: bool = False
    destinos: list[DestinoDoEnvio] = Field(default_factory=list, max_length=envio_automatico.LIMITE_DE_DESTINOS)


class NovaAutomacao(BaseModel):
    nome: str
    agente_id: str
    instrucao: str
    frequencia: str
    dias_semana: list[int] = Field(default_factory=list)
    hora: str
    data: str | None = None  # AAAA-MM-DD, só na frequência uma_vez
    envio: EnvioDaAutomacao | None = None
    ativa: bool = True


class EdicaoDaAutomacao(BaseModel):
    """Campos parciais: o que não vem não muda."""

    nome: str | None = None
    agente_id: str | None = None
    instrucao: str | None = None
    frequencia: str | None = None
    dias_semana: list[int] | None = None
    hora: str | None = None
    data: str | None = None
    envio: EnvioDaAutomacao | None = None  # vazio apaga o envio; os destinos sem valor mantêm o que já está guardado
    ativa: bool | None = None


class Frase(BaseModel):
    frase: str


def exigir_perfil_com_ferramentas(acesso: AcessoAtual) -> Acesso:
    """Admin, Auditor e Gestor de Acessos não usam ferramentas e, por isso, não criam automação."""
    if acesso.ferramentas is None:
        raise AcessoNegado
    return acesso


AcessoComFerramentas = Annotated[Acesso, Depends(exigir_perfil_com_ferramentas)]


def obter_agendador(request: Request) -> Agendador:
    """O agendador criado na subida da API (main.ciclo_de_vida). Os testes trocam por um que roda na hora."""
    return request.app.state.agendador


# ---------------------------------------------------------------- rotas
@router.get("/automacoes")
def listar_automacoes(acesso: AcessoComFerramentas, sessao: Annotated[Session, Depends(obter_sessao)]) -> list[dict]:
    linhas = sessao.scalars(
        select(models.Automacao)
        .where(models.Automacao.dono_id == acesso.conta.id)
        .order_by(models.Automacao.criada_em.desc())
    )
    pendencias = _pendencias_por_automacao(sessao, acesso)
    return [automacao_saida(sessao, linha, pendencias[linha.id]) for linha in linhas]


@router.post("/automacoes", status_code=status.HTTP_201_CREATED)
def criar_automacao(
    pedido: NovaAutomacao, acesso: AcessoComFerramentas, sessao: Annotated[Session, Depends(obter_sessao)]
) -> dict:
    automacao = automacoes.criar_automacao(
        sessao,
        acesso,
        nome=pedido.nome,
        agente_id=pedido.agente_id,
        instrucao=pedido.instrucao,
        frequencia=pedido.frequencia,
        dias_semana=pedido.dias_semana,
        hora=pedido.hora,
        data=pedido.data,
        envio=pedido.envio.model_dump() if pedido.envio else None,
        ativa=pedido.ativa,
    )
    return automacao_saida(sessao, automacao, 0)


@router.get("/automacoes/pendencias")
def listar_pendencias(acesso: AcessoComFerramentas, sessao: Annotated[Session, Depends(obter_sessao)]) -> dict:
    """O que espera o dono, da mais antiga para a mais nova: a caixa "Aguardando você" e o selo da barra lateral."""
    itens = automacoes.pendencias_do_dono(sessao, acesso.conta.id, acesso.ferramentas)
    return {"total": len(itens), "itens": [{**item, "desde": iso(item["desde"])} for item in itens]}


@router.post("/automacoes/interpretar")
def interpretar_frase(
    pedido: Frase,
    acesso: AcessoComFerramentas,
    sessao: Annotated[Session, Depends(obter_sessao)],
    llm: Annotated[object, Depends(obter_llm)],
) -> dict:
    """A frase vira uma sugestão ("Entendi assim: ...") para a pessoa confirmar ou corrigir. Não grava nada."""
    frase = interpretar_automacao.validar_frase(pedido.frase)
    candidatos, id_do_geral = interpretar_automacao.candidatos_executaveis(AgentesDoPedido(sessao, acesso))
    reescrever = (
        interpretar_automacao.reescrever_com_modelo(llm, acesso.conta.id)
        if configuracao.llm_modo != MODO_MOCK
        else None
    )
    return interpretar_automacao.interpretar(frase, candidatos, id_do_geral, reescrever)


@router.get("/automacoes/destinos")
def listar_destinos(acesso: AcessoComFerramentas) -> dict:
    """Os canais do Slack e os chats do Telegram que o formulário oferece como destino do envio de uma automação, e quais
    formas de envio já funcionam para a pessoa (`prontidao`)."""
    id_usuario = acesso.ferramentas.id_usuario
    return {**envio_automatico.destinos_liberados(id_usuario), "prontidao": envio_automatico.prontidao(id_usuario)}


@router.get("/automacoes/sugestoes")
def listar_sugestoes(acesso: AcessoComFerramentas, sessao: Annotated[Session, Depends(obter_sessao)]) -> list[dict]:
    """De 3 a 6 automações prontas para a área do cargo, que a pessoa abre no formulário e ajusta."""
    return sugestoes_automacao.sugestoes_da_pessoa(sessao, acesso)


@router.get("/automacoes/{automacao_id}")
def obter_automacao(
    automacao_id: str, acesso: AcessoComFerramentas, sessao: Annotated[Session, Depends(obter_sessao)]
) -> dict:
    automacao = automacao_do_dono(sessao, automacao_id, acesso.conta.id)
    pendencias = _pendencias_por_automacao(sessao, acesso)
    return {
        **automacao_saida(sessao, automacao, pendencias[automacao.id]),
        "execucoes": [execucao_saida(e) for e in automacoes.ultimas_execucoes(sessao, automacao.id)],
    }


@router.patch("/automacoes/{automacao_id}")
def editar_automacao(
    automacao_id: str,
    pedido: EdicaoDaAutomacao,
    acesso: AcessoComFerramentas,
    sessao: Annotated[Session, Depends(obter_sessao)],
) -> dict:
    automacao = automacao_do_dono(sessao, automacao_id, acesso.conta.id)
    enviados = pedido.model_fields_set
    mudancas: dict = {}
    if "nome" in enviados:
        mudancas["nome"] = automacoes.validar_nome(pedido.nome or "")
    if "instrucao" in enviados:
        mudancas["instrucao"] = automacoes.validar_instrucao(pedido.instrucao or "")
    if "agente_id" in enviados and pedido.agente_id != automacao.agente_id:
        automacoes.exigir_agente_executavel(sessao, acesso, pedido.agente_id or "")
        mudancas["agente_id"] = pedido.agente_id
    if "envio" in enviados:
        mudancas["envio"] = automacoes.validar_envio(pedido.envio.model_dump() if pedido.envio else None, automacao.envio)
    muda_a_agenda = bool(enviados & {"frequencia", "dias_semana", "hora", "data"})
    if muda_a_agenda:
        frequencia, dias, hora, dia = automacoes.validar_agenda(
            pedido.frequencia if "frequencia" in enviados else automacao.frequencia,
            pedido.dias_semana if "dias_semana" in enviados else automacao.dias_semana,
            pedido.hora if "hora" in enviados else automacao.hora,
            pedido.data if "data" in enviados else automacao.data_unica,
        )
        mudancas.update(frequencia=frequencia, dias_semana=dias, hora=hora, data_unica=dia)
    ativar = pedido.ativa is True and not automacao.ativa
    pausar = pedido.ativa is False and automacao.ativa
    if ativar:
        automacoes.exigir_vaga(sessao, acesso.conta.id)
    if (muda_a_agenda or ativar) and (automacao.ativa or ativar) and not pausar:
        _exigir_execucao_unica_adiante(automacao, mudancas)

    eventos = ["AUTOMACAO_EDITADA"] if mudancas else []
    eventos += ["AUTOMACAO_ATIVADA"] if ativar else []
    eventos += [f"AUTOMACAO_PAUSADA_{automacoes.PAUSA_MANUAL.upper()}"] if pausar else []
    for acao in eventos:  # antes de mudar qualquer coisa: sem rastro, sem ação
        automacoes.registrar_ciclo(acao, acesso.conta.id, automacao.id)

    for campo, valor in mudancas.items():
        setattr(automacao, campo, valor)
    if ativar:
        automacao.ativa = True
        automacao.motivo_pausa = None
        automacao.falhas_seguidas = 0
    if pausar:
        automacao.ativa = False
        automacao.motivo_pausa = automacoes.PAUSA_MANUAL
    if muda_a_agenda or ativar:
        automacao.proxima_execucao = automacoes.proxima_execucao_de(automacao)
    sessao.commit()
    return automacao_saida(sessao, automacao, _pendencias_por_automacao(sessao, acesso)[automacao.id])


@router.delete("/automacoes/{automacao_id}", status_code=status.HTTP_204_NO_CONTENT)
def apagar_automacao(
    automacao_id: str, acesso: AcessoComFerramentas, sessao: Annotated[Session, Depends(obter_sessao)]
) -> Response:
    """Apaga a automação e o histórico de execuções dela. As conversas ficam (sem o vínculo) e as prévias pendentes
    são descartadas: o conteúdo some e o cartão passa a "cancelada"."""
    automacao = automacao_do_dono(sessao, automacao_id, acesso.conta.id)
    automacoes.registrar_ciclo("AUTOMACAO_APAGADA", acesso.conta.id, automacao.id)
    try:
        automacoes.descartar_previas(sessao, automacao.id, acesso.conta.id)
    except confirmacoes.DepositoIndisponivel:
        sessao.rollback()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=MENSAGEM_DEPOSITO) from None
    sessao.execute(
        update(models.Conversa).where(models.Conversa.automacao_id == automacao.id).values(automacao_id=None)
    )
    sessao.execute(
        update(models.Mensagem).where(models.Mensagem.automacao_id == automacao.id).values(automacao_id=None)
    )
    sessao.execute(delete(models.AutomacaoExecucao).where(models.AutomacaoExecucao.automacao_id == automacao.id))
    sessao.delete(automacao)
    sessao.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/automacoes/{automacao_id}/rodar", status_code=status.HTTP_202_ACCEPTED)
def rodar_agora(
    automacao_id: str,
    acesso: AcessoComFerramentas,
    sessao: Annotated[Session, Depends(obter_sessao)],
    agendador: Annotated[Agendador, Depends(obter_agendador)],
) -> dict:
    """Entrega uma rodada ao mesmo pool do agendador e responde na hora; a tela acompanha pelo `GET`. Funciona também
    com a automação pausada, para testar antes de ativar. Com uma rodada dela ainda em andamento: 409."""
    automacao = automacao_do_dono(sessao, automacao_id, acesso.conta.id)
    if automacoes.rodando_agora(sessao, automacao.id):
        raise HTTPException(status.HTTP_409_CONFLICT, detail=MENSAGEM_JA_RODANDO)
    execucao = automacoes.abrir_execucao(sessao, automacao.id, automacoes.ORIGEM_MANUAL)
    saida = execucao_saida(execucao)
    agendador.entregar(automacao.id, execucao.id)
    return saida


# ---------------------------------------------------------------- apoio
def _exigir_execucao_unica_adiante(automacao: models.Automacao, mudancas: dict) -> None:
    """A agenda que vai valer (a atual com as mudanças) não pode ser uma execução única já vencida ou colada em agora."""
    agenda_final = {
        campo: mudancas.get(campo, getattr(automacao, campo))
        for campo in ("frequencia", "dias_semana", "hora", "data_unica")
    }
    if agenda_final["frequencia"] != agenda.UMA_VEZ:
        return
    instante = agenda.instante_da_data(agenda_final["data_unica"], agenda_final["hora"])
    automacoes.exigir_horario_adiante(agenda.UMA_VEZ, instante)


def automacao_do_dono(sessao: Session, automacao_id: str, dono_id: str) -> models.Automacao:
    """A automação, filtrada pelo dono na própria consulta. De outra pessoa: 404."""
    automacao = sessao.scalar(
        select(models.Automacao).where(models.Automacao.id == automacao_id, models.Automacao.dono_id == dono_id)
    )
    if automacao is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=MENSAGEM_AUTOMACAO)
    return automacao


def _pendencias_por_automacao(sessao: Session, acesso: Acesso) -> Counter:
    itens = automacoes.pendencias_do_dono(sessao, acesso.conta.id, acesso.ferramentas)
    return Counter(item["automacao_id"] for item in itens)


def automacao_saida(sessao: Session, automacao: models.Automacao, pendencias: int) -> dict:
    """`Automacao` (§6.7). A próxima execução só existe para a automação ativa."""
    agente = sessao.get(models.Agente, automacao.agente_id)
    ultima = automacoes.ultima_execucao(sessao, automacao.id)
    return {
        "id": automacao.id,
        "nome": automacao.nome,
        "agente_id": automacao.agente_id,
        "agente_nome": agente.nome if agente else None,
        "instrucao": automacao.instrucao,
        "frequencia": automacao.frequencia,
        "dias_semana": automacao.dias_semana,
        "hora": automacao.hora,
        "data": automacao.data_unica.isoformat() if automacao.data_unica else None,
        "envio": automacoes.envio_saida(automacao.envio),
        "agenda_texto": automacoes.texto_da_agenda_de(automacao),
        "ativa": automacao.ativa,
        "motivo_pausa": automacao.motivo_pausa,
        "falhas_seguidas": automacao.falhas_seguidas,
        "proxima_execucao": iso(automacao.proxima_execucao) if automacao.ativa else None,
        "ultima_execucao": (
            {
                "id": ultima.id,
                "situacao": ultima.situacao,
                "inicio": iso(ultima.inicio),
                "conversa_id": ultima.conversa_id,
            }
            if ultima
            else None
        ),
        "pendencias": pendencias,
        "criada_por": automacao.criada_por,
        "criada_em": iso(automacao.criada_em),
    }


def execucao_saida(execucao: models.AutomacaoExecucao) -> dict:
    """`ExecucaoAutomacao` (§6.7)."""
    return {
        "id": execucao.id,
        "automacao_id": execucao.automacao_id,
        "conversa_id": execucao.conversa_id,
        "origem": execucao.origem,
        "situacao": execucao.situacao,
        "motivo": execucao.motivo,
        "inicio": iso(execucao.inicio),
        "fim": iso(execucao.fim) if execucao.fim else None,
    }
