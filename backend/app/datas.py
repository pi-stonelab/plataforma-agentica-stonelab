"""Datas no formato do contrato: ISO 8601 com o fuso de Brasília."""

from datetime import UTC, datetime, timedelta, timezone

# Brasília sem horário de verão desde 2019. Fuso fixo para não depender do pacote tzdata no Windows.
BRASILIA = timezone(timedelta(hours=-3), "America/Sao_Paulo")


def em_utc(momento: datetime) -> datetime:
    """O SQLite devolve datas sem fuso: ali o valor gravado é UTC."""
    if momento.tzinfo is None:
        return momento.replace(tzinfo=UTC)
    return momento.astimezone(UTC)


def em_brasilia(momento: datetime) -> datetime:
    return em_utc(momento).astimezone(BRASILIA)


def iso(momento: datetime) -> str:
    """`2026-11-12T14:03:00-03:00`."""
    return em_brasilia(momento).isoformat(timespec="seconds")
