"""Rotas de Conectores (`/conectores`): lista, ligar, voltar do OAuth, desconectar, preferência e perfis.

A API sobe como em produção (banco, chave de cifra gerada na hora, `lifespan`). Os serviços externos são os servidores
de teste locais; o cliente HTTP e os conectores são os de verdade. Nenhum token, senha ou e-mail pode aparecer no
endereço de retorno, na auditoria nem nos logs.
"""

import json
import logging
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from ferramentas.integracoes import credenciais
from ferramentas.integracoes.google_workspace import conector as google
from ferramentas.integracoes.microsoft_365 import conector as microsoft

from app import models
from app.db import SessaoLocal

from .apoio_conectores import (
    ADMIN,
    ANA,
    AUDITOR,
    GESTOR,
    SUPERVISOR,
    cabecalho_de,
    cartoes,
    conectar_pelo_retorno,
    voltar,
)
from .apoio_escritorio import (
    GoogleDeTeste,
    MicrosoftDeTeste,
    ServidorDeEscritorio,
    ambiente_da_microsoft,
    ambiente_do_google,
)
from .apoio_integracoes_externas import (
    ATLASSIAN_CLIENT_SECRET,
    SLACK_CLIENT_SECRET,
    JiraDeTeste,
    ServidorDeApi,
    SlackDeTeste,
    TelegramDeTeste,
    ambiente_do_jira,
    ambiente_do_slack,
    ambiente_do_telegram,
)

CONTAS = (
    "gmail", "google_agenda", "google_drive", "outlook", "microsoft_calendario", "onedrive", "slack", "jira",
    "smtp_proprio", "telegram",
)


@pytest.fixture
def google_no_ar(monkeypatch):
    dados = GoogleDeTeste()
    with ServidorDeEscritorio(dados) as servidor:
        for nome, valor in ambiente_do_google(servidor).items():
            monkeypatch.setenv(nome, valor)
        yield dados


@pytest.fixture
def microsoft_no_ar(monkeypatch):
    dados = MicrosoftDeTeste()
    with ServidorDeEscritorio(dados) as servidor:
        for nome, valor in ambiente_da_microsoft(servidor).items():
            monkeypatch.setenv(nome, valor)
        yield dados


@pytest.fixture
def slack_no_ar(monkeypatch):
    dados = SlackDeTeste()
    dados.tokens.clear()
    with ServidorDeApi(dados) as servidor:
        for nome, valor in ambiente_do_slack(servidor).items():
            monkeypatch.setenv(nome, valor)
        yield dados


@pytest.fixture
def jira_no_ar(monkeypatch):
    dados = JiraDeTeste()
    dados.tokens.clear()
    dados.renovacoes.clear()
    with ServidorDeApi(dados) as servidor:
        for nome, valor in ambiente_do_jira(servidor).items():
            monkeypatch.setenv(nome, valor)
        yield dados


@pytest.fixture
def telegram_no_ar(monkeypatch):
    dados = TelegramDeTeste()
    with ServidorDeApi(dados) as servidor:
        for nome, valor in ambiente_do_telegram(servidor).items():
            monkeypatch.setenv(nome, valor)
        yield dados


def escopos_guardados(id_usuario, provedor):
    credencial = credenciais.provedor().ler(id_usuario, provedor)
    return credencial.escopos if credencial else None


def eventos_de_auditoria():
    with SessaoLocal() as sessao:
        return [(e.id_usuario, e.acao, e.alvo, e.permitido) for e in sessao.query(models.Auditoria).all()]


# --- GET /conectores ------------------------------------------------------------------------------------------


def test_lista_sem_token_e_401_e_gestor_de_acessos_e_403(api):
    assert api.get("/conectores").status_code == 401
    resposta = api.get("/conectores", headers=cabecalho_de(api, GESTOR))
    assert resposta.status_code == 403


def test_lista_traz_as_dez_contas_em_tres_secoes_e_a_forma_de_envio(api, google_no_ar):
    resposta = api.get("/conectores", headers=cabecalho_de(api, ANA))
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["armazenamento_ativo"] is True
    assert [c["nome"] for c in corpo["suas_contas"]] == list(CONTAS)
    for cartao in corpo["suas_contas"]:
        assert {"rotulo", "descricao", "estado", "conta", "desde", "acesso", "saude", "acoes", "ferramentas",
                "ferramentas_liberadas"} <= set(cartao)
    gmail = next(c for c in corpo["suas_contas"] if c["nome"] == "gmail")
    assert gmail["estado"] == "disponivel" and gmail["conta"] is None
    assert gmail["acoes"] == ["conectar", "conectar_com_leitura_de_emails"]
    assert corpo["envio_de_email"]["preferencia"] == "plataforma"
    assert [o["valor"] for o in corpo["envio_de_email"]["opcoes"]] == ["plataforma", "smtp_proprio", "gmail", "outlook"]
    nomes_da_plataforma = {c["nome"] for c in corpo["plataforma"]}
    assert "google_workspace" not in nomes_da_plataforma and "jira" not in nomes_da_plataforma
    assert {c["nome"] for c in corpo["internos"]}
    assert all({"estado", "saude", "ferramentas"} <= set(c) for c in corpo["plataforma"] + corpo["internos"])


