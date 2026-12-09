"""GET /monitoramento/resumo, /uso-diario, /agentes e /alertas (frontend/CONTRATO_API.md, §6.5).

O escopo (pessoal, da área ou da plataforma) é decidido em `app/monitoramento.py` a partir do perfil lido do banco;
GestorDeAcessos recebe 403 (AcessoNegado). Aqui só ficam o formato de saída e o parâmetro `dias`.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import monitoramento
from app.auth import AcessoAtual
from app.db import obter_sessao

router = APIRouter(prefix="/monitoramento", tags=["monitoramento"])

Dias = Annotated[int, Query(ge=1, le=monitoramento.MAXIMO_DE_DIAS)]
SessaoDoPedido = Annotated[Session, Depends(obter_sessao)]


class ResumoSaida(BaseModel):
    escopo: Literal["pessoal", "area", "plataforma"]
    rotulo_escopo: str
    dias: int
    gasto_mes: float
    limite_mes: float | None  # None: o perfil não tem limite
    custo_periodo: float
    execucoes: int
    erros: int
    taxa_erro: float
    chamadas_modelo: int
    tokens_entrada: int
    tokens_saida: int
    latencia_media_ms: int
    aviso_custo: str  # o custo é simulado: a tela mostra este texto perto dos valores


class DiaSaida(BaseModel):
    dia: str
    custo: float
    execucoes: int
    erros: int
    tokens: int


class AgenteSaida(BaseModel):
    agente_id: str
    nome: str
    area: str | None
    ativo: bool
    execucoes: int
    taxa_sucesso: float
    latencia_media_ms: int
    tokens: int
    custo: float
    ultimo_uso: str
    saude: Literal["saudavel", "atencao", "critico", "inativo"]


class AgenteDoAlerta(BaseModel):
    id: str
    nome: str


class AlertaSaida(BaseModel):
    id: str
    nivel: Literal["erro", "aviso", "info"]
    agente: AgenteDoAlerta | None  # None: alerta da própria conta (limite de gasto, automação pausada)
    falha: str
    etapa: str
    quando: str
    ocorrencias: int
    o_que_fazer: str


@router.get("/resumo", response_model=ResumoSaida)
def ler_resumo(acesso: AcessoAtual, sessao: SessaoDoPedido, dias: Dias = 30) -> dict:
    return monitoramento.resumo(sessao, acesso, dias)


@router.get("/uso-diario", response_model=list[DiaSaida])
def ler_uso_diario(acesso: AcessoAtual, sessao: SessaoDoPedido, dias: Dias = 30) -> list[dict]:
    return monitoramento.uso_diario(sessao, acesso, dias)


@router.get("/agentes", response_model=list[AgenteSaida])
def ler_agentes(acesso: AcessoAtual, sessao: SessaoDoPedido, dias: Dias = 30) -> list[dict]:
    return monitoramento.por_agente(sessao, acesso, dias)


@router.get("/alertas", response_model=list[AlertaSaida])
def ler_alertas(acesso: AcessoAtual, sessao: SessaoDoPedido) -> list[dict]:
    return monitoramento.alertas(sessao, acesso)
