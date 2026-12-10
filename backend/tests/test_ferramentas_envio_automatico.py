"""Envio sozinho das automações (`ferramentas/envio_automatico.py`): destino fixo, travas e o que fica na fila."""

import pytest
from ferramentas import automacoes_da_plataforma as encaixe
from ferramentas import catalogo, confirmacoes, envio_automatico, leitura_de_terceiros
from ferramentas.integracoes import envio_de_email
from ferramentas.integracoes.slack.conector import CONECTOR as SLACK
from ferramentas.integracoes.telegram.conector import APELIDO_DO_PROPRIO_CHAT
from ferramentas.integracoes.telegram.conector import CONECTOR as TELEGRAM

from .apoio_ferramentas import (
    FUNCIONARIO_DO_CARGO,
    limpar_estado,
    mundo_do_mock,
    usuario_do_diretorio,
)

EMAIL = "enviar_email"
SLACK_ = "enviar_mensagem_slack"
TELEGRAM_ = "enviar_aviso_telegram"
CRIAR = "criar_automacao"
EXECUCAO = "exec-de-teste"
CONTEXTO = {"execucao_id": EXECUCAO}
DESTINO = "pedro@pessoal.example"
OUTRO_DESTINO = "financeiro@pessoal.example"
RESUMO = {"assunto": "Resumo semanal", "corpo": "Resumo da semana: três chamados abertos e nenhum atraso."}


@pytest.fixture(scope="module")
def engine():
    return mundo_do_mock()


@pytest.fixture(autouse=True)
def estado_limpo(engine):
    limpar_estado()
    yield
    limpar_estado()


@pytest.fixture(autouse=True)
def conectores_simulados(monkeypatch):
    """Slack e Telegram no modo simulado, com os canais e chats que a plataforma libera nos testes."""
    for nome, valor in {
        "SLACK_MODO": "simulado",
        "SLACK_CANAIS": "financeiro:C0123ABCD,plantao:C0456EFGH",
        "TELEGRAM_MODO": "simulado",
        "TELEGRAM_CHATS": "plantao:-1001234567890,coordenacao:987654321",
    }.items():
        monkeypatch.setenv(nome, valor)


@pytest.fixture
def ana(engine):
    return usuario_do_diretorio(engine, FUNCIONARIO_DO_CARGO["atendente_n1"])


@pytest.fixture
def saidas(monkeypatch):
    """Troca o envio de e-mail por uma lista dos endereços que receberam: nada sai de verdade."""
    recebidos = []
    monkeypatch.setattr(envio_de_email, "exigir_pronta", lambda *_, **__: None)
    monkeypatch.setattr(envio_de_email, "conta_exibivel", lambda *_, **__: "plataforma@stonelab.example")
    monkeypatch.setattr(
        envio_de_email, "enviar", lambda rota, id_usuario, para, *_, **__: recebidos.append(para) or "mensagem-1"
    )
    return recebidos


@pytest.fixture
def relogio(monkeypatch):
    agora = [100.0]
    monkeypatch.setattr(leitura_de_terceiros, "agora", lambda: agora[0])
    return agora


def envio_de(ferramenta=EMAIL, destino=DESTINO, **mudancas):
    return envio_automatico.EnvioDaExecucao(destinos={ferramenta: (destino,)}, sozinho=True, **mudancas)


def envio_com(destinos, **mudancas):
    """Um envio com vários destinos: `destinos` é `{ferramenta: (destino, ...)}`."""
    return envio_automatico.EnvioDaExecucao(destinos=destinos, sozinho=True, **mudancas)


def enderecos_na_fila(usuario):
    return {
        campo["valor"]
        for cartao in na_fila(usuario)
        for campo in cartao["campos"]
        if campo["rotulo"] == "Para (endereço digitado)"
    }