def test_admin_e_auditor_veem_so_plataforma_e_internos(api):
    for pessoa in (ADMIN, AUDITOR):
        corpo = api.get("/conectores", headers=cabecalho_de(api, pessoa)).json()
        assert corpo["suas_contas"] == [] and "envio_de_email" not in corpo
        assert corpo["plataforma"] and corpo["internos"]


def test_supervisor_tambem_liga_as_proprias_contas(api):
    assert list(cartoes(api, SUPERVISOR)) == list(CONTAS)


def test_sem_chave_a_lista_avisa_e_nao_oferece_acao(api_sem_chave, google_no_ar):
    corpo = api_sem_chave.get("/conectores", headers=cabecalho_de(api_sem_chave, ANA)).json()
    assert corpo["armazenamento_ativo"] is False
    assert all(cartao["acoes"] == [] for cartao in corpo["suas_contas"])


# --- GET /conectores/{nome}/autorizar ---------------------------------------------------------------------------


def test_autorizar_exige_login_e_perfil(api, google_no_ar):
    assert api.get("/conectores/gmail/autorizar").status_code == 401
    for pessoa in (GESTOR, ADMIN, AUDITOR):
        assert api.get("/conectores/gmail/autorizar", headers=cabecalho_de(api, pessoa)).status_code == 403


@pytest.mark.parametrize("nome", ["nao_existe", "smtp_proprio", "telegram"])
def test_autorizar_conta_que_nao_existe_ou_nao_usa_oauth_e_404(api, nome):
    assert api.get(f"/conectores/{nome}/autorizar", headers=cabecalho_de(api, ANA)).status_code == 404


def test_autorizar_sem_chave_e_503(api_sem_chave, google_no_ar):
    resposta = api_sem_chave.get("/conectores/gmail/autorizar", headers=cabecalho_de(api_sem_chave, ANA))
    assert resposta.status_code == 503 and "CHAVE_CREDENCIAIS" in resposta.json()["detail"]


def test_autorizar_servico_que_a_plataforma_nao_liberou_e_503(api):
    resposta = api.get("/conectores/google_agenda/autorizar", headers=cabecalho_de(api, ANA))
    assert resposta.status_code == 503 and "liberado" in resposta.json()["detail"]


def test_autorizar_em_modo_de_demonstracao_e_409(api, monkeypatch):
    monkeypatch.setenv("GOOGLE_MODO", "simulado")
    resposta = api.get("/conectores/google_agenda/autorizar", headers=cabecalho_de(api, ANA))
    assert resposta.status_code == 409 and "demonstração" in resposta.json()["detail"]


def test_autorizar_devolve_so_o_endereco_do_servico_com_os_escopos_do_cartao(api, google_no_ar):
    resposta = api.get("/conectores/google_agenda/autorizar", headers=cabecalho_de(api, ANA))
    assert resposta.status_code == 200 and set(resposta.json()) == {"url"}
    consulta = parse_qs(urlsplit(resposta.json()["url"]).query)
    assert set(consulta["scope"][0].split()) == {google.CALENDARIO_LEITURA, *google.ESCOPOS_SEMPRE}
    escrita = api.get("/conectores/google_agenda/autorizar", params={"escrita": True}, headers=cabecalho_de(api, ANA))
    escopos = set(parse_qs(urlsplit(escrita.json()["url"]).query)["scope"][0].split())
    assert google.CALENDARIO_ESCRITA in escopos and google.GMAIL_ENVIO not in escopos


def test_cartao_de_envio_pede_so_o_escopo_de_envio(api, google_no_ar, microsoft_no_ar):
    gmail = api.get("/conectores/gmail/autorizar", headers=cabecalho_de(api, ANA)).json()["url"]
    assert set(parse_qs(urlsplit(gmail).query)["scope"][0].split()) == {google.GMAIL_ENVIO, *google.ESCOPOS_SEMPRE}
    outlook = api.get("/conectores/outlook/autorizar", headers=cabecalho_de(api, ANA)).json()["url"]
    assert set(parse_qs(urlsplit(outlook).query)["scope"][0].split()) == {microsoft.EMAIL_ENVIO, *microsoft.ESCOPOS_SEMPRE}


