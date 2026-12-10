"""Envio das automações: o destino fixado pelo dono, o envio sozinho da rodada da agenda e a fila "Aguardando você".

O modelo segue um roteiro; o catálogo, a governança e o mock rodam de verdade. O e-mail é trocado por uma lista dos
endereços que receberam: nada sai de verdade."""

import json

import pytest
from ferramentas import envio_automatico
from ferramentas.integracoes import envio_de_email
from sqlalchemy import select

from app import automacoes, models
from app.db import SessaoLocal

from .apoio_automacoes import (
    ATENDENTE,
    AUDITOR,
    automacao_no_banco,
    cabecalho,
    corpo_da_automacao,
    inserir_automacao,
    rodar,
)
from .test_automacoes_rotas import criar, pendencias, rodar_agora, ver

DESTINO = "pedro@pessoal.example"
OUTRO_DESTINO = "financeiro@pessoal.example"
ENVIO_SOZINHO = {"sozinho": True, "liberar_texto_de_terceiros": False, "destinos": [{"ferramenta": "enviar_email", "destino": DESTINO}]}
ENVIO_NA_FILA = {**ENVIO_SOZINHO, "sozinho": False}
DOIS_EMAILS = [
    {"ferramenta": "enviar_email", "destino": DESTINO},
    {"ferramenta": "enviar_email", "destino": OUTRO_DESTINO},
]
ENVIO_COM_DOIS_EMAILS = {**ENVIO_SOZINHO, "destinos": DOIS_EMAILS}
MARCADOR = envio_automatico.DESTINATARIO_DA_AUTOMACAO


@pytest.fixture
def saidas(monkeypatch):
    recebidos = []
    monkeypatch.setattr(envio_de_email, "exigir_pronta", lambda *_, **__: None)
    monkeypatch.setattr(envio_de_email, "conta_exibivel", lambda *_, **__: "plataforma@stonelab.example")
    monkeypatch.setattr(
        envio_de_email, "enviar", lambda rota, id_usuario, para, *_, **__: recebidos.append(para) or "mensagem-1"
    )
    return recebidos


def roteiro_resumo_por_email(corpo="Resumo da semana: três chamados abertos e nenhum atraso."):
    argumentos = json.dumps({"endereco": MARCADOR, "assunto": "Resumo semanal", "corpo": corpo})
    return (
        "PENSAMENTO: ver áreas.\nLER: ",
        "PENSAMENTO: comunicação.\nLER: comunicacao",
        "PENSAMENTO: ler a ficha.\nLER: comunicacao/enviar_email",
        f"PENSAMENTO: montar o e-mail.\nUSAR: enviar_email | {argumentos}",
        "PENSAMENTO: avisar.\nFINAL: O resumo foi preparado para o envio.",
    )


def roteiro_resumo_para_dois_emails():
    def email(marcador, assunto):
        argumentos = json.dumps({"endereco": marcador, "assunto": assunto, "corpo": "Resumo da semana: três chamados abertos."})
        return f"PENSAMENTO: montar o e-mail.\nUSAR: enviar_email | {argumentos}"

    return (
        "PENSAMENTO: ver áreas.\nLER: ",
        "PENSAMENTO: comunicação.\nLER: comunicacao",
        "PENSAMENTO: ler a ficha.\nLER: comunicacao/enviar_email",
        email(envio_automatico.marcador_do_email(1), "Resumo semanal"),
        email(envio_automatico.marcador_do_email(2), "Resumo para o financeiro"),
        "PENSAMENTO: avisar.\nFINAL: Os resumos foram preparados para o envio.",
    )


def automacao_com_envio(envio, **campos):
    return inserir_automacao(agente_id="ag-geral", envio=envio, **campos)


def textos_da_conversa(execucao):
    with SessaoLocal() as sessao:
        mensagens = sessao.scalars(
            select(models.Mensagem).where(models.Mensagem.conversa_id == execucao.conversa_id).order_by(models.Mensagem.ordem)
        )
        return [(m.autor, m.tipo, m.texto) for m in mensagens]