def pedir(usuario, ferramenta, argumentos, envio=None):
    """Uma chamada do agente de uma automação: a prévia fica na fila, só o envio sozinho a confirma."""
    with confirmacoes.com_origem(confirmacoes.ORIGEM_AUTOMACAO), envio_automatico.com_envio(envio):
        return catalogo.executar(ferramenta, argumentos, usuario, (ferramenta,), CONTEXTO)


def pedir_email(usuario, envio, endereco=envio_automatico.DESTINATARIO_DA_AUTOMACAO, **texto):
    return pedir(usuario, EMAIL, {"endereco": endereco, **RESUMO, **texto}, envio)


def na_fila(usuario):
    return confirmacoes.confirmacoes_da_execucao(EXECUCAO, usuario)


def canais_do_slack():
    return SLACK.apelidos()


def chats_do_telegram():
    return [chat for chat in TELEGRAM.apelidos() if chat != APELIDO_DO_PROPRIO_CHAT]


# --- o marcador no lugar do endereço ---------------------------------------------------------------
def test_o_marcador_vira_o_endereco_fixado_e_o_modelo_nao_o_ve(ana, saidas):
    previa = pedir_email(ana, envio_de())

    assert previa["status"] == "ok", previa
    assert DESTINO not in str(previa)
    [cartao] = na_fila(ana)
    assert {"rotulo": "Para (endereço digitado)", "valor": DESTINO} in cartao["campos"]


def test_o_marcador_sem_endereco_fixado_e_recusado(ana, saidas):
    resposta = pedir_email(ana, None)

    assert resposta["status"] == "erro" and resposta["tipo_erro"] == "parametro_invalido"
    assert na_fila(ana) == []


def test_endereco_digitado_que_nao_e_o_marcador_segue_como_sempre(ana, saidas):
    previa = pedir_email(ana, None, endereco="outro@pessoal.example")

    assert previa["status"] == "ok"
    assert "outro@pessoal.example" in str(previa)


# --- e-mail: o que sai e o que fica ----------------------------------------------------------------
def test_o_e_mail_sai_sozinho_para_o_endereco_fixado(ana, saidas):
    envio = envio_de()
    pedir_email(ana, envio)

    [feito] = envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana)

    assert feito.saiu and feito.ferramenta == EMAIL
    assert saidas == [DESTINO]
    assert DESTINO not in feito.destino  # a frase da plataforma mostra o endereço mascarado
    assert na_fila(ana) == []


def test_destino_diferente_do_fixado_fica_na_fila(ana, saidas):
    envio = envio_de()
    pedir_email(ana, envio, endereco="outro@pessoal.example")

    assert envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana) == []
    assert saidas == [] and len(na_fila(ana)) == 1


@pytest.mark.parametrize(
    "corpo",
    ["Cliente de CPF 123.456.789-09 está em atraso.", "O lojista M00001 teve três chamados."],
    ids=["dado_mascarado", "codigo_de_lojista"],
)
def test_texto_sensivel_fica_na_fila_mesmo_com_o_destino_certo(ana, saidas, corpo):
    envio = envio_de()
    pedir_email(ana, envio, corpo=corpo)

    assert envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana) == []
    assert saidas == [] and len(na_fila(ana)) == 1


def test_sem_a_opcao_de_enviar_sozinho_a_previa_fica_na_fila(ana, saidas):
    envio = envio_de()
    envio.sozinho = False
    pedir_email(ana, envio)

    assert envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana) == []
    assert saidas == [] and len(na_fila(ana)) == 1


def test_so_um_e_mail_por_destino_sai_sozinho_na_execucao(ana, saidas):
    envio = envio_de()
    pedir_email(ana, envio)
    pedir_email(ana, envio, assunto="Outro resumo")

    feitos = envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana)

    assert len(feitos) == 1 and saidas == [DESTINO]
    assert len(na_fila(ana)) == 1