def test_gmail_com_leitura_de_emails_pede_tambem_o_escopo_de_ler_a_caixa(api, google_no_ar):
    cabecalho = cabecalho_de(api, ANA)
    url = api.get("/conectores/gmail/autorizar", params={"leitura_de_emails": True}, headers=cabecalho).json()["url"]
    assert set(parse_qs(urlsplit(url).query)["scope"][0].split()) == {
        google.GMAIL_ENVIO, google.GMAIL_LEITURA, *google.ESCOPOS_SEMPRE,
    }


@pytest.mark.parametrize("nome", ["google_agenda", "google_drive", "outlook", "microsoft_calendario", "onedrive", "slack", "jira"])
def test_so_o_gmail_aceita_leitura_de_emails_e_os_outros_respondem_422(api, google_no_ar, nome):
    resposta = api.get(f"/conectores/{nome}/autorizar", params={"leitura_de_emails": True}, headers=cabecalho_de(api, ANA))
    assert resposta.status_code == 422 and resposta.json()["detail"] == "Esta conta não lê e-mails."


def test_permitir_a_leitura_de_emails_depois_de_conectar_o_envio(api, google_no_ar):
    conectar_pelo_retorno(api, ANA, "gmail", "google_workspace", google_no_ar)
    antes = cartoes(api, ANA)["gmail"]
    assert antes["acesso"] == {"leitura": False, "escrita": True} and antes["acoes"] == ["permitir_leitura_de_emails", "desconectar"]
    assert next(f for f in antes["ferramentas"] if f["nome"] == "buscar_emails_gmail")["liberada"] is False
    assert api.get("/conectores/gmail/autorizar", headers=cabecalho_de(api, ANA)).status_code == 409  # só o envio: nada novo
    assert conectar_pelo_retorno(api, ANA, "gmail", "google_workspace", google_no_ar, leitura_de_emails=True) == {"conectado": "gmail"}
    depois = cartoes(api, ANA)["gmail"]
    assert depois["acesso"] == {"leitura": True, "escrita": True} and depois["acoes"] == ["desconectar"]
    assert next(f for f in depois["ferramentas"] if f["nome"] == "buscar_emails_gmail")["liberada"] is True
    assert api.get("/conectores/gmail/autorizar", params={"leitura_de_emails": True}, headers=cabecalho_de(api, ANA)).status_code == 409


def test_conectar_o_gmail_ja_com_a_leitura_de_emails_oferece_so_desconectar(api, google_no_ar):
    assert cartoes(api, ANA)["gmail"]["acoes"] == ["conectar", "conectar_com_leitura_de_emails"]
    conectar_pelo_retorno(api, ANA, "gmail", "google_workspace", google_no_ar, leitura_de_emails=True)
    assert cartoes(api, ANA)["gmail"]["acoes"] == ["desconectar"]


def test_autorizar_conta_ja_conectada_e_409(api, google_no_ar):
    assert conectar_pelo_retorno(api, ANA, "google_agenda", "google_workspace", google_no_ar) == {"conectado": "google_agenda"}
    cabecalho = cabecalho_de(api, ANA)
    assert api.get("/conectores/google_agenda/autorizar", headers=cabecalho).status_code == 409
    assert api.get("/conectores/google_agenda/autorizar", params={"escrita": True}, headers=cabecalho).status_code == 200


# --- GET /conectores/retorno/{provedor} --------------------------------------------------------------------------


def test_retorno_conecta_guarda_a_conta_cifrada_e_nao_vaza_nada_no_endereco(api, google_no_ar):
    cabecalho = cabecalho_de(api, ANA)
    url = api.get("/conectores/gmail/autorizar", headers=cabecalho).json()["url"]
    codigo, estado = google_no_ar.consentir(ANA, url)
    resposta = api.get("/conectores/retorno/google_workspace", params={"code": codigo, "state": estado})
    assert voltar(resposta) == {"conectado": "gmail"}
    assert "@" not in resposta.headers["location"] and "token" not in resposta.headers["location"]
    gmail = cartoes(api, ANA)["gmail"]
    assert gmail["estado"] == "conectado" and gmail["conta"] == "f0001@conta.example" and gmail["desde"]
    assert gmail["acesso"] == {"leitura": False, "escrita": True}
    assert gmail["acoes"] == ["permitir_leitura_de_emails", "desconectar"]
    assert credenciais.provedor().ler("F0002", "google_workspace") is None  # a conta é só da Ana


