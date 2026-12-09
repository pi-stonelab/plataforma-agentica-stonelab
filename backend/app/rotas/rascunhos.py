"""A criação guiada de agentes (frontend/CONTRATO_API.md, §6.4): rascunho, proposta, ajuste, teste e criação.

A edição de um agente que já existe usa o mesmo rascunho (`POST /agentes/{id}/edicao`, depois `POST /rascunhos/{id}/salvar`);
a rota de abrir fica aqui, e não em `rotas/agentes.py`, porque o rascunho é o que ela devolve.

Um rascunho é da pessoa que o abriu; o de outra pessoa responde 404. Admin, Auditor e Gestor de Acessos não usam
ferramentas e, por isso, não criam agente: 403. As regras estão em `app/criacao_de_agentes.py`.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import criacao_de_agentes as criacao
from app.agentes_do_pedido import AgentesDoPedido
from app.db import obter_sessao
from app.rotas.agentes import AgenteSaida, saida_do_agente
from app.rotas.automacoes import AcessoComFerramentas
from app.rotas.conversas import obter_llm

router = APIRouter(tags=["rascunhos"])


class NovoRascunho(BaseModel):
    descricao: str


class Respostas(BaseModel):
    respostas: dict[str, str | list[str]]


class Ajuste(BaseModel):
    texto: str


class CamposDaFicha(BaseModel):
    """Todos opcionais: o que não vem não muda."""

    nome: str | None = None
    objetivo: str | None = None
    instrucoes: str | None = None
    ferramentas: list[str] | None = None  # nomes; substitui a lista inteira
    usos_mes_estimados: int | None = None


class Edicao(BaseModel):
    ficha: CamposDaFicha


class Exemplo(BaseModel):
    exemplo: str


class Aprovacao(BaseModel):
    visibilidade: str = "privado"


@router.post("/rascunhos", status_code=status.HTTP_201_CREATED)
def abrir_rascunho(
    pedido: NovoRascunho,
    acesso: AcessoComFerramentas,
    sessao: Annotated[Session, Depends(obter_sessao)],
    llm: Annotated[object, Depends(obter_llm)],
) -> dict:
    """A descrição vira uma proposta pronta: nome, objetivo, roteiro e ferramentas. Perguntas só se faltar algo."""
    rascunho = criacao.abrir_rascunho(sessao, acesso, llm, pedido.descricao)
    return criacao.rascunho_para_interface(rascunho, acesso, sessao)


@router.get("/rascunhos/{rascunho_id}")
def obter_rascunho(
    rascunho_id: str, acesso: AcessoComFerramentas, sessao: Annotated[Session, Depends(obter_sessao)]
) -> dict:
    return criacao.rascunho_para_interface(criacao.rascunho_da_pessoa(sessao, rascunho_id, acesso), acesso, sessao)


@router.post("/rascunhos/{rascunho_id}/respostas")
def responder_perguntas(
    rascunho_id: str,
    pedido: Respostas,
    acesso: AcessoComFerramentas,
    sessao: Annotated[Session, Depends(obter_sessao)],
    llm: Annotated[object, Depends(obter_llm)],
) -> dict:
    rascunho = criacao.rascunho_da_pessoa(sessao, rascunho_id, acesso)
    criacao.responder(sessao, acesso, llm, rascunho, pedido.respostas)
    return criacao.rascunho_para_interface(rascunho, acesso, sessao)


@router.post("/rascunhos/{rascunho_id}/ajustes")
def ajustar_rascunho(
    rascunho_id: str,
    pedido: Ajuste,
    acesso: AcessoComFerramentas,
    sessao: Annotated[Session, Depends(obter_sessao)],
    llm: Annotated[object, Depends(obter_llm)],
) -> dict:
    rascunho = criacao.rascunho_da_pessoa(sessao, rascunho_id, acesso)
    criacao.ajustar(sessao, acesso, llm, rascunho, pedido.texto)
    return criacao.rascunho_para_interface(rascunho, acesso, sessao)


@router.patch("/rascunhos/{rascunho_id}")
def editar_rascunho(
    rascunho_id: str,
    pedido: Edicao,
    acesso: AcessoComFerramentas,
    sessao: Annotated[Session, Depends(obter_sessao)],
) -> dict:
    rascunho = criacao.rascunho_da_pessoa(sessao, rascunho_id, acesso)
    criacao.editar(sessao, acesso, rascunho, pedido.ficha.model_dump())
    return criacao.rascunho_para_interface(rascunho, acesso, sessao)


@router.post("/rascunhos/{rascunho_id}/simulacao")
def simular_rascunho(
    rascunho_id: str,
    pedido: Exemplo,
    acesso: AcessoComFerramentas,
    sessao: Annotated[Session, Depends(obter_sessao)],
    llm: Annotated[object, Depends(obter_llm)],
) -> dict:
    """Roda o rascunho com as suas permissões, só com leitura e cálculo. Marca o rascunho como testado."""
    rascunho = criacao.rascunho_da_pessoa(sessao, rascunho_id, acesso)
    return criacao.simular(sessao, acesso, llm, rascunho, pedido.exemplo)


@router.post("/rascunhos/{rascunho_id}/aprovar", status_code=status.HTTP_201_CREATED, response_model=AgenteSaida)
def aprovar_rascunho(
    rascunho_id: str,
    pedido: Aprovacao,
    acesso: AcessoComFerramentas,
    sessao: Annotated[Session, Depends(obter_sessao)],
) -> AgenteSaida:
    """Cria o agente, com a pessoa como dona. `visibilidade`: `privado` (padrão) ou `publico`."""
    rascunho = criacao.rascunho_da_pessoa(sessao, rascunho_id, acesso)
    linha = criacao.aprovar(sessao, acesso, rascunho, pedido.visibilidade)
    return saida_do_agente(AgentesDoPedido(sessao, acesso, [linha.id]), linha)


@router.post("/agentes/{agente_id}/edicao", status_code=status.HTTP_201_CREATED)
def abrir_edicao(agente_id: str, acesso: AcessoComFerramentas, sessao: Annotated[Session, Depends(obter_sessao)]) -> dict:
    """Abre a edição de um agente que a pessoa pode EDITAR: um rascunho com a ficha dele. O agente só muda ao salvar."""
    rascunho = criacao.abrir_edicao(sessao, acesso, AgentesDoPedido(sessao, acesso, [agente_id]), agente_id)
    return criacao.rascunho_para_interface(rascunho, acesso, sessao)


@router.post("/rascunhos/{rascunho_id}/salvar", response_model=AgenteSaida)
def salvar_edicao(
    rascunho_id: str, acesso: AcessoComFerramentas, sessao: Annotated[Session, Depends(obter_sessao)]
) -> AgenteSaida:
    """Grava a edição no agente como uma versão nova do histórico. `visibilidade` e dono não mudam."""
    rascunho = criacao.rascunho_da_pessoa(sessao, rascunho_id, acesso)
    ids = [rascunho.agente_origem_id] if rascunho.agente_origem_id else []
    linha = criacao.salvar_edicao(sessao, acesso, rascunho, AgentesDoPedido(sessao, acesso, ids))
    return saida_do_agente(AgentesDoPedido(sessao, acesso, [linha.id]), linha)
