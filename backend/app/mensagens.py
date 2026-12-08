"""Mensagens e ids de conversa no banco, o que o chat (`rotas/conversas.py`) e as automações (`automacoes.py`) repartem."""

import uuid
from datetime import UTC, datetime

from agentes.agente_atendimento.agente import Turno
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.orquestrador import Uso

TAMANHO_DO_TITULO = 60


def novo_id(prefixo: str) -> str:
    return f"{prefixo}-{uuid.uuid4().hex}"


def mensagens_da_conversa(sessao: Session, conversa_id: str) -> list[models.Mensagem]:
    return list(
        sessao.scalars(
            select(models.Mensagem)
            .where(models.Mensagem.conversa_id == conversa_id)
            .order_by(models.Mensagem.ordem)
        )
    )


def proxima_ordem(sessao: Session, conversa_id: str) -> int:
    mensagens = mensagens_da_conversa(sessao, conversa_id)
    return mensagens[-1].ordem + 1 if mensagens else 0


def historico_de(mensagens: list[models.Mensagem]) -> list[tuple[str, str]]:
    """Pares (mensagem da pessoa, resposta do agente) dos turnos anteriores, para o motor."""
    pares = []
    pergunta = None
    for mensagem in mensagens:
        if mensagem.autor == "usuario":
            pergunta = mensagem.texto
        elif pergunta is not None:
            pares.append((pergunta, mensagem.texto))
            pergunta = None
    return pares


def mensagem_do_agente(
    conversa_id: str, ordem: int, turno: Turno, uso: Uso, execucao_id: str, confirmacao: dict | None
) -> models.Mensagem:
    """A resposta do agente a um turno. Com prévia esperando a pessoa, o tipo é "confirmacao" (cartão da interface)."""
    return models.Mensagem(
        id=novo_id("m"),
        conversa_id=conversa_id,
        ordem=ordem,
        autor="agente",
        texto=turno.resposta,
        tipo="confirmacao" if confirmacao else turno.tipo,
        motivo=turno.motivo,
        confirmacao=confirmacao,
        trajetoria=list(turno.trajetoria),
        uso=uso.como_dict(),
        execucao_id=execucao_id,
        criada_em=datetime.now(UTC),
    )