def test_retorno_nao_aceita_state_inventado_de_outro_servico_nem_repetido(api, google_no_ar, slack_no_ar):
    assert voltar(api.get("/conectores/retorno/google_workspace", params={"code": "x", "state": "inventado"})) == {
        "erro": "pedido_invalido"
    }
    assert voltar(api.get("/conectores/retorno/google_workspace")) == {"erro": "pedido_invalido"}
    cabecalho = cabecalho_de(api, ANA)
    url = api.get("/conectores/gmail/autorizar", headers=cabecalho).json()["url"]
    codigo, estado = google_no_ar.consentir(ANA, url)
    assert voltar(api.get("/conectores/retorno/slack", params={"code": codigo, "state": estado})) == {
        "erro": "pedido_invalido"
    }
    assert voltar(api.get("/conectores/retorno/google_workspace", params={"code": codigo, "state": estado})) == {
        "conectado": "gmail"
    }
    assert voltar(api.get("/conectores/retorno/google_workspace", params={"code": codigo, "state": estado})) == {
        "erro": "pedido_invalido"
    }


def test_retorno_depois_de_dez_minutos_nao_vale(api, google_no_ar, monkeypatch):
    url = api.get("/conectores/gmail/autorizar", headers=cabecalho_de(api, ANA)).json()["url"]
    codigo, estado = google_no_ar.consentir(ANA, url)
    agora = credenciais.agora()
    monkeypatch.setattr(credenciais, "agora", lambda: agora + timedelta(minutes=11))
    assert voltar(api.get("/conectores/retorno/google_workspace", params={"code": codigo, "state": estado})) == {
        "erro": "pedido_invalido"
    }
    assert credenciais.provedor().ler(ANA, "google_workspace") is None


def test_retorno_com_erro_do_servico_cancela_o_pedido_e_nao_guarda_nada(api, google_no_ar):
    url = api.get("/conectores/gmail/autorizar", headers=cabecalho_de(api, ANA)).json()["url"]
    codigo, estado = google_no_ar.consentir(ANA, url)
    assert voltar(api.get("/conectores/retorno/google_workspace", params={"error": "access_denied", "state": estado})) == {
        "erro": "recusado"
    }
    assert voltar(api.get("/conectores/retorno/google_workspace", params={"error": "server_error"})) == {
        "erro": "erro_do_provedor"
    }
    assert voltar(api.get("/conectores/retorno/google_workspace", params={"code": codigo, "state": estado})) == {
        "erro": "pedido_invalido"
    }
    assert credenciais.provedor().ler(ANA, "google_workspace") is None
    assert ("F0001", "conectores.recusar", "google_workspace", False) in eventos_de_auditoria()


def test_retorno_com_codigo_recusado_pelo_servico_volta_com_erro_e_nao_guarda(api, google_no_ar):
    url = api.get("/conectores/gmail/autorizar", headers=cabecalho_de(api, ANA)).json()["url"]
    _, estado = google_no_ar.consentir(ANA, url)
    resposta = api.get("/conectores/retorno/google_workspace", params={"code": "codigo-que-o-google-nao-emitiu", "state": estado})
    assert voltar(resposta) == {"erro": "autorizacao_recusada"}
    assert credenciais.provedor().ler(ANA, "google_workspace") is None


def test_retorno_de_provedor_que_nao_existe_e_404(api):
    assert api.get("/conectores/retorno/outro").status_code == 404


def test_retorno_sem_chave_volta_indisponivel(api_sem_chave):
    assert voltar(api_sem_chave.get("/conectores/retorno/slack", params={"code": "x", "state": "y"})) == {
        "erro": "indisponivel"
    }


def test_retorno_nao_precisa_de_bearer_mas_a_pessoa_e_a_dona_do_state(api, google_no_ar):
    url = api.get("/conectores/gmail/autorizar", headers=cabecalho_de(api, SUPERVISOR)).json()["url"]
    codigo, estado = google_no_ar.consentir(SUPERVISOR, url)
    api.get("/conectores/retorno/google_workspace", params={"code": codigo, "state": estado})  # sem cabeçalho
    assert credenciais.provedor().ler(SUPERVISOR, "google_workspace") is not None
    assert credenciais.provedor().ler(ANA, "google_workspace") is None


# --- soma de escopos e desconexão parcial -----------------------------------------------------------------------


def test_google_soma_os_escopos_dos_cartoes_e_cada_um_desconecta_so_o_seu(api, google_no_ar):
    for nome in ("gmail", "google_agenda"):
        assert conectar_pelo_retorno(api, ANA, nome, "google_workspace", google_no_ar) == {"conectado": nome}
    assert escopos_guardados(ANA, "google_workspace") == {
        google.GMAIL_ENVIO, google.CALENDARIO_LEITURA, *google.ESCOPOS_SEMPRE
    }
    estados = {nome: c["estado"] for nome, c in cartoes(api, ANA).items()}
    assert (estados["gmail"], estados["google_agenda"], estados["google_drive"]) == ("conectado", "conectado", "disponivel")

    cabecalho = cabecalho_de(api, ANA)
    assert api.delete("/conectores/gmail", headers=cabecalho).json() == {"nome": "gmail", "estado": "disponivel"}
    assert google.GMAIL_ENVIO not in escopos_guardados(ANA, "google_workspace")
    assert cartoes(api, ANA)["google_agenda"]["estado"] == "conectado"
    assert google_no_ar.revogados == []  # ainda há um cartão: nada é revogado

    assert api.delete("/conectores/google_agenda", headers=cabecalho).status_code == 200
    assert credenciais.provedor().ler(ANA, "google_workspace") is None
    assert len(google_no_ar.revogados) == 1  # o último cartão revoga o token no Google