def test_o_teto_de_e_mails_por_pessoa_continua_valendo(ana, saidas, monkeypatch):
    monkeypatch.setattr("ferramentas.limite_de_envios.POR_JANELA", 0)
    envio = envio_de()

    resposta = pedir_email(ana, envio)  # no teto, a prévia nem chega a existir

    assert resposta["status"] == "erro"
    assert envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana) == []
    assert saidas == []


def test_sem_autorizacao_de_quem_audita_nada_sai(ana, saidas):
    envio = envio_de()
    pedir_email(ana, envio)

    def sem_rastro(_ferramenta):
        raise RuntimeError("auditoria fora do ar")

    assert envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana, antes_de_enviar=sem_rastro) == []
    assert saidas == [] and len(na_fila(ana)) == 1


def test_antes_de_enviar_recebe_a_ferramenta_de_cada_envio(ana, saidas):
    envio = envio_de()
    pedir_email(ana, envio)
    chamadas = []

    envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana, antes_de_enviar=chamadas.append)

    assert chamadas == [EMAIL]


# --- conteúdo de terceiros -------------------------------------------------------------------------
def test_leitura_de_terceiros_na_execucao_segura_o_envio(ana, saidas, relogio):
    envio = envio_de()
    pedir_email(ana, envio)
    relogio[0] = 150.0
    leitura_de_terceiros.registrar_leitura(ana.id_usuario)  # a execução leu uma mensagem do Slack

    assert envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana) == []
    assert saidas == [] and len(na_fila(ana)) == 1


def test_o_dono_pode_liberar_o_envio_mesmo_depois_de_ler_terceiros(ana, saidas, relogio):
    envio = envio_de(liberar_texto_de_terceiros=True)
    pedir_email(ana, envio)
    relogio[0] = 150.0
    leitura_de_terceiros.registrar_leitura(ana.id_usuario)

    [feito] = envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana)

    assert feito.saiu and saidas == [DESTINO]


def test_leitura_de_antes_da_execucao_nao_segura_o_envio(ana, saidas, relogio):
    relogio[0] = 50.0
    leitura_de_terceiros.registrar_leitura(ana.id_usuario)  # outra conversa, antes desta rodada
    relogio[0] = 100.0
    envio = envio_de()
    pedir_email(ana, envio)

    [feito] = envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana)

    assert feito.saiu


# --- Slack e Telegram ------------------------------------------------------------------------------
def test_o_slack_publica_so_no_canal_fixado(ana):
    fixado, outro = canais_do_slack()[:2]
    envio = envio_de(SLACK_, fixado)
    pedir(ana, SLACK_, {"canal": outro, "texto": "Resumo da semana."}, envio)
    pedir(ana, SLACK_, {"canal": fixado, "texto": "Resumo da semana."}, envio)

    [feito] = envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana)

    assert feito.saiu and feito.ferramenta == SLACK_
    [restante] = na_fila(ana)
    assert outro in str(restante["campos"])


def test_o_telegram_avisa_so_no_chat_fixado(ana):
    chat = chats_do_telegram()[0]
    envio = envio_de(TELEGRAM_, chat)
    pedir(ana, TELEGRAM_, {"chat": chat, "texto": "Resumo da semana."}, envio)

    [feito] = envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana)

    assert feito.saiu and feito.ferramenta == TELEGRAM_
    assert na_fila(ana) == []


def test_slack_com_dado_mascarado_fica_na_fila(ana):
    canal = canais_do_slack()[0]
    envio = envio_de(SLACK_, canal)
    pedir(ana, SLACK_, {"canal": canal, "texto": "Cliente de CPF 123.456.789-09 em atraso."}, envio)

    assert envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana) == []
    assert len(na_fila(ana)) == 1


# --- validar o destino -----------------------------------------------------------------------------
def test_o_endereco_sai_sem_espacos_e_o_invalido_e_recusado():
    assert envio_automatico.validar_destino(EMAIL, f"  {DESTINO} ") == DESTINO
    for ruim in ("sem-arroba", "a@b", "", "dois@a.example outro@b.example"):
        with pytest.raises(envio_automatico.DestinoInvalido):
            envio_automatico.validar_destino(EMAIL, ruim)


