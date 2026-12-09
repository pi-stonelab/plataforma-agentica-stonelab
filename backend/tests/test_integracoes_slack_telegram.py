"""Slack e Telegram: mensagem num canal (ou chat) interno da lista do .env, com confirmação de quem pediu.

O cliente é o de verdade; só o servidor é falso (`apoio_integracoes_externas.py`, no formato das APIs).
"""

import json
import logging
import os
import traceback
from datetime import timedelta

import pytest
from ferramentas import catalogo, confirmacoes, integracoes
from ferramentas.confirmacoes import MENSAGEM_EFEITO_INCERTO, mensagem_nada_saiu
from ferramentas.integracoes import credenciais
from ferramentas.integracoes.__main__ import principal
from ferramentas.integracoes.conector import LimiteDePedidos
from ferramentas.integracoes.slack.conector import CONECTOR as SLACK
from ferramentas.integracoes.slack.conector import FONTE_REAL as FONTE_SLACK
from ferramentas.integracoes.slack.conector import FONTE_SIMULADA as SLACK_SIMULADO
from ferramentas.integracoes.telegram.conector import CONECTOR as TELEGRAM
from ferramentas.integracoes.telegram.conector import FONTE_REAL as FONTE_TELEGRAM
from ferramentas.integracoes.telegram.conector import FONTE_SIMULADA as TELEGRAM_SIMULADO

from .apoio_ferramentas import (
    FUNCIONARIO_DO_CARGO,
    limpar_estado,
    mundo_do_mock,
    usuario_do_diretorio,
)
from .apoio_http import porta_que_recusa
from .apoio_integracoes_externas import (
    ANA,
    SLACK_TOKEN,
    TELEGRAM_BOT,
    TELEGRAM_TOKEN,
    ServidorDeApi,
    SlackDeTeste,
    TelegramDeTeste,
    ambiente_do_slack,
    ambiente_do_telegram,
    ligar_slack,
    resposta_json,
)

SLACK_FERRAMENTA, TELEGRAM_FERRAMENTA = "enviar_mensagem_slack", "enviar_aviso_telegram"
AGENTE = (SLACK_FERRAMENTA, TELEGRAM_FERRAMENTA)
ASSINATURA_DA_ANA = "\n\n— Ana, pela Plataforma Agêntica"


@pytest.fixture(scope="module")
def engine():
    return mundo_do_mock()


@pytest.fixture(autouse=True)
def estado_limpo(engine):
    limpar_estado()
    yield
    limpar_estado()


@pytest.fixture
def ana(engine):
    return usuario_do_diretorio(engine, FUNCIONARIO_DO_CARGO["atendente_n1"])


def _no_ambiente(monkeypatch, valores):
    for nome, valor in valores.items():
        monkeypatch.setenv(nome, valor)


@pytest.fixture
def slack(monkeypatch):
    dados = SlackDeTeste()
    with ServidorDeApi(dados) as servidor:
        _no_ambiente(monkeypatch, ambiente_do_slack(servidor))
        ligar_slack()  # a conta Slack da Ana está ligada em Conectores
        yield servidor, dados


@pytest.fixture
def telegram(monkeypatch):
    dados = TelegramDeTeste()
    with ServidorDeApi(dados) as servidor:
        _no_ambiente(monkeypatch, ambiente_do_telegram(servidor))
        yield servidor, dados


def previa(nome, argumentos, usuario):
    resposta = catalogo.executar(nome, argumentos, usuario, AGENTE)
    assert resposta["status"] == "ok", resposta
    return resposta["dados"]


# --- Slack --------------------------------------------------------------------------------------------------


def test_slack_publica_no_id_do_apelido_o_texto_mascarado_e_assinado(slack, ana):
    servidor, dados = slack
    preparada = previa(SLACK_FERRAMENTA, {"canal": "Financeiro", "texto": "Cartão 4111 1111 1111 1111 do lojista"}, ana)
    assert preparada["canal"] == "#financeiro"
    assert preparada["texto"] == "Cartão **** **** **** 1111 do lojista" + ASSINATURA_DA_ANA  # a assinatura já na prévia
    assert servidor.pedidos == []
    resultado = confirmacoes.confirmar(preparada["confirmacao_id"], ana)
    assert resultado["dados"] == {"canal": "financeiro", "fonte": FONTE_SLACK}
    (publicada,) = dados.publicadas
    assert publicada == {
        "channel": "C0123ABCD", "text": preparada["texto"], "mrkdwn": False, "unfurl_links": False, "unfurl_media": False,
    }
    assert servidor.pedidos[0].cabecalhos["authorization"] == f"Bearer {SLACK_TOKEN}"