def test_permitir_escrita_soma_ao_que_a_pessoa_ja_tinha(api, google_no_ar):
    conectar_pelo_retorno(api, ANA, "google_agenda", "google_workspace", google_no_ar)
    assert cartoes(api, ANA)["google_agenda"]["acoes"] == ["permitir_escrita", "desconectar"]
    assert conectar_pelo_retorno(api, ANA, "google_agenda", "google_workspace", google_no_ar, escrita=True) == {
        "conectado": "google_agenda"
    }
    assert {google.CALENDARIO_LEITURA, google.CALENDARIO_ESCRITA} <= escopos_guardados(ANA, "google_workspace")
    assert cartoes(api, ANA)["google_agenda"]["acesso"] == {"leitura": True, "escrita": True}


def test_microsoft_soma_e_desconecta_por_cartao(api, microsoft_no_ar):
    for nome in ("outlook", "microsoft_calendario"):
        assert conectar_pelo_retorno(api, ANA, nome, "microsoft_365", microsoft_no_ar) == {"conectado": nome}
    assert {microsoft.EMAIL_ENVIO, microsoft.CALENDARIO_LEITURA} <= escopos_guardados(ANA, "microsoft_365")
    assert api.delete("/conectores/outlook", headers=cabecalho_de(api, ANA)).status_code == 200
    assert microsoft.EMAIL_ENVIO not in escopos_guardados(ANA, "microsoft_365")
    assert cartoes(api, ANA)["microsoft_calendario"]["estado"] == "conectado"
    assert api.delete("/conectores/microsoft_calendario", headers=cabecalho_de(api, ANA)).status_code == 200
    assert credenciais.provedor().ler(ANA, "microsoft_365") is None


def test_consentimento_parcial_do_google_so_liga_o_que_a_pessoa_deixou(api, google_no_ar):
    google_no_ar.escopos_concedidos_a_menos = {google.CALENDARIO_LEITURA, *google.ESCOPOS_SEMPRE}
    conectar_pelo_retorno(api, ANA, "google_drive", "google_workspace", google_no_ar)
    assert cartoes(api, ANA)["google_drive"]["estado"] == "disponivel"  # a pessoa tirou os escopos do Drive na tela


# --- Slack e Jira por pessoa ------------------------------------------------------------------------------------


def test_slack_liga_a_conta_da_pessoa_e_libera_a_ferramenta(api, slack_no_ar):
    assert cartoes(api, ANA)["slack"]["ferramentas_liberadas"] == 0
    assert conectar_pelo_retorno(api, ANA, "slack", "slack", slack_no_ar) == {"conectado": "slack"}
    guardada = credenciais.provedor().ler(ANA, "slack")
    assert guardada.access_token.startswith("xoxp-") and guardada.escopos == {"chat:write"}
    cartao = cartoes(api, ANA)["slack"]
    assert cartao["estado"] == "conectado" and cartao["conta"] == "Stonelab" and cartao["ferramentas_liberadas"] == 1
    assert cartoes(api, SUPERVISOR)["slack"]["estado"] == "disponivel"
    assert api.delete("/conectores/slack", headers=cabecalho_de(api, ANA)).status_code == 200
    assert credenciais.provedor().ler(ANA, "slack") is None and len(slack_no_ar.revogados) == 1


def test_slack_com_codigo_recusado_ou_app_errado_nao_guarda_nada(api, slack_no_ar, monkeypatch):
    url = api.get("/conectores/slack/autorizar", headers=cabecalho_de(api, ANA)).json()["url"]
    _, estado = slack_no_ar.consentir(ANA, url)
    assert voltar(api.get("/conectores/retorno/slack", params={"code": "inventado", "state": estado})) == {
        "erro": "autorizacao_recusada"
    }
    monkeypatch.setenv("SLACK_CLIENT_SECRET", "segredoslackerrado")
    url = api.get("/conectores/slack/autorizar", headers=cabecalho_de(api, ANA)).json()["url"]
    codigo, estado = slack_no_ar.consentir(ANA, url)
    assert voltar(api.get("/conectores/retorno/slack", params={"code": codigo, "state": estado})) == {"erro": "configuracao"}
    assert credenciais.provedor().ler(ANA, "slack") is None