def test_canal_e_chat_precisam_estar_na_lista_liberada():
    canal = canais_do_slack()[0]
    assert envio_automatico.validar_destino(SLACK_, canal.upper()) == canal
    with pytest.raises(envio_automatico.DestinoInvalido) as erro:
        envio_automatico.validar_destino(SLACK_, "canal-que-nao-existe")
    assert canal in erro.value.mensagem
    with pytest.raises(envio_automatico.DestinoInvalido):
        envio_automatico.validar_destino("abrir_chamado", "qualquer")


def test_o_endereco_so_aparece_inteiro_quando_pedido():
    assert envio_automatico.destino_como_exibir(EMAIL, DESTINO) == "p***@pessoal.example"
    assert envio_automatico.destino_como_exibir(EMAIL, DESTINO, endereco_inteiro=True) == DESTINO


# --- o envio que a conversa decidiu ------------------------------------------------------------------
def test_sem_nada_dito_nao_ha_envio():
    assert envio_automatico.envio_do_pedido(None, None, None) is None
    assert envio_automatico.envio_do_pedido("", " ", "") is None


@pytest.mark.parametrize(
    ("modo", "sozinho", "terceiros"),
    [
        ("fila", False, False),
        ("sozinho", True, False),
        ("sozinho_com_leitura_de_terceiros", True, True),
        (None, False, False),
    ],
)
def test_os_modos_do_envio(modo, sozinho, terceiros):
    envio = envio_automatico.envio_do_pedido(modo, "email", DESTINO)

    assert (envio["sozinho"], envio["liberar_texto_de_terceiros"]) == (sozinho, terceiros)
    assert envio["destinos"] == [{"ferramenta": EMAIL, "destino": DESTINO}]


@pytest.mark.parametrize(
    "pedido",
    [("sozinho", "email", None), ("sozinho", None, DESTINO), ("sozinho", "fax", DESTINO), ("as vezes", "email", DESTINO)],
    ids=["sem_destino", "sem_forma", "forma_desconhecida", "modo_desconhecido"],
)
def test_pedido_de_envio_incompleto_e_recusado_com_mensagem_clara(pedido):
    with pytest.raises(envio_automatico.DestinoInvalido) as erro:
        envio_automatico.envio_do_pedido(*pedido)

    assert erro.value.mensagem


def test_a_frase_do_envio_nao_mostra_o_endereco_inteiro_para_a_lista():
    envio = envio_automatico.envio_do_pedido("sozinho", "email", DESTINO)

    assert envio_automatico.descrever_envio(envio) == "Sozinho, por e-mail para p***@pessoal.example"
    assert DESTINO in envio_automatico.descrever_envio(envio, endereco_inteiro=True)


def test_o_agente_recebe_o_marcador_e_nunca_o_endereco():
    texto = envio_automatico.instrucao_para_o_agente(envio_de())

    assert envio_automatico.DESTINATARIO_DA_AUTOMACAO in texto and DESTINO not in texto
    assert envio_automatico.instrucao_para_o_agente(None) == ""
    assert envio_automatico.instrucao_para_o_agente(envio_automatico.EnvioDaExecucao(destinos={})) == ""


# --- vários destinos na mesma automação --------------------------------------------------------------
def test_cada_e_mail_fixado_tem_o_seu_marcador_numerado(ana, saidas):
    envio = envio_com({EMAIL: (DESTINO, OUTRO_DESTINO)})

    primeiro = pedir_email(ana, envio, endereco=envio_automatico.marcador_do_email(1))
    segundo = pedir_email(ana, envio, endereco=envio_automatico.marcador_do_email(2), assunto="Resumo do financeiro")

    assert primeiro["status"] == segundo["status"] == "ok"
    assert DESTINO not in str(primeiro) + str(segundo) and OUTRO_DESTINO not in str(primeiro) + str(segundo)
    assert enderecos_na_fila(ana) == {DESTINO, OUTRO_DESTINO}