def eventos(acao):
    with SessaoLocal() as sessao:
        return list(sessao.scalars(select(models.Auditoria).where(models.Auditoria.acao == acao)))


# ---------------------------------------------------------------- a rodada da agenda
def test_rodada_da_agenda_envia_sozinha_para_o_destino_fixado(banco, modelo_roteirizado, saidas):
    automacao_id = automacao_com_envio(ENVIO_SOZINHO)
    modelo_roteirizado.roteiro(*roteiro_resumo_por_email())

    execucao = rodar(modelo_roteirizado, automacao_id, automacoes.ORIGEM_AGENDA)

    assert execucao.situacao == automacoes.CONCLUIDA
    assert saidas == [DESTINO]
    _, resposta = textos_da_conversa(execucao)
    assert "Enviado sozinho (e-mail para p***@pessoal.example)" in resposta[2]
    assert DESTINO not in resposta[2]
    with SessaoLocal() as sessao:
        assert automacoes.pendencias_do_dono(sessao, ATENDENTE, None) == []
    [evento] = eventos(automacoes.ACAO_ENVIO_SOZINHO)
    assert (evento.id_usuario, evento.alvo) == (ATENDENTE, automacao_id)


def test_rodada_da_agenda_envia_um_e_mail_para_cada_destino_fixado(banco, modelo_roteirizado, saidas):
    automacao_id = automacao_com_envio(ENVIO_COM_DOIS_EMAILS)
    modelo_roteirizado.roteiro(*roteiro_resumo_para_dois_emails())

    execucao = rodar(modelo_roteirizado, automacao_id, automacoes.ORIGEM_AGENDA)

    assert execucao.situacao == automacoes.CONCLUIDA
    assert sorted(saidas) == sorted([DESTINO, OUTRO_DESTINO])
    _, resposta = textos_da_conversa(execucao)
    assert resposta[2].count("Enviado sozinho") == 2
    assert DESTINO not in resposta[2] and OUTRO_DESTINO not in resposta[2]
    assert len(eventos(automacoes.ACAO_ENVIO_SOZINHO)) == 2  # a auditoria grava um evento por envio
    tudo_que_o_modelo_viu = json.dumps(modelo_roteirizado.chamadas, ensure_ascii=False)
    assert envio_automatico.marcador_do_email(2) in tudo_que_o_modelo_viu
    assert DESTINO not in tudo_que_o_modelo_viu and OUTRO_DESTINO not in tudo_que_o_modelo_viu


def test_o_modelo_recebe_o_marcador_e_nunca_o_endereco(banco, modelo_roteirizado, saidas):
    automacao_id = automacao_com_envio(ENVIO_SOZINHO)
    modelo_roteirizado.roteiro(*roteiro_resumo_por_email())

    rodar(modelo_roteirizado, automacao_id, automacoes.ORIGEM_AGENDA)

    tudo_que_o_modelo_viu = json.dumps(modelo_roteirizado.chamadas, ensure_ascii=False)
    assert MARCADOR in tudo_que_o_modelo_viu
    assert DESTINO not in tudo_que_o_modelo_viu


def test_rodar_agora_deixa_a_previa_na_fila_mesmo_com_envio_sozinho(ambiente, saidas):
    automacao = criar(ambiente, agente_id="ag-geral", envio=ENVIO_SOZINHO)
    ambiente.modelo.roteiro(*roteiro_resumo_por_email())

    assert rodar_agora(ambiente, automacao["id"]).status_code == 202

    assert saidas == []
    [item] = pendencias(ambiente)["itens"]
    assert item["tipo"] == "confirmacao"
    assert {"rotulo": "Para (endereço digitado)", "valor": DESTINO} in item["confirmacao"]["campos"]


def test_envio_na_fila_nunca_sai_sozinho_na_agenda(banco, modelo_roteirizado, saidas):
    automacao_id = automacao_com_envio(ENVIO_NA_FILA)
    modelo_roteirizado.roteiro(*roteiro_resumo_por_email())

    execucao = rodar(modelo_roteirizado, automacao_id, automacoes.ORIGEM_AGENDA)

    assert execucao.situacao == automacoes.AGUARDANDO_VOCE
    assert saidas == []


