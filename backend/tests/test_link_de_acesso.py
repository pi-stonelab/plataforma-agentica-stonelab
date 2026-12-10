"""Login por link (magic link): POST /auth/link e POST /auth/link/entrar.

O e-mail vai para o servidor SMTP de teste da suíte (apoio_smtp); o banco é SQLite em memória (conftest).
"""

import re
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from ferramentas import dados_sinteticos
from sqlalchemy import select

from app import link_de_acesso, models
from app.config import configuracao
from app.db import Base, SessaoLocal, engine
from app.main import app
from app.rotas.link_de_acesso import MENSAGEM_LINK, MENSAGEM_PEDIDO
from app.seed import semear

from . import apoio_agente as apoio
from . import apoio_smtp

LINK_RE = re.compile(r"(\S+)#/login\?token=([A-Za-z0-9_-]+)")


@pytest.fixture
def cliente():
    apoio.mundo()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessaoLocal() as sessao:
        semear(sessao, "senha-de-teste")
    apoio_smtp.limpar_enviadas()
    with TestClient(app) as cliente:
        yield cliente
    apoio_smtp.limpar_enviadas()


@pytest.fixture
def relogio(monkeypatch):
    """Relógio parado do módulo, que o teste avança com `relogio.passar(minutos)`."""

    class Relogio:
        momento = datetime(2026, 12, 9, 15, 0, tzinfo=UTC)

        def passar(self, minutos):
            self.momento += timedelta(minutes=minutos)

    parado = Relogio()
    monkeypatch.setattr(link_de_acesso, "agora", lambda: parado.momento)
    return parado


def email_de(id_usuario):
    with SessaoLocal() as sessao:
        return sessao.get(models.Usuario, id_usuario).email


def pedir(cliente, email, **kwargs):
    return cliente.post("/auth/link", json={"email": email}, **kwargs)


def tokens_enviados(para=None):
    return [
        LINK_RE.search(m["corpo"]).group(2)
        for m in apoio_smtp.enviadas()
        if para is None or m["para"] == para
    ]


def token_de(cliente, id_usuario):
    email = email_de(id_usuario)
    assert pedir(cliente, email).status_code == 202
    return tokens_enviados(email)[-1]


def entrar(cliente, token):
    return cliente.post("/auth/link/entrar", json={"token": token})


# ---------------------------------------------------------------- pedir o link
def test_pedido_envia_um_link_para_o_email_da_conta(cliente):
    email = email_de("F0001")
    resposta = pedir(cliente, email)
    assert resposta.status_code == 202
    assert resposta.json() == {"mensagem": MENSAGEM_PEDIDO, "validade_minutos": 15}
    [mensagem] = apoio_smtp.enviadas()
    assert mensagem["para"] == email
    assert mensagem["assunto"] == link_de_acesso.ASSUNTO
    assert "Olá, Ana." in mensagem["corpo"]
    assert "15 minutos" in mensagem["corpo"]
    base, _token = LINK_RE.search(mensagem["corpo"]).groups()
    assert base == configuracao.link_de_acesso_url


def test_email_ignora_maiusculas_e_espacos(cliente):
    pedir(cliente, "  " + email_de("F0001").upper() + " ")
    assert len(tokens_enviados(email_de("F0001"))) == 1


def test_email_cadastrado_e_inexistente_tem_a_mesma_resposta(cliente):
    cadastrado = pedir(cliente, email_de("F0001"))
    inexistente = pedir(cliente, "ninguem@stonesim.example")
    assert cadastrado.status_code == inexistente.status_code == 202
    assert cadastrado.json() == inexistente.json()
    assert [m["para"] for m in apoio_smtp.enviadas()] == [email_de("F0001")]


@pytest.mark.parametrize("id_usuario", ["F0014", "F0015"])  # desligado e afastada
def test_funcionario_inativo_nao_recebe_link_e_a_resposta_e_a_mesma(cliente, id_usuario):
    resposta = pedir(cliente, email_de(id_usuario))
    assert resposta.status_code == 202
    assert resposta.json()["mensagem"] == MENSAGEM_PEDIDO
    assert apoio_smtp.enviadas() == []