def test_marcador_sem_numero_com_varios_e_mails_ou_fora_da_lista_e_recusado(ana, saidas):
    envio = envio_com({EMAIL: (DESTINO, OUTRO_DESTINO)})
    marcadores = (
        envio_automatico.DESTINATARIO_DA_AUTOMACAO,
        envio_automatico.marcador_do_email(3),
        envio_automatico.marcador_do_email(0),
    )

    for marcador in marcadores:
        resposta = pedir_email(ana, envio, endereco=marcador)
        assert resposta["status"] == "erro" and resposta["tipo_erro"] == "parametro_invalido", marcador

    assert na_fila(ana) == []


def test_marcador_numerado_sem_e_mail_fixado_e_recusado(ana, saidas):
    resposta = pedir_email(ana, envio_com({SLACK_: (canais_do_slack()[0],)}), endereco=envio_automatico.marcador_do_email(1))

    assert resposta["status"] == "erro" and resposta["tipo_erro"] == "parametro_invalido"


def test_sai_uma_mensagem_para_cada_destino_fixado_de_ferramentas_diferentes(ana, saidas):
    canal = canais_do_slack()[0]
    envio = envio_com({EMAIL: (DESTINO, OUTRO_DESTINO), SLACK_: (canal,)})
    pedir_email(ana, envio, endereco=envio_automatico.marcador_do_email(1))
    pedir_email(ana, envio, endereco=envio_automatico.marcador_do_email(2), assunto="Resumo do financeiro")
    pedir(ana, SLACK_, {"canal": canal, "texto": "Resumo da semana."}, envio)

    feitos = envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana)

    assert [feito.ferramenta for feito in feitos] == [EMAIL, EMAIL, SLACK_]
    assert all(feito.saiu for feito in feitos)
    assert sorted(saidas) == sorted([DESTINO, OUTRO_DESTINO])
    assert na_fila(ana) == []


def test_sai_uma_mensagem_para_cada_canal_do_mesmo_conector(ana):
    financeiro, plantao = canais_do_slack()[:2]
    envio = envio_com({SLACK_: (financeiro, plantao)})
    for canal in (financeiro, plantao):
        pedir(ana, SLACK_, {"canal": canal, "texto": "Resumo da semana."}, envio)

    feitos = envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana)

    assert len(feitos) == 2 and all(feito.saiu for feito in feitos)
    assert na_fila(ana) == []


def test_dois_avisos_para_o_mesmo_canal_mandam_so_o_primeiro(ana):
    canal = canais_do_slack()[0]
    envio = envio_com({SLACK_: (canal, canais_do_slack()[1])})
    pedir(ana, SLACK_, {"canal": canal, "texto": "Resumo da semana."}, envio)
    pedir(ana, SLACK_, {"canal": canal, "texto": "Resumo da semana, outra vez."}, envio)

    feitos = envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana)

    assert len(feitos) == 1
    assert len(na_fila(ana)) == 1


def test_destino_com_dado_sensivel_fica_na_fila_e_o_outro_sai(ana, saidas):
    envio = envio_com({EMAIL: (DESTINO, OUTRO_DESTINO)})
    pedir_email(ana, envio, endereco=envio_automatico.marcador_do_email(1), corpo="Cliente de CPF 123.456.789-09 em atraso.")
    pedir_email(ana, envio, endereco=envio_automatico.marcador_do_email(2))

    feitos = envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana)

    assert [feito.saiu for feito in feitos] == [True]
    assert saidas == [OUTRO_DESTINO]
    assert enderecos_na_fila(ana) == {DESTINO}