def test_texto_com_codigo_de_lojista_fica_na_fila_na_agenda(banco, modelo_roteirizado, saidas):
    automacao_id = automacao_com_envio(ENVIO_SOZINHO)
    modelo_roteirizado.roteiro(*roteiro_resumo_por_email(corpo="O lojista M00001 teve três chamados."))

    execucao = rodar(modelo_roteirizado, automacao_id, automacoes.ORIGEM_AGENDA)

    assert execucao.situacao == automacoes.AGUARDANDO_VOCE
    assert saidas == []
    assert eventos(automacoes.ACAO_ENVIO_SOZINHO) == []


def test_sem_envio_fixado_o_marcador_e_recusado_e_nada_chega_a_fila(banco, modelo_roteirizado, saidas):
    automacao_id = inserir_automacao(agente_id="ag-geral")
    modelo_roteirizado.roteiro(*roteiro_resumo_por_email())

    execucao = rodar(modelo_roteirizado, automacao_id, automacoes.ORIGEM_AGENDA)

    assert saidas == []
    with SessaoLocal() as sessao:
        assert automacoes.pendencias_do_dono(sessao, ATENDENTE, None) == []
    assert execucao.situacao != automacoes.AGUARDANDO_VOCE


# ---------------------------------------------------------------- a fila decide a prévia
def test_o_dono_envia_a_previa_pela_propria_fila(ambiente, saidas):
    automacao = criar(ambiente, agente_id="ag-geral", envio=ENVIO_NA_FILA)
    ambiente.modelo.roteiro(*roteiro_resumo_por_email())
    rodar_agora(ambiente, automacao["id"])
    [item] = pendencias(ambiente)["itens"]
    cartao = item["confirmacao"]

    resposta = ambiente.cliente.post(
        f"/conversas/{item['conversa_id']}/confirmacoes/{cartao['id']}",
        json={"aprovar": True, "destinatario_conferido": True},
        headers=cabecalho(ambiente),
    )

    assert resposta.status_code == 200, resposta.text
    assert saidas == [DESTINO]
    assert pendencias(ambiente)["total"] == 0


# ---------------------------------------------------------------- as rotas
@pytest.fixture
def conectores(monkeypatch):
    for nome, valor in {
        "SLACK_MODO": "simulado",
        "SLACK_CANAIS": "financeiro:C0123ABCD,plantao:C0456EFGH",
        "TELEGRAM_MODO": "simulado",
        "TELEGRAM_CHATS": "plantao:-1001234567890",
    }.items():
        monkeypatch.setenv(nome, valor)


def destinos(ambiente):
    resposta = ambiente.cliente.get("/automacoes/destinos", headers=cabecalho(ambiente))
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def test_a_rota_de_destinos_lista_so_o_que_a_plataforma_libera(ambiente, conectores):
    liberados = destinos(ambiente)

    assert {item["destino"] for item in liberados["enviar_mensagem_slack"]} == {"financeiro", "plantao"}
    assert {item["destino"] for item in liberados["enviar_aviso_telegram"]} == {"plantao", "eu"}
    assert all(item["rotulo"] for ferramenta in ("enviar_mensagem_slack", "enviar_aviso_telegram") for item in liberados[ferramenta])
    assert "C0123ABCD" not in json.dumps(liberados) and "-1001234567890" not in json.dumps(liberados)


def test_a_prontidao_diz_o_que_ainda_nao_esta_ligado(ambiente, conectores, monkeypatch):
    monkeypatch.setattr(envio_de_email, "pronta", lambda *_, **__: False)
    monkeypatch.setattr(envio_automatico.SLACK, "conta_ligada", lambda *_, **__: False)

    prontidao = destinos(ambiente)["prontidao"]

    assert prontidao["enviar_email"] == {"pronto": False, "forma": envio_de_email.ROTULOS[envio_de_email.ROTA_PADRAO]}
    assert prontidao["enviar_mensagem_slack"] == {"pronto": False}
    assert prontidao["enviar_aviso_telegram"] == {"pronto": True}


