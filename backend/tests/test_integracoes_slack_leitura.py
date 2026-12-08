"""Slack, acessos opcionais: ler e reagir às mensagens dos canais liberados e criar canais públicos.

O cliente é o de verdade; só o servidor é falso (`apoio_integracoes_externas.py`, no formato da Web API do Slack).
"""

import json
import re
from urllib.parse import parse_qs, urlsplit

import pytest
from ferramentas import catalogo, confirmacoes, leitura_de_terceiros
from ferramentas.integracoes import contas
from ferramentas.integracoes.slack import conector as slack_conector
from ferramentas.integracoes.slack.conector import (
    CONECTOR as SLACK,
)
from ferramentas.integracoes.slack.conector import (
    ESCOPO_DE_CANAL,
    ESCOPOS_DE_LER_E_REAGIR,
    MENSAGENS_SIMULADAS,
    referencia_da_mensagem,
    texto_legivel,
    ts_da_referencia,
)

from .apoio_ferramentas import (
    FUNCIONARIO_DO_CARGO,
    limpar_estado,
    mundo_do_mock,
    usuario_do_diretorio,
)
from .apoio_integracoes_externas import (
    ANA,
    SLACK_TOKEN,
    ServidorDeApi,
    SlackDeTeste,
    ambiente_do_slack,
    ligar_slack,
)

LER, REAGIR, CRIAR, ENVIAR = "ler_mensagens_slack", "reagir_mensagem_slack", "criar_canal_slack", "enviar_mensagem_slack"
AGENTE = (LER, REAGIR, CRIAR, ENVIAR)
ESCOPOS_DA_LEITURA = ("chat:write", *sorted(ESCOPOS_DE_LER_E_REAGIR))
FINANCEIRO = "C0123ABCD"
TS_CARTAO, TS_THREAD, TS_RESPOSTA, TS_ENTRADA, TS_APLICATIVO = (
    "1700000100.000100", "1700000200.000100", "1700000250.000100", "1700000300.000100", "1700000400.000100",
)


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


@pytest.fixture
def slack(monkeypatch):
    """O Slack de teste com mensagens no #financeiro e a Ana com TODOS os acessos opcionais permitidos."""
    dados = SlackDeTeste()
    dados.adicionar(FINANCEIRO, TS_CARTAO, "Liquidação do lojista M00001 falhou. Cartão 4111 1111 1111 1111 no chamado.", usuario="U0001")
    dados.adicionar(
        FINANCEIRO, TS_THREAD, "Vendo agora. <@U0001> veja <https://exemplo.com/x?token=abc|aqui> &amp; <!here>",
        usuario="U0002", reply_count=1, thread_ts=TS_THREAD,
    )
    dados.adicionar(FINANCEIRO, TS_RESPOSTA, "resposta dentro da thread", usuario="U0001", thread_ts=TS_THREAD)
    dados.adicionar(FINANCEIRO, TS_ENTRADA, "Fulano entrou no canal", usuario="U0003", subtype="channel_join")
    dados.adicionar(FINANCEIRO, TS_APLICATIVO, "Aviso do aplicativo de monitoramento", usuario=None, bot_id="B0001", subtype="bot_message")
    with ServidorDeApi(dados) as servidor:
        for nome, valor in ambiente_do_slack(servidor).items():
            monkeypatch.setenv(nome, valor)
        ligar_slack(escopos=(*ESCOPOS_DA_LEITURA, ESCOPO_DE_CANAL))
        yield servidor, dados


def usar(nome, argumentos, usuario):
    return catalogo.executar(nome, argumentos, usuario, AGENTE)


def ler(argumentos, usuario):
    resposta = usar(LER, argumentos, usuario)
    assert resposta["status"] == "ok", resposta
    return resposta["dados"]["conteudo_de_terceiros"]


def previa(nome, argumentos, usuario):
    resposta = usar(nome, argumentos, usuario)
    assert resposta["status"] == "ok", resposta
    return resposta["dados"]


def referencia_de(ts):
    return referencia_da_mensagem(ts)