def test_o_banco_guarda_so_o_resumo_do_token(cliente):
    token = token_de(cliente, "F0001")
    with SessaoLocal() as sessao:
        [linha] = sessao.scalars(select(models.LinkDeAcesso)).all()
    assert linha.resumo == link_de_acesso.resumo(token)
    assert token not in (linha.resumo, linha.id_usuario)


def test_link_usa_o_endereco_configurado_e_nao_o_host_do_pedido(cliente):
    pedir(cliente, email_de("F0001"), headers={"Host": "atacante.example"})
    [mensagem] = apoio_smtp.enviadas()
    assert "atacante" not in mensagem["corpo"]
    assert LINK_RE.search(mensagem["corpo"]).group(1) == configuracao.link_de_acesso_url


def test_limite_de_links_por_pessoa_ignora_o_pedido_em_silencio(cliente):
    email = email_de("F0001")
    respostas = [pedir(cliente, email) for _ in range(link_de_acesso.LIMITE_POR_PESSOA + 2)]
    assert {r.status_code for r in respostas} == {202}
    assert len({r.text for r in respostas}) == 1
    assert len(tokens_enviados(email)) == link_de_acesso.LIMITE_POR_PESSOA


def test_limite_volta_quando_os_links_vencem(cliente, relogio):
    email = email_de("F0001")
    for _ in range(link_de_acesso.LIMITE_POR_PESSOA):
        pedir(cliente, email)
    relogio.passar(16)
    pedir(cliente, email)
    assert len(tokens_enviados(email)) == link_de_acesso.LIMITE_POR_PESSOA + 1


def test_pedido_fica_na_auditoria_sem_email(cliente):
    pedir(cliente, email_de("F0001"))
    with SessaoLocal() as sessao:
        [evento] = sessao.scalars(select(models.Auditoria)).all()
    assert (evento.id_usuario, evento.acao, evento.permitido) == ("F0001", link_de_acesso.ACAO_PEDIDO, True)
    assert "@" not in evento.alvo


def test_envio_desligado_nao_quebra_o_pedido(cliente, monkeypatch):
    monkeypatch.setenv("EMAIL_SMTP_HOST", "")
    resposta = pedir(cliente, email_de("F0001"))
    assert resposta.status_code == 202
    assert apoio_smtp.enviadas() == []


def test_modo_terminal_mostra_o_link_e_nao_envia(cliente, monkeypatch, capsys):
    monkeypatch.setattr(configuracao, "link_de_acesso_no_terminal", True)
    pedir(cliente, email_de("F0001"))
    assert apoio_smtp.enviadas() == []
    assert LINK_RE.search(capsys.readouterr().out)


def test_modo_terminal_manda_por_email_o_link_de_endereco_real(cliente, monkeypatch, capsys):
    # Conta com e-mail de domínio real (montado em partes: o repositório não guarda e-mail real em texto).
    real = "pessoa.nova@" + "empresa-real" + ".com.br"
    with SessaoLocal() as sessao:
        sessao.add(models.Usuario(id="C0000000001", nome="Pessoa Nova", email=real, senha_hash="x", perfil="Auditor"))
        sessao.commit()
    monkeypatch.setattr(configuracao, "link_de_acesso_no_terminal", True)
    pedir(cliente, real)
    pedir(cliente, email_de("F0001"))
    assert [m["para"] for m in apoio_smtp.enviadas()] == [real]
    saida = capsys.readouterr().out
    assert real not in saida
    assert email_de("F0001") in saida


def test_endereco_invalido_na_configuracao_nao_envia(cliente, monkeypatch):
    monkeypatch.setattr(configuracao, "link_de_acesso_url", "javascript:alert(1)")
    assert pedir(cliente, email_de("F0001")).status_code == 202
    assert apoio_smtp.enviadas() == []


# ---------------------------------------------------------------- entrar com o link
def test_link_entra_e_o_token_abre_o_me(cliente):
    resposta = entrar(cliente, token_de(cliente, "F0001"))
    assert resposta.status_code == 200
    assert resposta.json()["tipo"] == "bearer"
    me = cliente.get("/me", headers={"Authorization": f"Bearer {resposta.json()['token']}"})
    assert me.status_code == 200
    assert me.json()["id"] == "F0001"


def test_link_vale_uma_vez_so(cliente):
    token = token_de(cliente, "F0001")
    assert entrar(cliente, token).status_code == 200
    segunda = entrar(cliente, token)
    assert segunda.status_code == 401
    assert segunda.json() == {"detail": MENSAGEM_LINK}