def test_a_instrucao_do_agente_leva_o_caminho_da_ficha_e_o_aviso_de_passos():
    envio = envio_automatico.EnvioDaExecucao(
        destinos={"enviar_email": (MARCADOR,)}, sozinho=False, liberar_texto_de_terceiros=False, inicio=0
    )

    texto = envio_automatico.instrucao_para_o_agente(envio)

    assert "comunicacao/enviar_email" in texto and "dois últimos" in texto and DESTINO not in texto


def test_o_proprio_chat_so_aparece_para_quem_vinculou_o_telegram(ambiente, conectores, monkeypatch):
    monkeypatch.setattr(envio_automatico.TELEGRAM, "vinculado", lambda *_, **__: False)

    assert {item["destino"] for item in destinos(ambiente)["enviar_aviso_telegram"]} == {"plantao"}


def test_a_api_devolve_o_canal_escolhido_para_o_formulario_marcar(ambiente, conectores):
    envio = {"sozinho": False, "liberar_texto_de_terceiros": False, "destinos": [{"ferramenta": "enviar_mensagem_slack", "destino": "plantao"}]}

    automacao = criar(ambiente, envio=envio)

    assert automacao["envio"]["destinos"] == [
        {"ferramenta": "enviar_mensagem_slack", "destino_exibido": "#plantao", "destino": "plantao"}
    ]


def test_a_automacao_aceita_varios_destinos_da_mesma_forma_e_de_formas_diferentes(ambiente, conectores):
    envio = {
        "sozinho": False,
        "liberar_texto_de_terceiros": False,
        "destinos": [
            *DOIS_EMAILS,
            {"ferramenta": "enviar_mensagem_slack", "destino": "plantao"},
            {"ferramenta": "enviar_mensagem_slack", "destino": "financeiro"},
        ],
    }

    automacao = criar(ambiente, envio=envio)

    saida = automacao["envio"]["destinos"]
    assert [item["destino_exibido"] for item in saida[:2]] == ["p***@pessoal.example", "f***@pessoal.example"]
    assert [item.get("destino") for item in saida] == [None, None, "plantao", "financeiro"]  # e-mail nunca sai inteiro
    assert DESTINO not in json.dumps(ver(ambiente, automacao["id"])) and OUTRO_DESTINO not in json.dumps(automacao)
    guardados = automacao_no_banco(automacao["id"]).envio["destinos"]
    assert [item["destino"] for item in guardados] == [DESTINO, OUTRO_DESTINO, "plantao", "financeiro"]


def test_editar_mantendo_so_o_segundo_e_mail_pela_posicao(ambiente):
    automacao = criar(ambiente, envio={**ENVIO_COM_DOIS_EMAILS, "sozinho": False})

    resposta = ambiente.cliente.patch(
        f"/automacoes/{automacao['id']}",
        json={"envio": {"sozinho": False, "destinos": [{"ferramenta": "enviar_email", "manter": 1}]}},
        headers=cabecalho(ambiente),
    )

    assert resposta.status_code == 200, resposta.text
    assert [item["destino"] for item in automacao_no_banco(automacao["id"]).envio["destinos"]] == [OUTRO_DESTINO]


@pytest.mark.parametrize(
    "destinos",
    [
        [{"ferramenta": "enviar_email"}],
        [{"ferramenta": "enviar_email", "manter": 5}],
        [{"ferramenta": "enviar_mensagem_slack", "manter": 0}],
    ],
    ids=["sem_posicao_com_dois_guardados", "posicao_inexistente", "posicao_de_outra_ferramenta"],
)
def test_destino_sem_valor_so_mantem_o_que_a_automacao_realmente_tem(ambiente, destinos):
    automacao = criar(ambiente, envio={**ENVIO_COM_DOIS_EMAILS, "sozinho": False})

    resposta = ambiente.cliente.patch(
        f"/automacoes/{automacao['id']}",
        json={"envio": {"sozinho": False, "destinos": destinos}},
        headers=cabecalho(ambiente),
    )

    assert resposta.status_code == 422, resposta.text
    assert len(automacao_no_banco(automacao["id"]).envio["destinos"]) == 2