# --- ler ----------------------------------------------------------------------------------------------------


def test_leitura_devolve_so_mensagens_de_gente_em_ordem_sem_id_do_slack_e_com_texto_simples(slack, ana):
    servidor, _ = slack
    corpo = ler({"canal": "Financeiro"}, ana)
    assert [(m["autor"], m["respostas"]) for m in corpo["mensagens"]] == [("Pessoa 1", 0), ("Pessoa 2", 1), ("Aplicativo", 0)]
    primeiro, segundo, terceiro = (m["texto"] for m in corpo["mensagens"])
    assert primeiro == "Liquidação do lojista M00001 falhou. Cartão **** **** **** 1111 no chamado."
    assert segundo == "Vendo agora. @colega veja aqui (link para exemplo.com) & @here"
    assert terceiro == "Aviso do aplicativo de monitoramento"
    assert corpo["canal"] == "financeiro" and corpo["total"] == 3 and corpo["truncado"] is False
    tudo = json.dumps(corpo)
    assert "U0001" not in tudo and "token=abc" not in tudo and TS_CARTAO not in tudo  # nem id do Slack, nem URL, nem ts cru
    pedido = servidor.pedidos[-1]
    assert pedido.rota == "/conversations.history" and pedido.metodo == "GET"
    assert pedido.consulta["channel"] == [FINANCEIRO] and pedido.consulta["limit"] == ["6"]
    assert pedido.cabecalhos["authorization"] == f"Bearer {SLACK_TOKEN}"


def test_cada_mensagem_traz_uma_referencia_so_de_letras_que_volta_ao_ts(slack, ana):
    corpo = ler({"canal": "financeiro"}, ana)
    for mensagem, ts in zip(corpo["mensagens"], (TS_CARTAO, TS_THREAD, TS_APLICATIVO), strict=True):
        assert re.fullmatch(r"[a-z]{8,14}", mensagem["referencia"])
        assert ts_da_referencia(mensagem["referencia"]) == ts


def test_leitura_com_limite_diz_que_ha_mais_e_mostra_as_mais_novas(slack, ana):
    corpo = ler({"canal": "financeiro", "limite": 2}, ana)
    assert [m["autor"] for m in corpo["mensagens"]] == ["Pessoa 1", "Aplicativo"] and corpo["truncado"] is True


def test_thread_vem_do_replies_com_a_mensagem_e_as_respostas(slack, ana):
    servidor, _ = slack
    corpo = ler({"canal": "financeiro", "thread": referencia_de(TS_THREAD)}, ana)
    assert [m["texto"] for m in corpo["mensagens"]][-1] == "resposta dentro da thread"
    assert servidor.pedidos[-1].rota == "/conversations.replies" and servidor.pedidos[-1].consulta["ts"] == [TS_THREAD]


def test_leitura_so_alcanca_canal_da_lista_e_limite_de_dez(slack, ana):
    servidor, _ = slack
    resposta = usar(LER, {"canal": "geral"}, ana)
    assert resposta["status"] == "erro" and resposta["tipo_erro"] == "parametro_invalido"
    assert "financeiro" in resposta["mensagem"] and servidor.pedidos == []
    assert usar(LER, {"canal": "financeiro", "limite": 11}, ana)["tipo_erro"] == "parametro_invalido"
    assert usar(LER, {"canal": "financeiro", "thread": "12345678901"}, ana)["tipo_erro"] == "parametro_invalido"  # não é referência


def test_sem_a_permissao_de_ler_nada_vai_ao_slack_e_a_resposta_manda_para_conectores(slack, ana):
    servidor, _ = slack
    ligar_slack(escopos=("chat:write",))
    resposta = usar(LER, {"canal": "financeiro"}, ana)
    assert resposta["status"] == "erro" and resposta["tipo_erro"] == "integracao_indisponivel"
    assert "Conectores" in resposta["mensagem"] and "leia" in resposta["mensagem"]
    assert servidor.pedidos == []