def test_link_vencido_nao_entra(cliente, relogio):
    token = token_de(cliente, "F0001")
    relogio.passar(15)
    resposta = entrar(cliente, token)
    assert resposta.status_code == 401
    assert resposta.json() == {"detail": MENSAGEM_LINK}


def test_link_ainda_valendo_entra(cliente, relogio):
    token = token_de(cliente, "F0001")
    relogio.passar(14)
    assert entrar(cliente, token).status_code == 200


@pytest.mark.parametrize("token", ["", "curto", "x" * 43 + "!", "a" * 43, "../../etc/passwd" + "a" * 30])
def test_token_inventado_tem_a_mesma_resposta(cliente, token):
    resposta = entrar(cliente, token)
    assert resposta.status_code in (401, 422)
    if resposta.status_code == 401:
        assert resposta.json() == {"detail": MENSAGEM_LINK}


def test_entrar_apaga_os_outros_links_da_pessoa(cliente):
    primeiro = token_de(cliente, "F0001")
    segundo = token_de(cliente, "F0001")
    assert entrar(cliente, segundo).status_code == 200
    assert entrar(cliente, primeiro).status_code == 401


def test_link_de_uma_pessoa_nao_mexe_no_de_outra(cliente):
    da_ana = token_de(cliente, "F0001")
    do_supervisor = token_de(cliente, "F0006")
    assert entrar(cliente, da_ana).status_code == 200
    assert entrar(cliente, do_supervisor).status_code == 200


def test_desligado_depois_de_pedir_nao_entra(cliente, monkeypatch):
    token = token_de(cliente, "F0001")
    original = dados_sinteticos.buscar_funcionario

    def desligado(id_funcionario):
        return {**original(id_funcionario), "situacao": "desligado"}

    monkeypatch.setattr(dados_sinteticos, "buscar_funcionario", desligado)
    assert entrar(cliente, token).status_code == 401
    monkeypatch.setattr(dados_sinteticos, "buscar_funcionario", original)
    assert entrar(cliente, token).status_code == 401  # o link foi gasto


def test_diretorio_fora_do_ar_responde_503_e_o_link_continua_valendo(cliente, monkeypatch):
    token = token_de(cliente, "F0001")
    original = dados_sinteticos.buscar_funcionario

    def fora_do_ar(_id):
        raise ConnectionError("integração indisponível")

    monkeypatch.setattr(dados_sinteticos, "buscar_funcionario", fora_do_ar)
    assert entrar(cliente, token).status_code == 503
    monkeypatch.setattr(dados_sinteticos, "buscar_funcionario", original)
    assert entrar(cliente, token).status_code == 200


def test_gestor_de_acessos_entra_por_link(cliente):
    assert entrar(cliente, token_de(cliente, "G0001")).status_code == 200


def test_entrada_fica_na_auditoria(cliente):
    entrar(cliente, token_de(cliente, "F0001"))
    with SessaoLocal() as sessao:
        acoes = [(e.acao, e.permitido) for e in sessao.scalars(select(models.Auditoria))]
    assert acoes == [(link_de_acesso.ACAO_PEDIDO, True), (link_de_acesso.ACAO_ENTRADA, True)]


# ---------------------------------------------------------------- e-mail do .env com o uvicorn direto
def test_email_do_env_vale_sem_estar_no_ambiente(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(
        "EMAIL_SMTP_HOST=smtp.exemplo.test\nEMAIL_REMETENTE=plataforma@stonelab.test\nOUTRA=1\n", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    for chave in link_de_acesso.CHAVES_DE_EMAIL:
        monkeypatch.delenv(chave, raising=False)
    ambiente = link_de_acesso.ambiente_de_email()
    assert ambiente == {"EMAIL_SMTP_HOST": "smtp.exemplo.test", "EMAIL_REMETENTE": "plataforma@stonelab.test"}


def test_ambiente_vence_o_env_mesmo_vazio(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("EMAIL_SMTP_HOST=smtp.exemplo.test\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("EMAIL_SMTP_HOST", "")
    assert link_de_acesso.ambiente_de_email()["EMAIL_SMTP_HOST"] == ""