def test_slack_canal_fora_da_lista_diz_os_liberados_e_nao_chama_nada(slack, ana):
    servidor, _ = slack
    resposta = catalogo.executar(SLACK_FERRAMENTA, {"canal": "C9999ZZZZ", "texto": "oi"}, ana, AGENTE)
    assert resposta["tipo_erro"] == "parametro_invalido"
    assert resposta["mensagem"] == "Canal fora da lista desta plataforma. Liberados: arquivado, financeiro, plantao."
    assert servidor.pedidos == []


@pytest.mark.parametrize(
    ("canais", "erro_esperado"),
    [("financeiro:C0999XXXX", "não existe mais"), ("financeiro:C0789IJKL", "não existe mais")],
)
def test_slack_canal_que_recusa_nao_publica_e_nao_pausa(slack, ana, monkeypatch, canais, erro_esperado):
    monkeypatch.setenv("SLACK_CANAIS", canais)
    for _ in range(4):
        confirmacao_id = previa(SLACK_FERRAMENTA, {"canal": "financeiro", "texto": "oi"}, ana)["confirmacao_id"]
        resultado = confirmacoes.confirmar(confirmacao_id, ana)
        assert resultado["tipo_erro"] == "integracao_indisponivel" and erro_esperado in resultado["mensagem"]
        assert "Nada foi enviado" in resultado["mensagem"]
    assert SLACK.saude() != "pausada"


@pytest.mark.parametrize(
    ("erro", "falha"),
    [("ratelimited", LimiteDePedidos(segundos=30)), ("erro_que_o_slack_inventou", None)],
)
def test_slack_limite_e_recusa_desconhecida_dizem_que_nada_saiu(slack, ana, erro, falha):
    _, dados = slack
    confirmacao_id = previa(SLACK_FERRAMENTA, {"canal": "plantao", "texto": "oi"}, ana)["confirmacao_id"]
    dados.recusa_seguinte = erro
    resultado = confirmacoes.confirmar(confirmacao_id, ana)
    esperada = mensagem_nada_saiu(catalogo.carregar()[SLACK_FERRAMENTA], falha)
    assert (resultado["tipo_erro"], resultado["mensagem"]) == ("integracao_indisponivel", esperada)
    assert dados.publicadas == []


@pytest.mark.parametrize(
    "responder",
    [
        lambda pedido: resposta_json({"ok": True}),  # publicou, mas sem o ts
        lambda pedido: (200, {"Content-Type": "application/json"}, b"<html>"),
        lambda pedido: (None, {}, b""),
    ],
    ids=["sem_ts", "corpo_quebrado", "sem_resposta"],
)
def test_slack_sem_resultado_legivel_pode_ter_publicado(slack, ana, responder):
    servidor, _ = slack
    confirmacao_id = previa(SLACK_FERRAMENTA, {"canal": "plantao", "texto": "oi"}, ana)["confirmacao_id"]
    servidor.responder = responder
    resultado = confirmacoes.confirmar(confirmacao_id, ana)
    assert resultado["mensagem"] == MENSAGEM_EFEITO_INCERTO and len(servidor.pedidos) == 1


def test_slack_token_que_o_slack_revogou_esquece_a_conta_e_manda_conectar_de_novo(slack, ana):
    _, dados = slack
    confirmacao_id = previa(SLACK_FERRAMENTA, {"canal": "plantao", "texto": "oi"}, ana)["confirmacao_id"]
    dados.tokens.clear()  # o Slack respondeu invalid_auth: a pessoa tirou o app do workspace
    resultado = confirmacoes.confirmar(confirmacao_id, ana)
    assert resultado["tipo_erro"] == "integracao_indisponivel" and "Conectores" in resultado["mensagem"]
    assert credenciais.provedor().ler(ANA, "slack") is None
    semana = catalogo.executar(SLACK_FERRAMENTA, {"canal": "plantao", "texto": "oi"}, ana, AGENTE)
    assert semana["tipo_erro"] == "integracao_indisponivel" and "Conectores" in semana["mensagem"]  # nem a prévia sai


