"""Gestão de acessos: GET e POST /acessos, PUT e DELETE /acessos/{id} (frontend/CONTRATO_API.md, 6.8).

Só o GestorDeAcessos (os outros perfis recebem 403 com a mensagem fixa). As regras estão em `app/gestao_de_acessos.py`.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import gestao_de_acessos as gestao
from app.auth import AcessoAtual, diretorio_fora
from app.db import obter_sessao
from app.permissoes import DiretorioIndisponivel

router = APIRouter(tags=["acessos"])

MENSAGEM_NAO_ENCONTRADA = "Pessoa não encontrada."

Perfil = Literal["Colaborador", "Supervisor", "Auditor", "AdminGlobal", "GestorDeAcessos"]


class PessoaComAcesso(BaseModel):
    id: str
    nome: str
    email: str
    perfil: Perfil | None
    area: str | None
    situacao: Literal["ativo", "inativo"]
    perfis_possiveis: list[Perfil]
    voce: bool


class ListaDeAcessos(BaseModel):
    pessoas: list[PessoaComAcesso]
    perfis_para_conta_nova: list[Perfil]


class ContaNova(BaseModel):
    nome: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=1, max_length=320)
    perfil: Perfil


class NovoPerfil(BaseModel):
    perfil: Perfil


SessaoDoPedido = Annotated[Session, Depends(obter_sessao)]


def _traduzir(funcao, *argumentos):
    """Erros da gestão viram as respostas do contrato."""
    try:
        return funcao(*argumentos)
    except gestao.PessoaNaoEncontrada:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=MENSAGEM_NAO_ENCONTRADA) from None
    except gestao.ProprioPerfil as erro:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(erro)) from None
    except gestao.PerfilInvalido as erro:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(erro)) from None
    except (gestao.JaSemAcesso, gestao.EmailRepetido) as erro:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(erro)) from None
    except DiretorioIndisponivel:
        raise diretorio_fora() from None


@router.get("/acessos", response_model=ListaDeAcessos)
def listar(acesso: AcessoAtual, sessao: SessaoDoPedido) -> ListaDeAcessos:
    return ListaDeAcessos(
        pessoas=_traduzir(gestao.listar, sessao, acesso), perfis_para_conta_nova=gestao.perfis_de_conta_nova()
    )


@router.post("/acessos", response_model=PessoaComAcesso, status_code=status.HTTP_201_CREATED)
def criar_conta(corpo: ContaNova, acesso: AcessoAtual, sessao: SessaoDoPedido) -> dict:
    return _traduzir(gestao.criar_conta, sessao, acesso, corpo.nome, corpo.email, corpo.perfil)


@router.put("/acessos/{id_pessoa}", response_model=PessoaComAcesso)
def atribuir(id_pessoa: str, corpo: NovoPerfil, acesso: AcessoAtual, sessao: SessaoDoPedido) -> dict:
    return _traduzir(gestao.atribuir, sessao, acesso, id_pessoa, corpo.perfil)


@router.delete("/acessos/{id_pessoa}", response_model=PessoaComAcesso)
def remover(id_pessoa: str, acesso: AcessoAtual, sessao: SessaoDoPedido) -> dict:
    return _traduzir(gestao.remover, sessao, acesso, id_pessoa)