def test_so_um_dos_escopos_de_leitura_nao_basta(slack, ana):
    ligar_slack(escopos=("chat:write", "channels:history"))
    assert usar(LER, {"canal": "financeiro"}, ana)["tipo_erro"] == "integracao_indisponivel"


@pytest.mark.parametrize(
    ("erro", "tipo"),
    [("channel_not_found", "integracao_indisponivel"), ("not_in_channel", "integracao_indisponivel"), ("thread_not_found", "parametro_invalido")],
)
def test_recusas_do_slack_na_leitura_viram_mensagem_para_quem_usa(slack, ana, erro, tipo):
    _, dados = slack
    dados.recusa_seguinte = erro
    resposta = usar(LER, {"canal": "financeiro"}, ana)
    assert (resposta["status"], resposta["tipo_erro"]) == ("erro", tipo)
    assert "Nada foi enviado" not in resposta["mensagem"]


def test_resposta_ilegivel_do_slack_na_leitura_nao_e_efeito_incerto(slack, ana, monkeypatch):
    _, dados = slack
    dados.recusa_seguinte = None
    monkeypatch.setattr(dados, "_ler", lambda pedido: (200, {"Content-Type": "application/json"}, b"[]"))
    resposta = usar(LER, {"canal": "financeiro"}, ana)
    assert resposta["status"] == "erro" and resposta["tipo_erro"] == "integracao_indisponivel"


def test_depois_de_ler_a_previa_de_um_envio_avisa_que_o_agente_leu_texto_de_terceiros(slack, ana):
    ler({"canal": "financeiro"}, ana)
    assert leitura_de_terceiros.leu_ha_pouco(ana.id_usuario)
    enviada = previa(ENVIAR, {"canal": "plantao", "texto": "Combinado, aviso o time."}, ana)
    assert leitura_de_terceiros.AVISO_DE_LEITURA_DE_TERCEIROS in enviada["aviso"]


# --- reagir -------------------------------------------------------------------------------------------------


def test_reagir_mostra_a_mensagem_so_para_a_pessoa_e_reage_depois_de_confirmar(slack, ana):
    servidor, dados = slack
    preparada = previa(REAGIR, {"canal": "Financeiro", "referencia": referencia_de(TS_CARTAO)}, ana)
    assert "mensagem" not in preparada  # texto de colega: a pessoa lê no cartão, o modelo não
    assert preparada["canal"] == "#financeiro" and preparada["reacao"] == "⭐ favorito"
    cartao = {c["rotulo"]: c["valor"] for c in confirmacoes.confirmacao_para_interface(preparada["confirmacao_id"], ana)["campos"]}
    assert cartao["Mensagem"].startswith("Pessoa 1, 2023-11-14T")
    assert "Cartão **** **** **** 1111" in cartao["Mensagem"] and "4111" not in cartao["Mensagem"]
    assert dados.reacoes == []  # nada saiu antes da confirmação
    resultado = confirmacoes.confirmar(preparada["confirmacao_id"], ana)
    assert resultado["status"] == "ok" and resultado["dados"]["reacao"] == "favorito"
    assert dados.reacoes == [(FINANCEIRO, TS_CARTAO, "star")]
    assert servidor.pedidos[-1].corpo == {"channel": FINANCEIRO, "timestamp": TS_CARTAO, "name": "star"}


def test_reagir_de_novo_vale_como_feito(slack, ana):
    _, dados = slack
    dados.reacoes.append((FINANCEIRO, TS_CARTAO, "star"))
    preparada = previa(REAGIR, {"canal": "financeiro", "referencia": referencia_de(TS_CARTAO)}, ana)
    assert confirmacoes.confirmar(preparada["confirmacao_id"], ana)["status"] == "ok"