def test_slack_sem_conta_ligada_nem_monta_a_previa(slack, ana):
    servidor, _ = slack
    credenciais.provedor().apagar(ANA, "slack")
    resposta = catalogo.executar(SLACK_FERRAMENTA, {"canal": "plantao", "texto": "oi"}, ana, AGENTE)
    assert resposta["tipo_erro"] == "integracao_indisponivel"
    assert "conectar a conta em Conectores" in resposta["mensagem"] and servidor.pedidos == []


def test_slack_testar_confere_o_app_sem_nenhuma_conta_e_lista_os_canais(slack):
    credenciais.provedor().apagar(ANA, "slack")
    linhas = []
    principal(["testar", "slack"], ambiente={**os.environ, "MODO_TERMINAL": "1"}, escrever=linhas.append)
    assert "aceitou o app" in linhas[0] and "Canais liberados: arquivado, financeiro, plantao." in linhas[0]
    with pytest.raises(SystemExit) as erro:
        principal(["testar", "slack"], ambiente={**os.environ, "SLACK_CLIENT_SECRET": "segredoslackerrado", "MODO_TERMINAL": "1"})
    assert "recusou a credencial" in str(erro.value)


# --- Telegram -----------------------------------------------------------------------------------------------


def test_telegram_envia_ao_chat_do_apelido_sem_formatacao_nem_previa_de_link(telegram, ana):
    _, dados = telegram
    preparada = previa(TELEGRAM_FERRAMENTA, {"chat": "plantao", "texto": "Core fora do ar desde 10h"}, ana)
    resultado = confirmacoes.confirmar(preparada["confirmacao_id"], ana)
    assert resultado["dados"] == {"chat": "plantao", "fonte": FONTE_TELEGRAM}
    (enviada,) = dados.enviadas
    assert enviada == {
        "chat_id": "-1001234567890",
        "text": "Core fora do ar desde 10h" + ASSINATURA_DA_ANA,
        "link_preview_options": {"is_disabled": True},
    }
    assert "parse_mode" not in enviada


def test_telegram_chat_que_o_bot_nao_alcanca_nao_envia_nada(telegram, ana, monkeypatch):
    _, dados = telegram
    monkeypatch.setenv("TELEGRAM_CHATS", "plantao:-1009999999999")
    confirmacao_id = previa(TELEGRAM_FERRAMENTA, {"chat": "plantao", "texto": "oi"}, ana)["confirmacao_id"]
    resultado = confirmacoes.confirmar(confirmacao_id, ana)
    assert resultado["tipo_erro"] == "integracao_indisponivel" and "o bot não está nele" in resultado["mensagem"]
    assert dados.enviadas == [] and TELEGRAM.saude() != "pausada"


@pytest.mark.parametrize(
    "falha",
    ["sem_resposta", "500", "timeout", "token_errado", "porta_fechada", "corpo_quebrado"],
)
def test_token_do_telegram_nunca_aparece_em_log_erro_estado_nem_traceback(telegram, ana, monkeypatch, caplog, falha):
    servidor, _ = telegram
    caplog.set_level(logging.DEBUG)
    confirmacao_id = previa(TELEGRAM_FERRAMENTA, {"chat": "coordenacao", "texto": "oi"}, ana)["confirmacao_id"]
    respostas = {
        "sem_resposta": lambda pedido: (None, {}, b""),
        "500": lambda pedido: resposta_json({"ok": False}, 500),
        "token_errado": lambda pedido: resposta_json({"ok": False, "error_code": 401, "description": "Unauthorized"}, 401),
        "corpo_quebrado": lambda pedido: (200, {"Content-Type": "application/json"}, b"{"),
    }
    if falha in respostas:
        servidor.responder = respostas[falha]
    if falha == "timeout":
        servidor.atraso = 0.5
        monkeypatch.setattr("ferramentas.integracoes.cliente_http.TEMPO_LIMITE", 0.2)
    excecoes = []
    if falha == "porta_fechada":
        with porta_que_recusa() as url:
            monkeypatch.setenv("TELEGRAM_URL", url)
            resultado = confirmacoes.confirmar(confirmacao_id, ana)
            try:
                TELEGRAM.enviar(ANA, "coordenacao", "oi")
            except Exception as erro:  # noqa: BLE001
                excecoes.append(erro)
    else:
        resultado = confirmacoes.confirmar(confirmacao_id, ana)
        try:
            TELEGRAM.enviar(ANA, "coordenacao", "oi")
        except Exception as erro:  # noqa: BLE001
            excecoes.append(erro)
    assert resultado["status"] == "erro"
    rastros = "".join("".join(traceback.format_exception(e)) + repr(e) for e in excecoes)
    texto = json.dumps([resultado, integracoes.estado_integracoes()], ensure_ascii=False) + caplog.text + rastros
    segredo = TELEGRAM_TOKEN.split(":")[1]
    assert segredo not in texto and TELEGRAM_TOKEN not in texto


