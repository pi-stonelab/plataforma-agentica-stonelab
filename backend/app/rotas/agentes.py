"""GET /agentes e GET /agentes/{id} (frontend/CONTRATO_API.md, §4.2, §5.4 e §5.5)."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from seguranca import permissoes as seg
from sqlalchemy.orm import Session

from app import models
from app.agentes_do_pedido import AgentesDoPedido
from app.auth import AcessoAtual
from app.datas import iso
from app.db import obter_sessao
from app.permissoes import acoes_permitidas, nome_da_area, relacao_com

router = APIRouter(tags=["agentes"])


class Dono(BaseModel):
    id: str
    nome: str


class AgenteSaida(BaseModel):
    id: str
    nome: str
    objetivo: str
    area: str | None
    dono: Dono
    ferramentas: list[str]
    ativo: bool
    criado_em: str
    relacao: str
    acoes: list[str]


@router.get("/agentes", response_model=list[AgenteSaida])
def listar_agentes(acesso: AcessoAtual, sessao: Annotated[Session, Depends(obter_sessao)]) -> list[AgenteSaida]:
    """Os agentes que a pessoa pode VER, inclusive os desativados: ativos primeiro, depois por nome."""
    contexto = AgentesDoPedido(sessao, acesso)
    visiveis = [linha for linha in contexto.linhas if contexto.pode(seg.Acao.VER, linha.id)]
    visiveis.sort(key=lambda linha: (not linha.ativo, linha.nome))
    return [saida_do_agente(contexto, linha) for linha in visiveis]


@router.get("/agentes/{agente_id}", response_model=AgenteSaida)
def obter_agente(
    agente_id: str, acesso: AcessoAtual, sessao: Annotated[Session, Depends(obter_sessao)]
) -> AgenteSaida:
    """Um agente. 404 se não existe ou se a pessoa não pode VER (para não revelar que existe)."""
    contexto = AgentesDoPedido(sessao, acesso, [agente_id])
    linha = contexto.linha_visivel(agente_id)
    return saida_do_agente(contexto, linha)


def saida_do_agente(contexto: AgentesDoPedido, linha: models.Agente) -> AgenteSaida:
    agente = contexto.agentes[linha.id]
    return AgenteSaida(
        id=linha.id,
        nome=linha.nome,
        objetivo=linha.objetivo,
        area=nome_da_area(agente.area),
        dono=Dono(id=linha.dono_id, nome=contexto.nome_do_dono(linha.dono_id)),
        ferramentas=contexto.ferramentas(linha),
        ativo=linha.ativo,
        criado_em=iso(linha.criado_em),
        relacao=relacao_com(contexto.acesso.pessoa, agente),
        acoes=acoes_permitidas(contexto.acesso.pessoa, agente),
    )
