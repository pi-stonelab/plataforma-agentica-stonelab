"""Contas externas no banco: a cifra, os três provedores e a troca dos de memória ao subir a API.

Tudo com SQLite em memória e chaves geradas na hora. O que importa: o segredo nunca fica em texto claro no banco, no
`repr` nem no log; o `state` serve uma vez; e sem chave nada liga.
"""

import logging
from datetime import timedelta

import pytest
from cryptography.fernet import Fernet, InvalidToken
from ferramentas.integracoes import credenciais, envio_de_email, oauth
from pydantic import SecretStr
from sqlalchemy import select, text

from app import credenciais_banco, models
from app.config import configuracao
from app.db import Base, SessaoLocal, engine

from .apoio_ferramentas import limpar_estado

ANA, BIA = "F0001", "F0002"
ACESSO = "ya29.token-de-acesso-de-teste-0123456789"
RENOVACAO = "1//renovacao-de-teste-0123456789"
SENHA_DO_SMTP = "senha-do-smtp-de-teste"


@pytest.fixture(autouse=True)
def banco():
    limpar_estado()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    credenciais_banco._ESTADO["ativo"] = False
    limpar_estado()


@pytest.fixture
def cifra():
    return credenciais_banco.Cifra(Fernet.generate_key())


@pytest.fixture
def provedor(cifra):
    return credenciais_banco.ProvedorNoBanco(cifra)


@pytest.fixture
def pedidos(cifra):
    return credenciais_banco.PedidosNoBanco(cifra)


def uma_credencial(**mudancas):
    base = {
        "access_token": ACESSO,
        "expira_em": credenciais.agora() + timedelta(hours=1),
        "escopos": frozenset({"a", "b"}),
        "refresh_token": RENOVACAO,
        "conta": "ana@conta.example",
        "extras": {"cloudid": "1a2b3c4d-5e6f-4a1b-8c2d-3e4f5a6b7c8d"},
    }
    return credenciais.Credencial(**{**base, **mudancas})


def um_pedido(pessoa=ANA, nome="google_workspace", verificador="verificador-0123456789", **mudancas):
    base = {
        "id_usuario": pessoa,
        "nome": nome,
        "escopos": frozenset({"x"}),
        "code_verifier": verificador,
        "expira_em": credenciais.agora() + oauth.VALIDADE_DO_ESTADO,
        "conta": "gmail",
    }
    return oauth.PedidoPendente(**{**base, **mudancas})


# --- a cifra ----------------------------------------------------------------------------------------------------


def test_cifra_vai_e_volta_e_o_texto_cifrado_nao_mostra_o_original(cifra):
    cifrado = cifra.cifrar(ACESSO)
    assert ACESSO not in cifrado and cifra.decifrar(cifrado) == ACESSO


def test_cifra_de_outra_chave_nao_abre_o_bloco(cifra):
    outra = credenciais_banco.Cifra(Fernet.generate_key())
    with pytest.raises(InvalidToken):
        outra.decifrar(cifra.cifrar(ACESSO))


@pytest.mark.parametrize("chave", [b"curta", b"", b"x" * 44])
def test_chave_que_nao_e_fernet_derruba_a_subida_sem_mostrar_o_valor(chave):
    with pytest.raises(RuntimeError) as erro:
        credenciais_banco.Cifra(chave)
    assert str(erro.value) == credenciais_banco.MENSAGEM_CHAVE_INVALIDA


# --- credenciais ------------------------------------------------------------------------------------------------


def test_credencial_guardada_volta_igual_e_o_segredo_nao_esta_em_texto_claro_no_banco(provedor):
    credencial = uma_credencial()
    provedor.guardar(ANA, "jira", credencial)
    assert provedor.ler(ANA, "jira") == credencial
    with SessaoLocal() as sessao:
        bruto = sessao.execute(text("select * from credenciais_externas")).all()
        texto = repr([tuple(map(str, linha)) for linha in bruto])
    assert len(bruto) == 1
    for segredo in (ACESSO, RENOVACAO, "ana@conta.example", "1a2b3c4d-5e6f"):
        assert segredo not in texto


def test_segredo_nunca_aparece_no_repr_da_credencial_nem_do_provedor(provedor, caplog):
    caplog.set_level(logging.DEBUG)
    provedor.guardar(ANA, "jira", uma_credencial())
    lida = provedor.ler(ANA, "jira")
    assert ACESSO not in repr(lida) and RENOVACAO not in repr(lida) and "cloudid" not in repr(lida)
    assert ACESSO not in repr(provedor) and ACESSO not in caplog.text and RENOVACAO not in caplog.text