def test_telegram_testar_diz_o_nome_do_bot(telegram):
    linhas = []
    principal(["testar", "telegram"], ambiente={**os.environ, "MODO_TERMINAL": "1"}, escrever=linhas.append)
    assert "@stonelab_plataforma_bot" in linhas[0]
    assert "coordenacao: ok." in linhas[0] and "plantao: ok." in linhas[0]


# --- configuração, simulado e permissão ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("variavel", "valor"),
    [
        ("SLACK_CLIENT_ID", "id-que-nao-e-do-slack"),
        ("SLACK_CLIENT_SECRET", "curto"),
        ("SLACK_REDIRECT_URI", "ftp://plataforma.example/retorno"),
        ("SLACK_CANAIS", "C0123ABCD"),
        ("SLACK_CANAIS", "Financeiro:C0123ABCD"),
        ("SLACK_CANAIS", "fin:C0123ABCD,fin:C0456EFGH"),
        ("SLACK_CANAIS", ""),
        ("SLACK_URL", "https://slack.com/api?x=1"),
    ],
)
def test_slack_configuracao_errada_some_do_modelo(slack, ana, monkeypatch, variavel, valor):
    monkeypatch.setenv(variavel, valor)
    assert SLACK.saude() == "configuracao_invalida"
    assert SLACK_FERRAMENTA not in catalogo.ferramentas_liberadas(ana, AGENTE)
    assert SLACK.problema_de_configuracao().startswith(variavel)


@pytest.mark.parametrize(
    ("variavel", "valor"),
    [("TELEGRAM_TOKEN", "123:curto"), ("TELEGRAM_TOKEN", "123456789:AAH/../../x/abcdefghijklmnopqrstuvwxyz"),
     ("TELEGRAM_CHATS", "plantao:@canal"), ("TELEGRAM_URL", "http://api.telegram.org")],
)
def test_telegram_configuracao_errada_some_do_modelo(telegram, ana, monkeypatch, variavel, valor):
    monkeypatch.setenv(variavel, valor)
    assert TELEGRAM.saude() == "configuracao_invalida"
    assert TELEGRAM_FERRAMENTA not in catalogo.ferramentas_liberadas(ana, AGENTE)


def test_sem_grupos_liberados_o_telegram_precisa_do_usuario_do_bot(telegram, monkeypatch):
    monkeypatch.setenv("TELEGRAM_CHATS", "")
    monkeypatch.setenv("TELEGRAM_BOT_USUARIO", "bot com espaço")
    assert TELEGRAM.saude() == "configuracao_invalida"
    assert TELEGRAM.problema_de_configuracao().startswith("TELEGRAM_BOT_USUARIO")
    monkeypatch.setenv("TELEGRAM_BOT_USUARIO", "@" + TELEGRAM_BOT)
    assert TELEGRAM.configurado() and TELEGRAM.apelidos() == ["eu"]  # só o chat da própria pessoa


def test_sem_token_os_dois_ficam_desligados(ana):
    assert (SLACK.modo(), TELEGRAM.modo()) == ("desligado", "desligado")
    assert catalogo.ferramentas_liberadas(ana, AGENTE) == []