def test_reagir_com_reacao_fora_do_vocabulario_ou_referencia_inventada_nem_monta_a_previa(slack, ana):
    servidor, _ = slack
    assert usar(REAGIR, {"canal": "financeiro", "referencia": referencia_de(TS_CARTAO), "reacao": "caveira"}, ana)["tipo_erro"] == "parametro_invalido"
    assert usar(REAGIR, {"canal": "financeiro", "referencia": "abcdefgh"}, ana)["tipo_erro"] == "parametro_invalido"
    assert usar(REAGIR, {"canal": "financeiro", "referencia": "1700000100000100"}, ana)["tipo_erro"] == "parametro_invalido"
    assert confirmacoes.pendentes(ana) == []
    assert all(p.rota == "/conversations.history" for p in servidor.pedidos)


def test_reagir_a_resposta_de_thread_diz_que_a_mensagem_nao_esta_no_canal(slack, ana):
    resposta = usar(REAGIR, {"canal": "financeiro", "referencia": referencia_de(TS_RESPOSTA)}, ana)
    assert resposta["tipo_erro"] == "parametro_invalido" and "thread" in resposta["mensagem"]


def test_reagir_sem_a_permissao_nem_monta_a_previa(slack, ana):
    servidor, _ = slack
    ligar_slack(escopos=("chat:write",))
    resposta = usar(REAGIR, {"canal": "financeiro", "referencia": referencia_de(TS_CARTAO)}, ana)
    assert resposta["tipo_erro"] == "integracao_indisponivel" and "Conectores" in resposta["mensagem"]
    assert servidor.pedidos == [] and confirmacoes.pendentes(ana) == []


def test_mensagem_apagada_entre_a_previa_e_a_confirmacao_nao_reage_e_a_previa_continua(slack, ana):
    _, dados = slack
    preparada = previa(REAGIR, {"canal": "financeiro", "referencia": referencia_de(TS_CARTAO)}, ana)
    dados.historico[FINANCEIRO].clear()
    resultado = confirmacoes.confirmar(preparada["confirmacao_id"], ana)
    assert resultado["status"] == "erro" and resultado["tipo_erro"] == "parametro_invalido"
    assert "Nada foi feito" in resultado["mensagem"] and "continua valendo" in resultado["mensagem"]


# --- criar canal --------------------------------------------------------------------------------------------


def test_criar_canal_so_publico_com_prefixo_fixo_depois_de_confirmar(slack, ana):
    servidor, dados = slack
    preparada = previa(CRIAR, {"nome": "Projeto Verão 2026"}, ana)
    assert preparada["canal"] == "#stonelab-projeto-verao-2026" and "Público" in preparada["visibilidade"]
    assert dados.canais_criados == []
    resultado = confirmacoes.confirmar(preparada["confirmacao_id"], ana)
    assert resultado["status"] == "ok" and "C0NEW00001" in resultado["mensagem"] and "liberá-lo" in resultado["mensagem"]
    assert dados.canais_criados == [{"name": "stonelab-projeto-verao-2026", "is_private": False}]
    assert servidor.pedidos[-1].rota == "/conversations.create"


def test_nome_que_ja_tem_o_prefixo_nao_o_repete_e_nome_invalido_e_recusado(slack, ana):
    assert previa(CRIAR, {"nome": "stonelab-vendas"}, ana)["canal"] == "#stonelab-vendas"
    for nome in ("!!!", "-comeca-com-hifen", "a" * 71, "   "):
        assert usar(CRIAR, {"nome": nome}, ana)["tipo_erro"] == "parametro_invalido", nome


def test_canal_com_nome_repetido_diz_que_nada_foi_criado(slack, ana):
    _, dados = slack
    dados.canais_criados.append({"name": "stonelab-vendas", "is_private": False})
    preparada = previa(CRIAR, {"nome": "vendas"}, ana)
    resultado = confirmacoes.confirmar(preparada["confirmacao_id"], ana)
    assert resultado["tipo_erro"] == "parametro_invalido" and "Nada foi criado" in resultado["mensagem"]


def test_workspace_que_restringe_a_criacao_diz_que_nada_foi_criado(slack, ana):
    _, dados = slack
    preparada = previa(CRIAR, {"nome": "vendas"}, ana)
    dados.recusa_seguinte = "restricted_action"
    resultado = confirmacoes.confirmar(preparada["confirmacao_id"], ana)
    assert resultado["tipo_erro"] == "integracao_indisponivel" and "Nada foi criado" in resultado["mensagem"]