def test_jira_liga_a_conta_da_pessoa_com_o_site_dela(api, jira_no_ar):
    assert conectar_pelo_retorno(api, ANA, "jira", "jira", jira_no_ar) == {"conectado": "jira"}
    guardada = credenciais.provedor().ler(ANA, "jira")
    assert guardada.extras["cloudid"] and guardada.refresh_token and guardada.access_token not in json.dumps(cartoes(api, ANA))
    cartao = cartoes(api, ANA)["jira"]
    assert cartao["estado"] == "conectado" and cartao["acesso"] == {"leitura": True, "escrita": False}
    assert cartao["acoes"] == ["permitir_escrita", "desconectar"]
    assert cartao["ferramentas_liberadas"] == 3  # consultar, listar e buscar: abrir, comentar, atribuir e mudar situação pedem a escrita


def test_jira_com_escrita_libera_todas_as_ferramentas_do_jira(api, jira_no_ar):
    conectar_pelo_retorno(api, ANA, "jira", "jira", jira_no_ar, escrita=True)
    cartao = cartoes(api, ANA)["jira"]
    assert cartao["acesso"] == {"leitura": True, "escrita": True} and cartao["ferramentas_liberadas"] == 7


def test_jira_sem_site_para_a_pessoa_volta_com_erro_e_nao_guarda(api, jira_no_ar):
    jira_no_ar.sites = []
    assert conectar_pelo_retorno(api, ANA, "jira", "jira", jira_no_ar) == {"erro": "site_nao_encontrado"}
    assert credenciais.provedor().ler(ANA, "jira") is None


# --- DELETE /conectores/{nome} ----------------------------------------------------------------------------------


def test_desconectar_exige_login_perfil_e_conta_conectada(api):
    assert api.delete("/conectores/gmail").status_code == 401
    for pessoa in (GESTOR, ADMIN, AUDITOR):
        assert api.delete("/conectores/gmail", headers=cabecalho_de(api, pessoa)).status_code == 403
    assert api.delete("/conectores/nao_existe", headers=cabecalho_de(api, ANA)).status_code == 404
    assert api.delete("/conectores/gmail", headers=cabecalho_de(api, ANA)).status_code == 409


def test_desconectar_sem_chave_e_503(api_sem_chave):
    assert api_sem_chave.delete("/conectores/gmail", headers=cabecalho_de(api_sem_chave, ANA)).status_code == 503


# --- PUT /conectores/preferencias -------------------------------------------------------------------------------


def test_preferencia_de_envio_exige_login_perfil_e_forma_valida(api):
    corpo = {"envio_de_email": "plataforma"}
    assert api.put("/conectores/preferencias", json=corpo).status_code == 401
    for pessoa in (GESTOR, ADMIN, AUDITOR):
        assert api.put("/conectores/preferencias", json=corpo, headers=cabecalho_de(api, pessoa)).status_code == 403
    cabecalho = cabecalho_de(api, ANA)
    assert api.put("/conectores/preferencias", json={"envio_de_email": "pombo"}, headers=cabecalho).status_code == 422
    assert api.put("/conectores/preferencias", json={**corpo, "outro": 1}, headers=cabecalho).status_code == 422


def test_preferencia_so_aceita_forma_pronta_e_vale_so_para_a_pessoa(api, google_no_ar):
    cabecalho = cabecalho_de(api, ANA)
    recusa = api.put("/conectores/preferencias", json={"envio_de_email": "gmail"}, headers=cabecalho)
    assert recusa.status_code == 409 and "Conecte a conta" in recusa.json()["detail"]
    conectar_pelo_retorno(api, ANA, "gmail", "google_workspace", google_no_ar)
    aceita = api.put("/conectores/preferencias", json={"envio_de_email": "gmail"}, headers=cabecalho)
    assert aceita.status_code == 200 and aceita.json()["preferencia"] == "gmail"
    assert api.get("/conectores", headers=cabecalho).json()["envio_de_email"]["preferencia"] == "gmail"
    assert api.get("/conectores", headers=cabecalho_de(api, SUPERVISOR)).json()["envio_de_email"]["preferencia"] == "plataforma"


def test_preferencia_sem_chave_e_503(api_sem_chave):
    resposta = api_sem_chave.put(
        "/conectores/preferencias", json={"envio_de_email": "plataforma"}, headers=cabecalho_de(api_sem_chave, ANA)
    )
    assert resposta.status_code == 503


# --- Telegram ---------------------------------------------------------------------------------------------------