def test_modo_simulado_guarda_em_memoria_e_diz_que_e_demonstracao(ana, monkeypatch):
    _no_ambiente(monkeypatch, {"SLACK_MODO": "simulado", "TELEGRAM_MODO": "simulado"})
    _no_ambiente(monkeypatch, {"SLACK_CANAIS": "financeiro:C0123ABCD", "TELEGRAM_CHATS": "plantao:-1001234567890"})
    for nome, destino, fonte in [(SLACK_FERRAMENTA, {"canal": "financeiro"}, SLACK_SIMULADO), (TELEGRAM_FERRAMENTA, {"chat": "plantao"}, TELEGRAM_SIMULADO)]:
        confirmacao_id = previa(nome, {**destino, "texto": "teste"}, ana)["confirmacao_id"]
        assert confirmacoes.confirmar(confirmacao_id, ana)["dados"]["fonte"] == fonte
    assert SLACK.simuladas.listar()[0]["texto"] == "teste" + ASSINATURA_DA_ANA
    assert TELEGRAM.simuladas.listar()[0]["destino"] == "plantao"


def test_canal_que_sai_da_lista_depois_da_previa_nao_publica(slack, ana, monkeypatch):
    servidor, _ = slack
    confirmacao_id = previa(SLACK_FERRAMENTA, {"canal": "plantao", "texto": "oi"}, ana)["confirmacao_id"]
    monkeypatch.setenv("SLACK_CANAIS", "financeiro:C0123ABCD")
    resultado = confirmacoes.confirmar(confirmacao_id, ana)
    assert resultado["tipo_erro"] == "parametro_invalido" and servidor.pedidos == []


def test_auditor_e_admin_nao_mandam_mensagem(slack, telegram, engine):
    for cargo in ("auditor_compliance", "admin_plataforma"):
        pessoa = usuario_do_diretorio(engine, FUNCIONARIO_DO_CARGO[cargo])
        assert catalogo.ferramentas_liberadas(pessoa, AGENTE) == []
    cobranca = usuario_do_diretorio(engine, FUNCIONARIO_DO_CARGO["analista_cobranca"])
    assert catalogo.ferramentas_liberadas(cobranca, AGENTE) == sorted(AGENTE)


def test_modo_simulado_sem_lista_usa_destinos_de_exemplo(ana, monkeypatch):
    _no_ambiente(monkeypatch, {"SLACK_MODO": "simulado", "TELEGRAM_MODO": "simulado"})
    assert SLACK.apelidos() == ["financeiro", "plantao"] and TELEGRAM.apelidos() == ["eu", "plantao"]
    assert previa(TELEGRAM_FERRAMENTA, {"chat": "plantao", "texto": "teste"}, ana)["situacao"] == "aguardando_confirmacao"
    monkeypatch.setenv("SLACK_MODO", "real")  # no real, sem lista nada é liberado
    assert SLACK.configurado() is False


# --- Telegram: o chat de cada pessoa ("eu") -----------------------------------------------------------------


def _codigo_do_link(vinculo):
    return vinculo.link.split("?start=")[1]


def test_vincular_gera_o_link_do_bot_com_codigo_que_vale_dez_minutos(telegram):
    antes = credenciais.agora()
    vinculo = TELEGRAM.vincular(ANA)
    assert vinculo.link.startswith(f"https://t.me/{TELEGRAM_BOT}?start=") and len(_codigo_do_link(vinculo)) >= 40
    assert timedelta(minutes=9, seconds=59) < vinculo.expira_em - antes <= timedelta(minutes=10, seconds=1)
    assert TELEGRAM.chat_vinculado(ANA) is None


def test_conferir_acha_o_start_da_pessoa_e_guarda_o_chat_dela(telegram):
    _, dados = telegram
    codigo = _codigo_do_link(TELEGRAM.vincular(ANA))
    assert TELEGRAM.conferir(ANA) is False  # a pessoa ainda não abriu o link
    dados.pessoa_escreve(f"/start {codigo}", chat_id=555000111)
    assert TELEGRAM.conferir(ANA) is True
    assert TELEGRAM.chat_vinculado(ANA) == "555000111"
    assert credenciais.provedor().ler(ANA, "telegram").conta == "Ana"