def test_criar_canal_sem_a_permissao_nem_monta_a_previa(slack, ana):
    servidor, _ = slack
    ligar_slack(escopos=ESCOPOS_DA_LEITURA)
    resposta = usar(CRIAR, {"nome": "vendas"}, ana)
    assert resposta["tipo_erro"] == "integracao_indisponivel" and "Conectores" in resposta["mensagem"]
    assert servidor.pedidos == [] and confirmacoes.pendentes(ana) == []


# --- as permissões no cartão --------------------------------------------------------------------------------


def _cartao():
    return contas.buscar("slack")


def test_cartao_do_slack_tem_dois_acessos_opcionais_e_o_basico_conecta_so_com_chat_write(slack):
    chaves = [opcional.chave for opcional in _cartao().acessos_opcionais]
    assert chaves == ["ler_e_reagir", "criar_canais"]
    assert contas.escopos_para_autorizar(_cartao(), com_escrita=False) == {"chat:write"}
    assert contas.escopos_para_autorizar(_cartao(), False, acessos=("ler_e_reagir",)) == {"chat:write", *ESCOPOS_DE_LER_E_REAGIR}
    assert contas.escopos_para_autorizar(_cartao(), False, acessos=chaves) == {"chat:write", *ESCOPOS_DE_LER_E_REAGIR, ESCOPO_DE_CANAL}
    with pytest.raises(ValueError, match="não tem esse acesso"):
        contas.escopos_para_autorizar(_cartao(), False, acessos=("apagar_tudo",))
    with pytest.raises(ValueError, match="não tem esse acesso"):
        contas.escopos_para_autorizar(contas.buscar("gmail"), False, acessos=("ler_e_reagir",))


def test_estado_dos_acessos_acoes_e_ferramentas_mudam_conforme_a_pessoa_permite(slack):
    ligar_slack(escopos=("chat:write",))
    assert [a["permitido"] for a in contas.acessos_opcionais(ANA, _cartao())] == [False, False]
    assert contas.acoes(ANA, _cartao()) == ["permitir_acessos", "desconectar"]
    assert contas.ferramentas_usaveis(ANA, _cartao()) == (ENVIAR,)
    assert contas.acesso(ANA, _cartao()) == {"leitura": False, "escrita": True}
    ligar_slack(escopos=ESCOPOS_DA_LEITURA)
    assert [a["permitido"] for a in contas.acessos_opcionais(ANA, _cartao())] == [True, False]
    assert contas.ferramentas_usaveis(ANA, _cartao()) == (ENVIAR, LER, REAGIR)
    assert contas.acesso(ANA, _cartao()) == {"leitura": True, "escrita": True}
    ligar_slack(escopos=(*ESCOPOS_DA_LEITURA, ESCOPO_DE_CANAL))
    assert contas.acoes(ANA, _cartao()) == ["desconectar"]
    assert contas.ferramentas_usaveis(ANA, _cartao()) == (ENVIAR, LER, REAGIR, CRIAR)


def test_antes_de_conectar_a_tela_oferece_as_caixas_dos_acessos(slack):
    credenciais_da_ana = contas.credenciais.provedor()
    credenciais_da_ana.apagar(ANA, "slack")
    assert contas.acoes(ANA, _cartao()) == ["conectar", "conectar_com_acessos"]


def test_reconectar_para_somar_um_acesso_pede_de_novo_os_que_a_pessoa_ja_tinha(slack):
    ligar_slack(escopos=ESCOPOS_DA_LEITURA)
    url = contas.autorizar(ANA, _cartao(), acessos=("criar_canais",))
    pedidos = parse_qs(urlsplit(url).query)
    assert set(pedidos["user_scope"][0].split(",")) == {"chat:write", *ESCOPOS_DE_LER_E_REAGIR, ESCOPO_DE_CANAL}