def test_telegram_vincula_pelo_link_e_confere(api, telegram_no_ar):
    cabecalho = cabecalho_de(api, ANA)
    assert cartoes(api, ANA)["telegram"]["acoes"] == ["vincular"]
    vinculo = api.post("/conectores/telegram/vincular", headers=cabecalho)
    assert vinculo.status_code == 200
    link = vinculo.json()["link"]
    assert link.startswith("https://t.me/stonelab_plataforma_bot?start=") and vinculo.json()["expira_em"]
    antes = api.post("/conectores/telegram/conferir", headers=cabecalho).json()
    assert antes["vinculado"] is False and antes["aviso"] and antes["conta"] is None
    telegram_no_ar.pessoa_escreve("/start " + link.rsplit("=", 1)[1])
    depois = api.post("/conectores/telegram/conferir", headers=cabecalho).json()
    assert depois["vinculado"] is True and depois["aviso"] is None
    assert cartoes(api, ANA)["telegram"]["estado"] == "conectado"
    assert cartoes(api, ANA)["telegram"]["ferramentas_liberadas"] == 1
    assert api.post("/conectores/telegram/vincular", headers=cabecalho).status_code == 409
    assert api.delete("/conectores/telegram", headers=cabecalho).status_code == 200
    assert cartoes(api, ANA)["telegram"]["estado"] == "disponivel"


def test_telegram_codigo_de_outra_pessoa_nao_vincula_o_chat(api, telegram_no_ar):
    link = api.post("/conectores/telegram/vincular", headers=cabecalho_de(api, SUPERVISOR)).json()["link"]
    telegram_no_ar.pessoa_escreve("/start " + link.rsplit("=", 1)[1])
    resposta = api.post("/conectores/telegram/conferir", headers=cabecalho_de(api, ANA)).json()
    assert resposta["vinculado"] is False


def test_telegram_exige_login_e_perfil(api, telegram_no_ar):
    for caminho in ("vincular", "conferir"):
        assert api.post(f"/conectores/telegram/{caminho}").status_code == 401
        for pessoa in (GESTOR, ADMIN, AUDITOR):
            assert api.post(f"/conectores/telegram/{caminho}", headers=cabecalho_de(api, pessoa)).status_code == 403


def test_telegram_sem_chave_e_503(api_sem_chave, telegram_no_ar):
    for caminho in ("vincular", "conferir"):
        resposta = api_sem_chave.post(f"/conectores/telegram/{caminho}", headers=cabecalho_de(api_sem_chave, ANA))
        assert resposta.status_code == 503


def test_telegram_nao_liberado_pela_plataforma_e_503(api):
    for caminho in ("vincular", "conferir"):
        assert api.post(f"/conectores/telegram/{caminho}", headers=cabecalho_de(api, ANA)).status_code == 503


def test_telegram_em_demonstracao_nao_vincula(api, monkeypatch):
    monkeypatch.setenv("TELEGRAM_MODO", "simulado")
    assert api.post("/conectores/telegram/vincular", headers=cabecalho_de(api, ANA)).status_code == 409


# --- segredo e auditoria ----------------------------------------------------------------------------------------


def test_nenhum_segredo_aparece_em_resposta_log_nem_auditoria(api, google_no_ar, slack_no_ar, jira_no_ar, caplog):
    caplog.set_level(logging.DEBUG)
    retornos = []
    for nome, provedor, servico in (
        ("gmail", "google_workspace", google_no_ar), ("slack", "slack", slack_no_ar), ("jira", "jira", jira_no_ar)
    ):
        retornos.append(conectar_pelo_retorno(api, ANA, nome, provedor, servico))
    lista = api.get("/conectores", headers=cabecalho_de(api, ANA)).text
    segredos = [ATLASSIAN_CLIENT_SECRET, SLACK_CLIENT_SECRET]
    for provedor in ("google_workspace", "slack", "jira"):
        credencial = credenciais.provedor().ler(ANA, provedor)
        segredos += [credencial.access_token, credencial.refresh_token]
    todos = json.dumps([retornos, eventos_de_auditoria()]) + lista + caplog.text
    assert not [segredo for segredo in segredos if segredo and segredo in todos]
    fora_da_lista = json.dumps([retornos, eventos_de_auditoria()]) + caplog.text
    assert "f0001@conta.example" not in fora_da_lista and "conta.example" in lista


def test_ligar_desconectar_e_preferencia_ficam_na_auditoria_sem_dados_da_conta(api, google_no_ar):
    conectar_pelo_retorno(api, ANA, "gmail", "google_workspace", google_no_ar)
    api.put("/conectores/preferencias", json={"envio_de_email": "gmail"}, headers=cabecalho_de(api, ANA))
    api.delete("/conectores/gmail", headers=cabecalho_de(api, ANA))
    eventos = eventos_de_auditoria()
    for esperado in (
        ("F0001", "conectores.autorizar", "gmail", True), ("F0001", "conectores.conectar", "gmail", True),
        ("F0001", "conectores.preferencia", "gmail", True), ("F0001", "conectores.desconectar", "gmail", True),
    ):
        assert esperado in eventos
    assert "conta.example" not in json.dumps(eventos)


