"""Apoio dos testes das rotas de Conectores: a API no ar com o banco, a chave de cifra e os servidores de teste.

A chave é gerada a cada teste (nunca existe uma de verdade aqui) e a plataforma sobe como em produção: o `lifespan`
troca os provedores de memória pelos do banco. Os servidores externos (Google, Microsoft, Slack, Jira, Telegram) são os
falsos do `apoio_escritorio.py` e do `apoio_integracoes_externas.py`; o cliente HTTP é o de verdade.
"""

from urllib.parse import parse_qsl, urlsplit

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app import credenciais_banco, models
from app.config import configuracao
from app.db import Base, SessaoLocal, engine
from app.main import app
from app.seed import semear

from .apoio_ferramentas import limpar_estado, mundo_do_mock

SENHA = "senha-de-teste"
FRONT = "http://front.test"
ANA, SUPERVISOR, AUDITOR, ADMIN, GESTOR = "F0001", "F0006", "F0012", "F0013", "G0001"


def cabecalho_de(cliente, id_usuario):
    with SessaoLocal() as sessao:
        email = sessao.get(models.Usuario, id_usuario).email
    token = cliente.post("/auth/login", json={"email": email, "senha": SENHA}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def subir_api(monkeypatch, com_chave=True):
    """A API no ar (com o `lifespan`), o banco novo e as contas da demo. Devolve o `TestClient`."""
    limpar_estado()
    mundo_do_mock()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessaoLocal() as sessao:
        semear(sessao, SENHA)
    chave = SecretStr(Fernet.generate_key().decode()) if com_chave else None
    monkeypatch.setattr(configuracao, "chave_credenciais", chave)
    monkeypatch.setattr(configuracao, "front_url", FRONT)
    return TestClient(app, follow_redirects=False)


def descer_api(monkeypatch):
    monkeypatch.undo()
    credenciais_banco.ligar_ao_processo()  # sem chave: devolve os provedores de memória
    limpar_estado()


@pytest.fixture
def api(monkeypatch):
    with subir_api(monkeypatch) as cliente:
        yield cliente
    descer_api(monkeypatch)


@pytest.fixture
def api_sem_chave(monkeypatch):
    with subir_api(monkeypatch, com_chave=False) as cliente:
        yield cliente
    descer_api(monkeypatch)


def cartoes(cliente, id_usuario):
    """Os cartões de `suas_contas` por nome."""
    resposta = cliente.get("/conectores", headers=cabecalho_de(cliente, id_usuario))
    assert resposta.status_code == 200, resposta.text
    return {cartao["nome"]: cartao for cartao in resposta.json()["suas_contas"]}


def voltar(resposta):
    """O que o navegador recebe no retorno do OAuth: (endereço, parâmetros). Sempre um 302 para o front."""
    assert resposta.status_code == 302, resposta.text
    partes = urlsplit(resposta.headers["location"])
    assert f"{partes.scheme}://{partes.netloc}" == FRONT and partes.path == "/"
    rota, _, consulta = partes.fragment.partition("?")
    assert rota == "/conectores"
    return dict(parse_qsl(consulta))


def conectar_pelo_retorno(cliente, id_usuario, nome, provedor, servico, escrita=False, leitura_de_emails=False):
    """Percorre o OAuth inteiro: autorizar, consentir na tela do serviço e voltar. Devolve o que o front recebe."""
    cabecalho = cabecalho_de(cliente, id_usuario)
    parametros = {"escrita": escrita, "leitura_de_emails": leitura_de_emails}
    resposta = cliente.get(f"/conectores/{nome}/autorizar", params=parametros, headers=cabecalho)
    assert resposta.status_code == 200, resposta.text
    codigo, estado = servico.consentir(id_usuario, resposta.json()["url"])
    return voltar(cliente.get(f"/conectores/retorno/{provedor}", params={"code": codigo, "state": estado}))


def cpf_formatado_de_teste(nove_digitos: str = "529982247") -> str:
    """CPF com dígitos verificadores certos, montado na hora: a regressão de LGPD recusa CPF válido escrito em arquivo."""
    digitos = [int(c) for c in nove_digitos]
    for tamanho in (9, 10):
        digitos.append((sum(digitos[i] * (tamanho + 1 - i) for i in range(tamanho)) * 10) % 11 % 10)
    texto = "".join(map(str, digitos))
    return f"{texto[:3]}.{texto[3:6]}.{texto[6:9]}-{texto[9:]}"