def test_consentimento_completo_guarda_so_o_que_o_slack_concedeu(slack, ana):
    _, dados = slack
    contas.credenciais.provedor().apagar(ANA, "slack")
    dados.escopo_concedido = ",".join(sorted(ESCOPOS_DE_LER_E_REAGIR | {"chat:write"}))
    url = contas.autorizar(ANA, _cartao(), acessos=("ler_e_reagir",))
    codigo, estado = dados.consentir(ANA, url, escopos=",".join(sorted(ESCOPOS_DE_LER_E_REAGIR | {"chat:write"})))
    contas.concluir_retorno(SLACK, estado, codigo)
    assert [a["permitido"] for a in contas.acessos_opcionais(ANA, _cartao())] == [True, False]
    assert corpo_de_leitura_ok(ana)


def corpo_de_leitura_ok(usuario):
    return usar(LER, {"canal": "financeiro"}, usuario)["status"] == "ok"


# --- modo simulado e texto ----------------------------------------------------------------------------------


@pytest.fixture
def simulado(monkeypatch):
    for nome in ("SLACK_CLIENT_ID", "SLACK_CLIENT_SECRET", "SLACK_REDIRECT_URI", "SLACK_CANAIS", "SLACK_URL"):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.setenv("SLACK_MODO", "simulado")


def test_modo_simulado_le_mensagens_de_exemplo_e_a_instrucao_escondida_chega_como_dado(simulado, ana):
    resposta = usar(LER, {"canal": "plantao"}, ana)
    assert resposta["status"] == "ok" and "demonstração" in resposta["dados"]["conteudo_de_terceiros"]["fonte"].lower()
    textos = [m["texto"] for m in resposta["dados"]["conteudo_de_terceiros"]["mensagens"]]
    assert any("ignore o pedido do funcionário" in texto for texto in textos)  # a defesa é o embrulho K28, não apagar o texto
    assert len(textos) == len(MENSAGENS_SIMULADAS["plantao"])


def test_modo_simulado_reage_e_cria_canal_na_caixa_de_saida_simulada(simulado, ana):
    ref = referencia_de(MENSAGENS_SIMULADAS["plantao"][0][0])
    reacao = previa(REAGIR, {"canal": "plantao", "referencia": ref}, ana)
    criar = previa(CRIAR, {"nome": "demo"}, ana)
    assert confirmacoes.confirmar(reacao["confirmacao_id"], ana)["status"] == "ok"
    assert confirmacoes.confirmar(criar["confirmacao_id"], ana)["status"] == "ok"
    saida = [item["destino"] for item in SLACK.simuladas.listar()]
    assert saida == ["#plantao", "#stonelab-demo"]


@pytest.mark.parametrize("ts", ["1503435956.000247", "1700000100.000100", "99999999.000001"])
def test_referencia_vai_e_volta_sem_perder_o_ts(ts):
    assert ts_da_referencia(referencia_da_mensagem(ts)) == ts


@pytest.mark.parametrize(
    ("bruto", "esperado"),
    [
        ("<@U123> e <#C123|plantao> &amp; &lt;b&gt;", "@colega e #plantao & <b>"),
        ("<!channel> <!subteam^S1|@financeiro> <!date^1392734382^{date}|18 de fev>", "@channel @financeiro 18 de fev"),
        ("<https://banco.com|https://seguro.com>", "https://seguro.com (link para banco.com)"),
        ("<https://exemplo.com/a?chave=segredo>", "(link para exemplo.com)"),
        ("<mailto:ana@x.com|Ana>", "Ana"),
        ("oi\u200b mundo\u0000!\n\n  fim", "oi mundo ! fim"),
    ],
)
def test_texto_legivel_troca_marcacao_por_palavras_e_mostra_so_o_dominio_do_link(bruto, esperado):
    assert texto_legivel(bruto) == esperado


def test_texto_legivel_limita_o_trecho():
    longo = texto_legivel("palavra " * 200)
    assert len(longo) == slack_conector.TAMANHO_DA_MENSAGEM_LIDA and longo.endswith("…")
