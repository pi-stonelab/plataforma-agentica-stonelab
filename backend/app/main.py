"""Ponto de entrada da API. Rodar de dentro de backend/: uvicorn app.main:app --reload

A interface (frontend/) é servida na mesma origem, em /app (opção A de frontend/CONTRATO_API.md, §3):
abra http://localhost:8000/app/?mock=0 para usar o back-end real.
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from ferramentas import catalogo, governanca
from seguranca.permissoes import AcessoNegado

from app import automacoes as regras_de_automacao
from app import automacoes_do_chat, confirmacoes_banco, credenciais_banco
from app.agendador import Agendador
from app.auth import segredo_do_token
from app.automacoes import AutomacaoInvalida
from app.config import configuracao
from app.criacao_de_agentes import ErroDoRascunho
from app.db import SessaoLocal, criar_tabelas
from app.llm_client import criar_cliente
from app.registro import gravar_execucao
from app.rotas import (
    acessos,
    agentes,
    auditoria,
    auth,
    automacoes,
    conectores,
    conversas,
    ferramentas,
    link_de_acesso,
    monitoramento,
    rascunhos,
    saude,
)

PASTA_DO_FRONT = Path(__file__).resolve().parents[2] / "frontend"
MENSAGEM_ACESSO_NEGADO = "Acesso negado."


class InterfaceSemCache(StaticFiles):
    """Serve o frontend/ mandando o navegador conferir o arquivo a cada abertura.

    Sem o cabeçalho, o navegador reaproveita por conta própria um .js antigo e a tela quebra quando o app.js
    novo chama um módulo velho. `no-cache` não proíbe guardar a cópia: o navegador pergunta antes (ETag) e
    recebe 304 se nada mudou.
    """

    def file_response(self, *args, **kwargs):
        resposta = super().file_response(*args, **kwargs)
        resposta.headers["Cache-Control"] = "no-cache"
        return resposta


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    segredo_do_token()  # sem JWT_SEGREDO a API não sobe (melhor que falhar no primeiro login)
    criar_tabelas()
    credenciais_banco.ligar_ao_processo()  # contas externas no banco, cifradas; sem CHAVE_CREDENCIAIS ficam em memória
    confirmacoes_banco.ligar_ao_processo()  # prévias de automação no banco, cifradas; sem a chave, só em memória
    catalogo.nomes()  # carrega o catálogo na subida (só pelo nome: carregar() é de uso interno)
    if gravar_execucao not in governanca.DESTINOS:
        governanca.adicionar_destino(gravar_execucao)
    automacoes_do_chat.ligar()  # a ferramenta criar_automacao passa a criar pelo back-end
    app.state.llm = criar_cliente()
    agendador = Agendador(
        SessaoLocal,
        lambda automacao_id, execucao_id: regras_de_automacao.executar_automacao(
            automacao_id, execucao_id, app.state.llm
        ),
        intervalo=configuracao.automacoes_intervalo_segundos,
    )
    agendador.encerrar_interrompidas()
    if configuracao.automacoes_ligadas:  # desligado, "rodar agora" ainda funciona; só a agenda para
        agendador.iniciar()
    app.state.agendador = agendador
    yield
    agendador.parar()
    automacoes_do_chat.desligar()


app = FastAPI(title="Plataforma Agêntica Stonelab", version="0.2.0", lifespan=ciclo_de_vida)


@app.exception_handler(AcessoNegado)
def acesso_negado(_pedido: Request, _erro: AcessoNegado) -> JSONResponse:
    """Ponto 11 do CLAUDE.md: 403 com mensagem fixa, sem nome de pessoa nem de agente."""
    return JSONResponse(status_code=403, content={"detail": MENSAGEM_ACESSO_NEGADO})


@app.exception_handler(ErroDoRascunho)
def erro_do_rascunho(_pedido: Request, erro: ErroDoRascunho) -> JSONResponse:
    """Criação de agente: 422 para o que a pessoa corrige, 404, 409, 403 ou 504 conforme o caso, com a mensagem fixa."""
    return JSONResponse(status_code=erro.status_http, content={"detail": str(erro)})


@app.exception_handler(AutomacaoInvalida)
def automacao_invalida(_pedido: Request, erro: AutomacaoInvalida) -> JSONResponse:
    """Dado de automação que a pessoa corrige: 422 com a mensagem fixa que a validação escreveu."""
    return JSONResponse(status_code=422, content={"detail": str(erro)})


app.include_router(saude.router)
app.include_router(auth.router)
app.include_router(link_de_acesso.router)
app.include_router(agentes.router)
app.include_router(conversas.router)
app.include_router(automacoes.router)
app.include_router(rascunhos.router)
app.include_router(conectores.router)
app.include_router(ferramentas.router)
app.include_router(auditoria.router)
app.include_router(monitoramento.router)
app.include_router(acessos.router)


@app.get("/", include_in_schema=False)
def inicio() -> RedirectResponse:
    return RedirectResponse("/app/")


if PASTA_DO_FRONT.is_dir():
    app.mount("/app", InterfaceSemCache(directory=PASTA_DO_FRONT, html=True), name="frontend")
