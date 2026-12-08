"""A prévia de uma escrita avisa quando o assistente leu conteúdo de terceiros pouco antes de montá-la.

Defesa em camadas contra injeção de prompt: a confirmação humana é a principal, e o aviso põe o olhar de quem confirma
no texto e no destino. Os dados são os do mock (M00001 é da carteira varejo da Ana).
"""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from ferramentas import catalogo, confirmacoes, dados_sinteticos, leitura_de_terceiros
from ferramentas.comunicacao.enviar_email.func import EnviarEmail
from ferramentas.integracoes.email_leitura.conector import CONECTOR as EMAIL_LEITURA
from ferramentas.leitura_de_terceiros import AVISO_DE_LEITURA_DE_TERCEIROS, JANELA_EM_SEGUNDOS

from .apoio_ferramentas import (
    FUNCIONARIO_DO_CARGO,
    limpar_estado,
    mundo_do_mock,
    usuario_do_diretorio,
)

ENVIAR = "enviar_email"
LER_EMAILS = "buscar_emails"
CONSULTAR_CAMPOS = "consultar_transacoes_cliente"
AGENTE = (ENVIAR, LER_EMAILS, CONSULTAR_CAMPOS)
PEDIDO = {"id_cliente": "M00001", "assunto": "Liquidação de 14/10", "corpo": "Olá, a liquidação falhou."}
HOJE = dados_sinteticos.HOJE_DO_MOCK
FUSO = ZoneInfo("America/Sao_Paulo")


@pytest.fixture(scope="module")
def engine():
    return mundo_do_mock()


@pytest.fixture(autouse=True)
def estado_limpo(engine, monkeypatch):
    limpar_estado()
    monkeypatch.setenv("EMAIL_LEITURA_MODO", "simulado")  # a caixa montada com o mundo simulado: sem servidor
    monkeypatch.setattr(EMAIL_LEITURA, "agora_real", lambda: datetime(HOJE.year, HOJE.month, HOJE.day, 12, tzinfo=FUSO))
    yield
    limpar_estado()


@pytest.fixture
def ana(engine):
    return usuario_do_diretorio(engine, FUNCIONARIO_DO_CARGO["atendente_n1"])


@pytest.fixture
def relogio(monkeypatch):
    """Um relógio que só anda quando o teste manda."""
    instante = [1000.0]
    monkeypatch.setattr(leitura_de_terceiros, "agora", lambda: instante[0])
    return instante


def preparar(usuario):
    return catalogo.executar(ENVIAR, PEDIDO, usuario, AGENTE)


def ler_email(usuario):
    resposta = catalogo.executar(LER_EMAILS, {"id_cliente": "M00001"}, usuario, AGENTE)
    assert resposta["status"] == "ok", resposta
    return resposta


def aviso_da(resposta):
    assert resposta["status"] == "ok", resposta
    return resposta["dados"].get("aviso") or ""


def test_sem_leitura_de_terceiros_a_previa_nao_traz_o_aviso(ana):
    assert AVISO_DE_LEITURA_DE_TERCEIROS not in aviso_da(preparar(ana))


def test_depois_de_ler_conteudo_de_terceiros_a_previa_traz_o_aviso(ana):
    ler_email(ana)
    assert AVISO_DE_LEITURA_DE_TERCEIROS in aviso_da(preparar(ana))


def test_o_aviso_vai_tambem_para_o_cartao_da_interface(ana):
    ler_email(ana)
    catalogo.executar(ENVIAR, PEDIDO, ana, AGENTE, contexto={"execucao_id": "EXEC-1", "passo": 1, "agente_id": "geral"})
    (cartao,) = confirmacoes.confirmacoes_da_execucao("EXEC-1", ana)
    assert AVISO_DE_LEITURA_DE_TERCEIROS in cartao["aviso"]


def test_o_aviso_da_ferramenta_continua_junto_do_aviso_da_leitura(ana, monkeypatch):
    monkeypatch.setattr(EnviarEmail, "aviso_da_previa", lambda self, conteudo=None: "Aviso da ferramenta.")
    assert aviso_da(preparar(ana)) == "Aviso da ferramenta."
    confirmacoes.limpar()
    ler_email(ana)
    assert aviso_da(preparar(ana)) == f"Aviso da ferramenta. {AVISO_DE_LEITURA_DE_TERCEIROS}"


def test_leitura_de_dado_da_plataforma_sem_texto_de_terceiros_nao_gera_o_aviso(ana):
    resposta = catalogo.executar(CONSULTAR_CAMPOS, {"id_cliente": "M00001"}, ana, AGENTE)
    assert resposta["status"] == "ok", resposta
    assert AVISO_DE_LEITURA_DE_TERCEIROS not in aviso_da(preparar(ana))


def test_leitura_que_falhou_nao_gera_o_aviso(ana):
    catalogo.executar(LER_EMAILS, {"id_cliente": "M00001", "limite": 0}, ana, AGENTE)
    assert AVISO_DE_LEITURA_DE_TERCEIROS not in aviso_da(preparar(ana))


def test_o_aviso_vale_so_para_a_pessoa_que_leu(ana, engine):
    outra = usuario_do_diretorio(engine, FUNCIONARIO_DO_CARGO["especialista_n2"])
    ler_email(ana)
    assert leitura_de_terceiros.leu_ha_pouco(ana.id_usuario)
    assert not leitura_de_terceiros.leu_ha_pouco(outra.id_usuario)


def test_o_aviso_some_depois_da_janela(ana, relogio):
    ler_email(ana)
    relogio[0] += JANELA_EM_SEGUNDOS - 1
    assert AVISO_DE_LEITURA_DE_TERCEIROS in aviso_da(preparar(ana))
    confirmacoes.limpar()
    relogio[0] += 2
    assert AVISO_DE_LEITURA_DE_TERCEIROS not in aviso_da(preparar(ana))


def test_nova_leitura_renova_a_janela(ana, relogio):
    ler_email(ana)
    relogio[0] += JANELA_EM_SEGUNDOS - 10
    ler_email(ana)
    relogio[0] += 100
    assert AVISO_DE_LEITURA_DE_TERCEIROS in aviso_da(preparar(ana))


def test_a_memoria_guarda_so_o_codigo_da_pessoa_e_a_hora(ana):
    ler_email(ana)
    guardado = json.dumps({str(c): v for c, v in leitura_de_terceiros._ULTIMA_LEITURA.items()})
    assert list(leitura_de_terceiros._ULTIMA_LEITURA) == [ana.id_usuario]
    assert "liquidação" not in guardado.lower()


def test_a_memoria_tem_teto_de_pessoas(relogio, monkeypatch):
    monkeypatch.setattr(leitura_de_terceiros, "LIMITE_DE_PESSOAS", 3)
    for numero in range(10):
        relogio[0] += 1
        leitura_de_terceiros.registrar_leitura(f"U{numero}")
    assert list(leitura_de_terceiros._ULTIMA_LEITURA) == ["U7", "U8", "U9"]


def test_quem_ficou_fora_da_janela_sai_da_memoria_na_proxima_leitura(relogio):
    leitura_de_terceiros.registrar_leitura("U1")
    relogio[0] += JANELA_EM_SEGUNDOS + 1
    leitura_de_terceiros.registrar_leitura("U2")
    assert list(leitura_de_terceiros._ULTIMA_LEITURA) == ["U2"]


def test_usuario_sem_codigo_nao_entra_na_memoria():
    leitura_de_terceiros.registrar_leitura(None)
    leitura_de_terceiros.registrar_leitura("")
    assert leitura_de_terceiros._ULTIMA_LEITURA == {}