def test_guardar_de_novo_atualiza_a_mesma_linha_e_cada_pessoa_tem_a_sua(provedor):
    provedor.guardar(ANA, "jira", uma_credencial())
    provedor.guardar(ANA, "jira", uma_credencial(escopos=frozenset({"a"})))
    provedor.guardar(BIA, "jira", uma_credencial(conta="bia@conta.example"))
    assert provedor.ler(ANA, "jira").escopos == {"a"} and provedor.ler(BIA, "jira").conta == "bia@conta.example"
    with SessaoLocal() as sessao:
        assert len(sessao.scalars(select(models.CredencialExterna)).all()) == 2


def test_credencial_sem_validade_e_sem_token_voltam_como_foram(provedor):
    provedor.guardar(ANA, "slack", uma_credencial(expira_em=credenciais.SEM_VALIDADE, refresh_token=None))
    provedor.guardar(ANA, "smtp_proprio", credenciais.Credencial.sem_token(conta="remetente@x.example", extras={"senha": SENHA_DO_SMTP}))
    assert provedor.ler(ANA, "slack").expira_em == credenciais.SEM_VALIDADE and provedor.ler(ANA, "slack").refresh_token is None
    sem_token = provedor.ler(ANA, "smtp_proprio")
    assert not sem_token.tem_token and sem_token.extras == {"senha": SENHA_DO_SMTP}


def test_data_de_ligacao_vem_do_banco(provedor):
    provedor.guardar(ANA, "jira", uma_credencial())
    assert provedor.ler(ANA, "jira").desde is not None


def test_apagar_so_tira_a_conta_pedida(provedor):
    provedor.guardar(ANA, "jira", uma_credencial())
    provedor.guardar(ANA, "slack", uma_credencial())
    provedor.apagar(ANA, "jira")
    provedor.apagar(ANA, "jira")  # apagar o que não existe não é erro
    assert provedor.ler(ANA, "jira") is None and provedor.ler(ANA, "slack") is not None


def test_bloco_que_a_chave_nao_abre_vira_conta_nao_ligada_sem_derrubar(provedor, caplog):
    provedor.guardar(ANA, "jira", uma_credencial())
    outro = credenciais_banco.ProvedorNoBanco(credenciais_banco.Cifra(Fernet.generate_key()))
    assert outro.ler(ANA, "jira") is None
    assert not outro.ligada(ANA, "jira") and ACESSO not in caplog.text


# --- pedidos de autorização ------------------------------------------------------------------------------------


def test_pedido_guarda_so_o_resumo_do_state_e_cifra_o_verificador(pedidos):
    estado = pedidos.guardar(um_pedido())
    with SessaoLocal() as sessao:
        linha = sessao.scalars(select(models.PedidoOAuth)).one()
    assert estado not in (linha.estado_resumo, linha.verificador) and "verificador-0123456789" not in linha.verificador
    assert len(estado) >= 40 and len(linha.estado_resumo) == 64


def test_state_serve_uma_vez_e_devolve_o_pedido_inteiro(pedidos):
    estado = pedidos.guardar(um_pedido())
    pedido = pedidos.retirar(estado, "google_workspace", ANA)
    assert (pedido.id_usuario, pedido.nome, pedido.code_verifier, pedido.conta) == (ANA, "google_workspace", "verificador-0123456789", "gmail")
    assert pedido.escopos == {"x"}
    assert pedidos.retirar(estado, "google_workspace", ANA) is None


def test_state_de_outro_servico_ou_de_outra_pessoa_nao_vale_e_nao_queima_o_pedido(pedidos):
    estado = pedidos.guardar(um_pedido())
    assert pedidos.retirar(estado, "slack") is None
    assert pedidos.retirar(estado, "google_workspace", BIA) is None
    assert pedidos.retirar(estado, "google_workspace", ANA) is not None


@pytest.mark.parametrize("estado", [None, "", 1, "inventado", "x" * 5000])
def test_state_invalido_e_recusado(pedidos, estado):
    pedidos.guardar(um_pedido())
    assert pedidos.retirar(estado, "google_workspace") is None


def test_state_vencido_nao_vale_e_sai_do_banco(pedidos, monkeypatch):
    estado = pedidos.guardar(um_pedido())
    agora = credenciais.agora()
    monkeypatch.setattr(credenciais, "agora", lambda: agora + oauth.VALIDADE_DO_ESTADO + timedelta(seconds=1))
    assert pedidos.retirar(estado, "google_workspace", ANA) is None
    with SessaoLocal() as sessao:
        assert sessao.scalars(select(models.PedidoOAuth)).all() == []