def test_codigo_de_outra_pessoa_grupo_vencido_e_reusado_nao_vinculam(telegram):
    _, dados = telegram
    codigo_da_ana = _codigo_do_link(TELEGRAM.vincular(ANA))
    dados.pessoa_escreve(f"/start {codigo_da_ana}", chat_id=-100777, tipo="group")  # grupo: não é o chat privado dela
    assert TELEGRAM.conferir(ANA) is False
    assert TELEGRAM.conferir("F0002") is False  # o código é da Ana: outra pessoa não o usa
    dados.mensagens_do_bot.clear()
    dados.pessoa_escreve(f"/start {codigo_da_ana}", chat_id=555000111)
    assert TELEGRAM.conferir("F0002") is False and TELEGRAM.chat_vinculado("F0002") is None
    assert TELEGRAM.conferir(ANA) is True  # o código da Ana continuou valendo (ninguém o queimou)
    credenciais.provedor().apagar(ANA, "telegram")
    assert TELEGRAM.conferir(ANA) is False  # uso único: reenviar o mesmo /start não vincula de novo


def test_fila_cheia_de_mensagens_antigas_nao_esconde_o_start_de_quem_chega_depois(telegram):
    _, dados = telegram
    for numero in range(150):  # mais do que um `getUpdates` entrega de uma vez
        dados.pessoa_escreve(f"oi {numero}", chat_id=700000000 + numero)
    codigo = _codigo_do_link(TELEGRAM.vincular(ANA))
    dados.pessoa_escreve(f"/start {codigo}", chat_id=555000111)
    assert TELEGRAM.conferir(ANA) is True and TELEGRAM.chat_vinculado(ANA) == "555000111"
    assert dados.mensagens_do_bot == []  # tudo lido foi confirmado ao Telegram: a fila não volta a encher


def test_conferir_de_uma_pessoa_vincula_o_chat_do_dono_de_cada_codigo(telegram):
    _, dados = telegram
    codigo_da_ana = _codigo_do_link(TELEGRAM.vincular(ANA))
    dados.pessoa_escreve(f"/start {codigo_da_ana}", chat_id=555000111)
    assert TELEGRAM.conferir("F0002") is False and TELEGRAM.chat_vinculado("F0002") is None
    assert TELEGRAM.chat_vinculado(ANA) == "555000111"  # o código é da Ana: o chat vai para ela, e para mais ninguém
    assert TELEGRAM.conferir(ANA) is True


def test_codigo_vencido_nao_vincula(telegram, monkeypatch):
    _, dados = telegram
    codigo = _codigo_do_link(TELEGRAM.vincular(ANA))
    dados.pessoa_escreve(f"/start {codigo}")
    depois = credenciais.agora() + timedelta(minutes=11)
    monkeypatch.setattr(credenciais, "agora", lambda: depois)
    assert TELEGRAM.conferir(ANA) is False and TELEGRAM.chat_vinculado(ANA) is None


def test_aviso_para_eu_vai_ao_chat_vinculado_da_propria_pessoa(telegram, ana):
    _, dados = telegram
    codigo = _codigo_do_link(TELEGRAM.vincular(ANA))
    dados.pessoa_escreve(f"/start {codigo}", chat_id=555000111)
    TELEGRAM.conferir(ANA)
    preparada = previa(TELEGRAM_FERRAMENTA, {"chat": "eu", "texto": "Seu relatório saiu"}, ana)
    assert preparada["chat"] == "eu (o seu chat com o bot)"
    resultado = confirmacoes.confirmar(preparada["confirmacao_id"], ana)
    assert resultado["status"] == "ok"
    assert dados.enviadas[-1]["chat_id"] == "555000111"


def test_aviso_para_eu_sem_vinculo_nem_monta_a_previa(telegram, ana):
    resposta = catalogo.executar(TELEGRAM_FERRAMENTA, {"chat": "eu", "texto": "oi"}, ana, AGENTE)
    assert resposta["tipo_erro"] == "integracao_indisponivel" and "Conectores" in resposta["mensagem"]
    assert telegram[1].enviadas == []


def test_vincular_exige_o_telegram_ligado_e_o_bot_conhecido(telegram, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_USUARIO", "")
    monkeypatch.setenv("TELEGRAM_CHATS", "")
    with pytest.raises(ConnectionError):
        TELEGRAM.vincular(ANA)