def test_destino_fora_dos_fixados_fica_na_fila_mesmo_com_varios_fixados(ana, saidas):
    envio = envio_com({EMAIL: (DESTINO, OUTRO_DESTINO)})
    pedir_email(ana, envio, endereco="intruso@pessoal.example")

    assert envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana) == []
    assert saidas == [] and enderecos_na_fila(ana) == {"intruso@pessoal.example"}


def test_a_auditoria_vem_antes_de_cada_um_dos_envios(ana, saidas):
    envio = envio_com({EMAIL: (DESTINO, OUTRO_DESTINO)})
    pedir_email(ana, envio, endereco=envio_automatico.marcador_do_email(1))
    pedir_email(ana, envio, endereco=envio_automatico.marcador_do_email(2), assunto="Resumo do financeiro")
    chamadas = []

    envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana, antes_de_enviar=chamadas.append)

    assert chamadas == [EMAIL, EMAIL] and len(saidas) == 2


def test_sem_rastro_no_primeiro_envio_nenhum_dos_outros_sai(ana, saidas):
    envio = envio_com({EMAIL: (DESTINO, OUTRO_DESTINO)})
    pedir_email(ana, envio, endereco=envio_automatico.marcador_do_email(1))
    pedir_email(ana, envio, endereco=envio_automatico.marcador_do_email(2), assunto="Resumo do financeiro")

    def sem_rastro(_ferramenta):
        raise RuntimeError("auditoria fora do ar")

    assert envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana, antes_de_enviar=sem_rastro) == []
    assert saidas == [] and len(na_fila(ana)) == 2


def test_a_leitura_de_terceiros_segura_todos_os_destinos(ana, saidas, relogio):
    envio = envio_com({EMAIL: (DESTINO, OUTRO_DESTINO)})
    pedir_email(ana, envio, endereco=envio_automatico.marcador_do_email(1))
    pedir_email(ana, envio, endereco=envio_automatico.marcador_do_email(2), assunto="Resumo do financeiro")
    relogio[0] = 150.0
    leitura_de_terceiros.registrar_leitura(ana.id_usuario)

    assert envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana) == []
    assert saidas == [] and len(na_fila(ana)) == 2


def test_o_teto_de_e_mails_por_pessoa_vale_para_a_soma_dos_destinos(ana, saidas, monkeypatch):
    monkeypatch.setattr("ferramentas.limite_de_envios.POR_JANELA", 1)
    envio = envio_com({EMAIL: (DESTINO, OUTRO_DESTINO)})

    primeiro = pedir_email(ana, envio, endereco=envio_automatico.marcador_do_email(1))
    envio_automatico.enviar_sozinhas(envio, EXECUCAO, ana)
    segundo = pedir_email(ana, envio, endereco=envio_automatico.marcador_do_email(2), assunto="Resumo do financeiro")

    assert primeiro["status"] == "ok" and segundo["status"] == "erro"
    assert saidas == [DESTINO]


def test_destinos_em_texto_puro_sao_recusados():
    with pytest.raises(TypeError):
        envio_automatico.EnvioDaExecucao(destinos={EMAIL: DESTINO})


# --- vários destinos no pedido do chat ---------------------------------------------------------------
def test_a_lista_de_destinos_do_pedido_aceita_formas_diferentes_e_a_mesma_forma_mais_de_uma_vez():
    canal = canais_do_slack()[0]

    envio = envio_automatico.envio_do_pedido("sozinho", None, None, f"email:{DESTINO}; email:{OUTRO_DESTINO}; slack:{canal}")

    assert envio["sozinho"] is True
    assert envio["destinos"] == [
        {"ferramenta": EMAIL, "destino": DESTINO},
        {"ferramenta": EMAIL, "destino": OUTRO_DESTINO},
        {"ferramenta": SLACK_, "destino": canal},
    ]
    assert envio_automatico.agrupar_destinos(envio["destinos"]) == {EMAIL: (DESTINO, OUTRO_DESTINO), SLACK_: (canal,)}