def test_pedido_sem_pkce_volta_sem_verificador(pedidos):
    estado = pedidos.guardar(um_pedido(verificador=""))
    assert pedidos.retirar(estado, "google_workspace", ANA).code_verifier == ""


def test_cada_pessoa_tem_no_maximo_tres_pedidos_e_o_mais_antigo_cai(pedidos):
    estados = [pedidos.guardar(um_pedido()) for _ in range(oauth.LIMITE_POR_PESSOA + 1)]
    outro = pedidos.guardar(um_pedido(BIA))
    assert pedidos.retirar(estados[0], "google_workspace") is None
    assert all(pedidos.retirar(e, "google_workspace") for e in estados[1:])
    assert pedidos.retirar(outro, "google_workspace", BIA) is not None


def test_limite_geral_derruba_o_mais_antigo_da_plataforma(pedidos, monkeypatch):
    monkeypatch.setattr(oauth, "LIMITE_GERAL", 3)
    estados = [pedidos.guardar(um_pedido(f"F{numero:04d}")) for numero in range(1, 5)]
    assert pedidos.retirar(estados[0], "google_workspace") is None
    assert all(pedidos.retirar(e, "google_workspace") for e in estados[1:])


def test_limpar_esquece_todos(pedidos):
    estado = pedidos.guardar(um_pedido())
    pedidos.limpar()
    assert pedidos.retirar(estado, "google_workspace") is None


def test_dois_retornos_com_o_mesmo_state_so_um_vence(pedidos):
    estado = pedidos.guardar(um_pedido())
    resultados = [pedidos.retirar(estado, "google_workspace", ANA) for _ in range(2)]
    assert sum(r is not None for r in resultados) == 1


# --- preferência de envio ---------------------------------------------------------------------------------------


def test_preferencia_de_envio_vai_e_volta_por_pessoa():
    preferencias = credenciais_banco.PreferenciasNoBanco()
    assert preferencias.ler(ANA) is None
    preferencias.guardar(ANA, "gmail")
    preferencias.guardar(ANA, "outlook")
    preferencias.guardar(BIA, "smtp_proprio")
    assert (preferencias.ler(ANA), preferencias.ler(BIA)) == ("outlook", "smtp_proprio")
    preferencias.apagar(ANA)
    assert preferencias.ler(ANA) is None and preferencias.ler(BIA) == "smtp_proprio"


# --- ligar ao processo -----------------------------------------------------------------------------------------


def test_com_chave_os_provedores_do_banco_entram_no_lugar_dos_de_memoria(monkeypatch):
    monkeypatch.setattr(configuracao, "chave_credenciais", SecretStr(Fernet.generate_key().decode()))
    credenciais_banco.ligar_ao_processo()
    assert credenciais_banco.ativo()
    assert isinstance(credenciais.provedor(), credenciais_banco.ProvedorNoBanco)
    assert isinstance(oauth.pedidos(), credenciais_banco.PedidosNoBanco)
    assert isinstance(envio_de_email.provedor(), credenciais_banco.PreferenciasNoBanco)


@pytest.mark.parametrize("chave", [None, SecretStr(""), SecretStr("   ")])
def test_sem_chave_fica_em_memoria_e_avisa(monkeypatch, caplog, chave):
    monkeypatch.setattr(configuracao, "chave_credenciais", chave)
    credenciais_banco.ligar_ao_processo()
    assert not credenciais_banco.ativo()
    assert isinstance(credenciais.provedor(), credenciais.ProvedorEmMemoria)
    assert "CHAVE_CREDENCIAIS" in caplog.text


def test_tirar_a_chave_devolve_os_provedores_de_memoria(monkeypatch):
    monkeypatch.setattr(configuracao, "chave_credenciais", SecretStr(Fernet.generate_key().decode()))
    credenciais_banco.ligar_ao_processo()
    monkeypatch.setattr(configuracao, "chave_credenciais", None)
    credenciais_banco.ligar_ao_processo()
    assert not credenciais_banco.ativo()
    assert isinstance(credenciais.provedor(), credenciais.ProvedorEmMemoria)
    assert isinstance(oauth.pedidos(), oauth.PedidosEmMemoria)


def test_chave_invalida_derruba_a_subida(monkeypatch):
    monkeypatch.setattr(configuracao, "chave_credenciais", SecretStr("isto-nao-e-uma-chave"))
    with pytest.raises(RuntimeError, match="CHAVE_CREDENCIAIS inválida") as erro:
        credenciais_banco.ligar_ao_processo()
    assert "isto-nao-e-uma-chave" not in str(erro.value)
