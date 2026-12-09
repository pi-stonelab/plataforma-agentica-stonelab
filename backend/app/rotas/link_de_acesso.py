"""Login por link: POST /auth/link e POST /auth/link/entrar (frontend/CONTRATO_API.md, §5.2a e §5.2b).

As regras de segurança estão em `app/link_de_acesso.py`.
"""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import link_de_acesso
from app.auth import criar_token, diretorio_fora, nao_autorizado
from app.config import configuracao
from app.db import obter_sessao
from app.permissoes import AcessoRecusado, DiretorioIndisponivel
from app.rotas.auth import RespostaLogin

router = APIRouter(tags=["login"])

MENSAGEM_PEDIDO = "Se o e-mail estiver cadastrado, você vai receber um link de acesso."
MENSAGEM_LINK = "Este link venceu ou já foi usado. Peça um novo."


class PedidoDeLink(BaseModel):
    email: str = Field(min_length=1, max_length=254)


class RespostaDoPedido(BaseModel):
    mensagem: str
    validade_minutos: int


class TrocaDoLink(BaseModel):
    token: str = Field(min_length=1, max_length=200)


@router.post("/auth/link", response_model=RespostaDoPedido, status_code=status.HTTP_202_ACCEPTED)
def pedir_link(pedido: PedidoDeLink, tarefas: BackgroundTasks) -> RespostaDoPedido:
    """Pede o link de acesso. A resposta é sempre a mesma: o trabalho roda depois dela, em segundo plano."""
    tarefas.add_task(link_de_acesso.pedir, pedido.email)
    return RespostaDoPedido(mensagem=MENSAGEM_PEDIDO, validade_minutos=configuracao.link_de_acesso_minutos)


@router.post("/auth/link/entrar", response_model=RespostaLogin)
def entrar_com_link(troca: TrocaDoLink, sessao: Annotated[Session, Depends(obter_sessao)]) -> RespostaLogin:
    """Troca o token do link pelo token de sessão (o mesmo do POST /auth/login)."""
    try:
        acesso = link_de_acesso.entrar(sessao, troca.token)
    except AcessoRecusado:
        raise nao_autorizado(MENSAGEM_LINK) from None
    except DiretorioIndisponivel:
        raise diretorio_fora() from None
    return RespostaLogin(token=criar_token(acesso.conta.id))