# --- Revisão do PR #36: falha fechada e retorno do OAuth --------------------------------------------------------


def _auditoria_fora_do_ar(monkeypatch):
    from app.rotas import conectores as rotas

    def falhar(_evento):
        raise RuntimeError("auditoria fora do ar")

    monkeypatch.setattr(rotas, "gravar_evento", falhar)


def test_retorno_com_recusa_do_servico_depois_da_troca_volta_com_erro_e_nao_500(api, google_no_ar, monkeypatch):
    from ferramentas.integracoes import contas
    from ferramentas.integracoes.cliente_http import PedidoRecusado

    def recusar(*_argumentos, **_nomeados):  # como o `descobrir_site` do Jira com 400 no accessible-resources
        raise PedidoRecusado(400, {})

    monkeypatch.setattr(contas, "concluir_retorno", recusar)
    resposta = api.get("/conectores/retorno/google_workspace", params={"code": "c", "state": "s"})
    assert voltar(resposta) == {"erro": "erro_do_provedor"}


def test_retorno_de_pedido_de_outro_cartao_nao_guarda_o_token(api, google_no_ar):
    url = api.get("/conectores/gmail/autorizar", headers=cabecalho_de(api, ANA)).json()["url"]
    codigo, estado = google_no_ar.consentir(ANA, url)
    with SessaoLocal() as sessao:  # o cartão do pedido não é deste serviço (renomeado, ou de outro provedor)
        sessao.query(models.PedidoOAuth).update({"conta": "slack"})
        sessao.commit()
    resposta = api.get("/conectores/retorno/google_workspace", params={"code": codigo, "state": estado})
    assert voltar(resposta) == {"erro": "pedido_invalido"}
    assert credenciais.provedor().ler(ANA, "google_workspace") is None


def test_retorno_sem_auditoria_nao_guarda_o_token(api, google_no_ar, monkeypatch):
    url = api.get("/conectores/gmail/autorizar", headers=cabecalho_de(api, ANA)).json()["url"]
    codigo, estado = google_no_ar.consentir(ANA, url)
    _auditoria_fora_do_ar(monkeypatch)
    with pytest.raises(RuntimeError):
        api.get("/conectores/retorno/google_workspace", params={"code": codigo, "state": estado})
    assert credenciais.provedor().ler(ANA, "google_workspace") is None


def test_preferencia_sem_auditoria_nao_muda(api, google_no_ar, monkeypatch):
    conectar_pelo_retorno(api, ANA, "gmail", "google_workspace", google_no_ar)
    cabecalho = cabecalho_de(api, ANA)
    _auditoria_fora_do_ar(monkeypatch)
    with pytest.raises(RuntimeError):
        api.put("/conectores/preferencias", json={"envio_de_email": "gmail"}, headers=cabecalho)
    from ferramentas.integracoes import envio_de_email

    assert envio_de_email.rota_da_pessoa(ANA) == "plataforma"


def test_desconectar_sem_auditoria_mantem_a_conta(api, google_no_ar, monkeypatch):
    conectar_pelo_retorno(api, ANA, "gmail", "google_workspace", google_no_ar)
    cabecalho = cabecalho_de(api, ANA)
    _auditoria_fora_do_ar(monkeypatch)
    with pytest.raises(RuntimeError):
        api.delete("/conectores/gmail", headers=cabecalho)
    assert credenciais.provedor().ler(ANA, "google_workspace") is not None


def test_telegram_conferir_sem_auditoria_nao_vincula(api, telegram_no_ar, monkeypatch):
    cabecalho = cabecalho_de(api, ANA)
    link = api.post("/conectores/telegram/vincular", headers=cabecalho).json()["link"]
    telegram_no_ar.pessoa_escreve("/start " + link.rsplit("=", 1)[1])
    _auditoria_fora_do_ar(monkeypatch)
    with pytest.raises(RuntimeError):
        api.post("/conectores/telegram/conferir", headers=cabecalho)
    assert credenciais.provedor().ler(ANA, "telegram") is None


def test_telegram_conferir_de_uma_pessoa_vincula_e_audita_o_chat_da_outra(api, telegram_no_ar):
    link = api.post("/conectores/telegram/vincular", headers=cabecalho_de(api, SUPERVISOR)).json()["link"]
    telegram_no_ar.pessoa_escreve("/start " + link.rsplit("=", 1)[1], chat_id=555000222)
    assert api.post("/conectores/telegram/conferir", headers=cabecalho_de(api, ANA)).json()["vinculado"] is False
    assert cartoes(api, SUPERVISOR)["telegram"]["estado"] == "conectado"
    assert any(acao == "conectores.conectar" and alvo == "telegram" for _, acao, alvo, _ in eventos_de_auditoria())