def test_o_par_enviar_por_e_enviar_para_soma_com_a_lista():
    envio = envio_automatico.envio_do_pedido("fila", "email", OUTRO_DESTINO, f"email:{DESTINO}")

    assert [item["destino"] for item in envio["destinos"]] == [DESTINO, OUTRO_DESTINO]


@pytest.mark.parametrize(
    "destinos",
    [f"email:{DESTINO}; email:{DESTINO.upper()}", f"email:{DESTINO};\nemail: {DESTINO}"],
    ids=["maiuscula", "quebra_de_linha"],
)
def test_destino_repetido_na_lista_e_recusado(destinos):
    with pytest.raises(envio_automatico.DestinoInvalido) as erro:
        envio_automatico.envio_do_pedido("sozinho", None, None, destinos)

    assert erro.value.mensagem == envio_automatico.MENSAGEM_DESTINO_REPETIDO


def test_o_limite_de_destinos_vale_e_o_de_dez_passa():
    dez = "; ".join(f"email:pessoa{n}@pessoal.example" for n in range(envio_automatico.LIMITE_DE_DESTINOS))

    assert len(envio_automatico.envio_do_pedido("fila", None, None, dez)["destinos"]) == envio_automatico.LIMITE_DE_DESTINOS
    with pytest.raises(envio_automatico.DestinoInvalido) as erro:
        envio_automatico.envio_do_pedido("fila", None, None, f"{dez}; email:pessoa99@pessoal.example")
    assert erro.value.mensagem == envio_automatico.MENSAGEM_DESTINOS_DEMAIS


@pytest.mark.parametrize("destinos", [DESTINO, "fax:123", "email:", "email:sem-arroba"], ids=["sem_forma", "forma_desconhecida", "vazio", "invalido"])
def test_item_mal_escrito_na_lista_e_recusado(destinos):
    with pytest.raises(envio_automatico.DestinoInvalido):
        envio_automatico.envio_do_pedido("sozinho", None, None, destinos)


def test_a_frase_do_envio_com_varios_destinos():
    envio = envio_automatico.envio_do_pedido("sozinho", None, None, f"email:{DESTINO}; email:{OUTRO_DESTINO}")

    assert envio_automatico.descrever_envio(envio) == (
        "Sozinho, por e-mail para p***@pessoal.example e por e-mail para f***@pessoal.example"
    )
    assert DESTINO in envio_automatico.descrever_envio(envio, endereco_inteiro=True)


def test_com_varios_destinos_o_agente_recebe_os_marcadores_e_nunca_os_enderecos():
    financeiro, plantao = canais_do_slack()[:2]
    texto = envio_automatico.instrucao_para_o_agente(
        envio_com({EMAIL: (DESTINO, OUTRO_DESTINO), SLACK_: (financeiro, plantao)})
    )

    assert envio_automatico.marcador_do_email(1) in texto and envio_automatico.marcador_do_email(2) in texto
    assert DESTINO not in texto and OUTRO_DESTINO not in texto
    assert financeiro in texto and plantao in texto
    assert "6 últimos" in texto  # 2 fichas de ferramenta + 4 usos, um por destino


# --- criar_automacao com envio -----------------------------------------------------------------------
@pytest.fixture
def criacoes():
    anotadas = []
    entendido = {
        "nome": "Resumo semanal",
        "agente_nome": "Assistente Geral",
        "frequencia": "semanal",
        "dias_semana": [0],
        "hora": "09:00",
        "agenda_texto": "Toda segunda às 09:00",
        "deducoes": [],
    }
    encaixe.ligar(lambda *_: dict(entendido), lambda *argumentos: anotadas.append(argumentos) or {"id": "au_1", "agenda_texto": "x"})
    return anotadas