def test_a_api_nunca_devolve_o_endereco_inteiro(ambiente):
    automacao = criar(ambiente, envio=ENVIO_SOZINHO)

    assert automacao["envio"] == {
        "sozinho": True,
        "liberar_texto_de_terceiros": False,
        "resumo": "Sozinho, por e-mail para p***@pessoal.example",
        "destinos": [{"ferramenta": "enviar_email", "destino_exibido": "p***@pessoal.example"}],
    }
    assert DESTINO not in json.dumps(ver(ambiente, automacao["id"]))
    assert automacao_no_banco(automacao["id"]).envio["destinos"][0]["destino"] == DESTINO


def test_editar_o_envio_sem_reenviar_o_endereco_mantem_o_que_esta_guardado(ambiente):
    automacao = criar(ambiente, envio=ENVIO_NA_FILA)

    resposta = ambiente.cliente.patch(
        f"/automacoes/{automacao['id']}",
        json={"envio": {"sozinho": True, "destinos": [{"ferramenta": "enviar_email"}]}},
        headers=cabecalho(ambiente),
    )

    assert resposta.status_code == 200, resposta.text
    guardado = automacao_no_banco(automacao["id"]).envio
    assert guardado["sozinho"] is True and guardado["destinos"][0]["destino"] == DESTINO


def test_o_envio_pode_ser_apagado_na_edicao(ambiente):
    automacao = criar(ambiente, envio=ENVIO_SOZINHO)

    resposta = ambiente.cliente.patch(
        f"/automacoes/{automacao['id']}", json={"envio": None}, headers=cabecalho(ambiente)
    )

    assert resposta.status_code == 200 and resposta.json()["envio"] is None
    assert automacao_no_banco(automacao["id"]).envio is None


@pytest.mark.parametrize(
    "envio",
    [
        {"sozinho": True, "destinos": []},
        {"sozinho": False, "destinos": [{"ferramenta": "enviar_email", "destino": "sem-arroba"}]},
        {"sozinho": False, "destinos": [{"ferramenta": "enviar_mensagem_slack", "destino": "canal-que-nao-existe"}]},
        {"sozinho": False, "destinos": [{"ferramenta": "abrir_chamado", "destino": "qualquer"}]},
        {"sozinho": False, "destinos": [{"ferramenta": "enviar_email"}]},
        {
            "sozinho": False,
            "destinos": [
                {"ferramenta": "enviar_email", "destino": DESTINO},
                {"ferramenta": "enviar_email", "destino": DESTINO.upper()},
            ],
        },
        {
            "sozinho": False,
            "destinos": [
                {"ferramenta": "enviar_email", "destino": f"pessoa{numero}@pessoal.example"}
                for numero in range(envio_automatico.LIMITE_DE_DESTINOS + 1)
            ],
        },
    ],
    ids=["sozinho_sem_destino", "email_invalido", "canal_fora_da_lista", "ferramenta_que_nao_envia", "sem_endereco", "repetido", "mais_que_o_limite"],
)
def test_envio_invalido_na_criacao_e_recusado_sem_criar(ambiente, envio):
    resposta = ambiente.cliente.post(
        "/automacoes", json={**corpo_da_automacao(), "envio": envio}, headers=cabecalho(ambiente)
    )

    assert resposta.status_code == 422, resposta.text
    assert ambiente.cliente.get("/automacoes", headers=cabecalho(ambiente)).json() == []


def test_perfil_sem_ferramentas_nao_configura_envio(ambiente):
    resposta = ambiente.cliente.post(
        "/automacoes", json={**corpo_da_automacao(), "envio": ENVIO_SOZINHO}, headers=cabecalho(ambiente, AUDITOR)
    )

    assert resposta.status_code == 403