def test_a_previa_da_criacao_mostra_o_envio_e_o_modelo_nao_recebe_o_endereco(ana, criacoes):
    argumentos = {
        "pedido": "Resuma os chamados da semana.",
        "quando": "toda segunda às 9h",
        "envio": "sozinho",
        "enviar_por": "email",
        "enviar_para": DESTINO,
    }
    contexto = {"execucao_id": EXECUCAO, "agente_id": "ag-geral"}

    previa = catalogo.executar(CRIAR, argumentos, ana, (CRIAR,), contexto)

    assert previa["status"] == "ok", previa
    assert DESTINO not in str(previa)
    [cartao] = na_fila(ana)
    assert {"rotulo": "Envio", "valor": f"Sozinho, por e-mail para {DESTINO}"} in cartao["campos"]


def test_confirmar_cria_a_automacao_com_o_envio_decidido(ana, criacoes):
    argumentos = {"pedido": "Resuma os chamados.", "quando": "toda segunda às 9h", "enviar_por": "email", "enviar_para": DESTINO}
    catalogo.executar(CRIAR, argumentos, ana, (CRIAR,), {"execucao_id": EXECUCAO, "agente_id": "ag-geral"})
    [cartao] = na_fila(ana)

    resultado = confirmacoes.confirmar(cartao["id"], ana)

    assert resultado["status"] == "ok", resultado
    [(_pessoa, _agente, dados)] = criacoes
    assert dados["envio"] == {
        "sozinho": False,
        "liberar_texto_de_terceiros": False,
        "destinos": [{"ferramenta": EMAIL, "destino": DESTINO}],
    }


def test_a_criacao_aceita_varios_destinos_e_o_modelo_nao_recebe_nenhum_endereco(ana, criacoes):
    argumentos = {
        "pedido": "Resuma os chamados da semana.",
        "quando": "daqui a 3 minutos",
        "envio": "sozinho",
        "destinos": f"email:{DESTINO}; email:{OUTRO_DESTINO}; slack:plantao",
    }

    previa = catalogo.executar(CRIAR, argumentos, ana, (CRIAR,), {"execucao_id": EXECUCAO, "agente_id": "ag-geral"})

    assert previa["status"] == "ok", previa
    assert DESTINO not in str(previa) and OUTRO_DESTINO not in str(previa)
    [cartao] = na_fila(ana)
    [envio] = [campo["valor"] for campo in cartao["campos"] if campo["rotulo"] == "Envio"]
    assert DESTINO in envio and OUTRO_DESTINO in envio and "Slack" in envio  # o cartão mostra tudo para o dono conferir
    assert confirmacoes.confirmar(cartao["id"], ana)["status"] == "ok"
    [(_pessoa, _agente, dados)] = criacoes
    assert [item["destino"] for item in dados["envio"]["destinos"]] == [DESTINO, OUTRO_DESTINO, "plantao"]
    assert dados["envio"]["sozinho"] is True


def test_destino_repetido_na_criacao_e_parametro_invalido(ana, criacoes):
    argumentos = {"pedido": "Resuma os chamados.", "quando": "toda segunda às 9h", "destinos": f"email:{DESTINO}; email:{DESTINO}"}

    resposta = catalogo.executar(CRIAR, argumentos, ana, (CRIAR,), {"execucao_id": EXECUCAO, "agente_id": "ag-geral"})

    assert resposta["status"] == "erro" and resposta["tipo_erro"] == "parametro_invalido"
    assert na_fila(ana) == []


def test_envio_incompleto_na_criacao_e_parametro_invalido(ana, criacoes):
    argumentos = {"pedido": "Resuma os chamados.", "quando": "toda segunda às 9h", "envio": "sozinho"}

    resposta = catalogo.executar(CRIAR, argumentos, ana, (CRIAR,), {"execucao_id": EXECUCAO, "agente_id": "ag-geral"})

    assert resposta["status"] == "erro" and resposta["tipo_erro"] == "parametro_invalido"
    assert na_fila(ana) == []
