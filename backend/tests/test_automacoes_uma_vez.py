"""A automação de execução única (`uma_vez`): roda uma vez no dia e hora marcados e depois se encerra.

Agenda, validação e rotas; o agendador (rodar, rodar atrasada, perder o prazo); o interpretador de frases ("amanhã às 9h",
"daqui a 2 horas") e o pedido pelo chat. O que vale para toda automação está nos outros arquivos `test_automacoes_*`.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app import agenda, automacoes, interpretar_automacao, models
from app.agendador import Agendador
from app.db import SessaoLocal

from .apoio_automacoes import (
    PoolNaHora,
    agendador_de_teste,
    automacao_no_banco,
    cabecalho,
    corpo_da_automacao,
    final,
    inserir_automacao,
)
from .test_automacoes_agendador import execucoes_de
from .test_automacoes_chat import ATENDENTE, decidir, pedir, roteiro_criar_automacao

TERCA_AO_MEIO_DIA = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)  # 12:00 em Brasília, terça-feira 8/12/2026
AMANHA = date(2026, 12, 9)


def corpo_unico(dias_a_frente=3, hora="14:30", **mudancas):
    """O corpo de `POST /automacoes` para uma execução única daqui a `dias_a_frente` dias (sempre à frente)."""
    dia = agenda.hoje_em_brasilia() + timedelta(days=dias_a_frente)
    return corpo_da_automacao(frequencia="uma_vez", dias_semana=[], hora=hora, data=dia.isoformat(), **mudancas)


def unica_no_banco(proxima, **campos):
    return inserir_automacao(
        frequencia="uma_vez", hora="09:00", data_unica=date(2026, 12, 8), proxima_execucao=proxima, **campos
    )


# ---------------------------------------------------------------- agenda
def test_a_proxima_execucao_da_unica_e_o_proprio_instante_marcado():
    marcada = agenda.proxima_execucao("uma_vez", [], "14:30", TERCA_AO_MEIO_DIA, date(2026, 12, 15))

    assert marcada == datetime(2026, 12, 15, 17, 30, tzinfo=UTC)  # 14:30 em Brasília


def test_a_unica_sem_data_ou_com_data_invalida_e_recusada():
    for data in (None, "", "15/12/2026", "2026-13-40", 20261215):
        with pytest.raises(ValueError, match="AAAA-MM-DD"):
            agenda.validar_data("uma_vez", data)


def test_nas_outras_frequencias_a_data_nao_conta():
    assert agenda.validar_data("diaria", "2026-12-15") is None
    assert agenda.validar_data("semanal", None) is None


@pytest.mark.parametrize(
    ("data", "texto"),
    [
        (date(2026, 12, 8), "Hoje, 08/12 às 14:30"),
        (date(2026, 12, 9), "Amanhã, 09/12 às 14:30"),
        (date(2026, 12, 15), "Uma vez, em 15/12/2026 às 14:30"),
    ],
)
def test_texto_da_agenda_unica(data, texto):
    assert agenda.texto_da_agenda("uma_vez", [], "14:30", data, date(2026, 12, 8)) == texto


def test_sem_o_dia_de_hoje_o_texto_traz_a_data_inteira():
    assert agenda.texto_da_agenda("uma_vez", [], "14:30", date(2026, 12, 9)) == "Uma vez, em 09/12/2026 às 14:30"


def test_a_antecedencia_minima_e_de_um_minuto():
    agora = TERCA_AO_MEIO_DIA
    agenda.exigir_adiante(agora + timedelta(minutes=1), agora)
    for instante in (agora + timedelta(seconds=59), agora, agora - timedelta(hours=1)):
        with pytest.raises(ValueError, match="1 minuto"):
            agenda.exigir_adiante(instante, agora)


# ---------------------------------------------------------------- rotas
def test_criar_a_unica_devolve_a_data_o_texto_e_a_proxima_execucao(ambiente):
    resposta = ambiente.cliente.post("/automacoes", json=corpo_unico(), headers=cabecalho(ambiente))

    assert resposta.status_code == 201, resposta.text
    criada = resposta.json()
    dia = agenda.hoje_em_brasilia() + timedelta(days=3)
    assert (criada["frequencia"], criada["dias_semana"], criada["data"]) == ("uma_vez", [], dia.isoformat())
    assert criada["agenda_texto"] == f"Uma vez, em {dia:%d/%m/%Y} às 14:30"
    assert criada["ativa"] is True and criada["proxima_execucao"].endswith("-03:00")
    assert criada["proxima_execucao"].startswith(f"{dia.isoformat()}T14:30")


def test_automacao_recorrente_devolve_data_nula(ambiente):
    resposta = ambiente.cliente.post("/automacoes", json=corpo_da_automacao(), headers=cabecalho(ambiente))

    assert resposta.status_code == 201, resposta.text
    assert resposta.json()["data"] is None


def test_criar_a_unica_sem_data_da_422_com_a_mensagem(ambiente):
    corpo = corpo_unico()
    del corpo["data"]

    resposta = ambiente.cliente.post("/automacoes", json=corpo, headers=cabecalho(ambiente))

    assert resposta.status_code == 422
    assert agenda.MENSAGEM_DATA in resposta.text


@pytest.mark.parametrize("dias_a_frente", [-1, 0])
def test_criar_a_unica_no_passado_da_422(ambiente, dias_a_frente):
    corpo = corpo_unico(dias_a_frente=dias_a_frente, hora="00:00")

    resposta = ambiente.cliente.post("/automacoes", json=corpo, headers=cabecalho(ambiente))

    assert resposta.status_code == 422
    assert agenda.MENSAGEM_HORARIO_PASSADO in resposta.text
    assert linhas_do_dono() == []


def test_criar_a_unica_pausada_nao_exige_horario_a_frente(ambiente):
    corpo = corpo_unico(dias_a_frente=-1, ativa=False)

    resposta = ambiente.cliente.post("/automacoes", json=corpo, headers=cabecalho(ambiente))

    assert resposta.status_code == 201, resposta.text


def test_trocar_a_recorrente_pela_unica_pede_a_data(ambiente):
    criada = ambiente.cliente.post("/automacoes", json=corpo_da_automacao(), headers=cabecalho(ambiente)).json()

    sem_data = ambiente.cliente.patch(
        f"/automacoes/{criada['id']}", json={"frequencia": "uma_vez"}, headers=cabecalho(ambiente)
    )
    com_data = ambiente.cliente.patch(
        f"/automacoes/{criada['id']}",
        json={"frequencia": "uma_vez", "data": (agenda.hoje_em_brasilia() + timedelta(days=2)).isoformat()},
        headers=cabecalho(ambiente),
    )

    assert sem_data.status_code == 422
    assert com_data.status_code == 200, com_data.text
    assert com_data.json()["frequencia"] == "uma_vez" and com_data.json()["dias_semana"] == []


def test_trocar_a_unica_pela_recorrente_apaga_a_data(ambiente):
    criada = ambiente.cliente.post("/automacoes", json=corpo_unico(), headers=cabecalho(ambiente)).json()

    resposta = ambiente.cliente.patch(
        f"/automacoes/{criada['id']}", json={"frequencia": "diaria"}, headers=cabecalho(ambiente)
    )

    assert resposta.status_code == 200, resposta.text
    assert (resposta.json()["frequencia"], resposta.json()["data"]) == ("diaria", None)
    assert automacao_no_banco(criada["id"]).data_unica is None


def test_mudar_a_data_recalcula_a_proxima_execucao(ambiente):
    criada = ambiente.cliente.post("/automacoes", json=corpo_unico(dias_a_frente=3), headers=cabecalho(ambiente)).json()
    nova_data = agenda.hoje_em_brasilia() + timedelta(days=5)

    resposta = ambiente.cliente.patch(
        f"/automacoes/{criada['id']}", json={"data": nova_data.isoformat()}, headers=cabecalho(ambiente)
    )

    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["proxima_execucao"].startswith(f"{nova_data.isoformat()}T14:30")


def test_reativar_a_unica_concluida_exige_uma_data_a_frente(ambiente):
    passada = unica_no_banco(
        datetime(2026, 12, 8, 12, 0, tzinfo=UTC), ativa=False, motivo_pausa=automacoes.PAUSA_CONCLUIDA
    )

    sem_mudar = ambiente.cliente.patch(f"/automacoes/{passada}", json={"ativa": True}, headers=cabecalho(ambiente))
    agendada_de_novo = ambiente.cliente.patch(
        f"/automacoes/{passada}",
        json={"ativa": True, "data": (agenda.hoje_em_brasilia() + timedelta(days=1)).isoformat(), "hora": "23:59"},
        headers=cabecalho(ambiente),
    )

    assert sem_mudar.status_code == 422 and agenda.MENSAGEM_HORARIO_PASSADO in sem_mudar.text
    assert agendada_de_novo.status_code == 200, agendada_de_novo.text
    depois = agendada_de_novo.json()
    assert (depois["ativa"], depois["motivo_pausa"]) == (True, None)


def test_pausar_a_unica_a_qualquer_hora_e_permitido(ambiente):
    criada = ambiente.cliente.post("/automacoes", json=corpo_unico(), headers=cabecalho(ambiente)).json()

    resposta = ambiente.cliente.patch(f"/automacoes/{criada['id']}", json={"ativa": False}, headers=cabecalho(ambiente))

    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["motivo_pausa"] == "manual"


def automacoes_do_dono(id_usuario):
    with SessaoLocal() as sessao:
        return list(sessao.scalars(select(models.Automacao).where(models.Automacao.dono_id == id_usuario)))


def linhas_do_dono():
    with SessaoLocal() as sessao:
        return list(sessao.scalars(select(models.Automacao)))


# ---------------------------------------------------------------- agendador
def agendador_que_anota(relogio):
    entregues = []
    agendador = Agendador(
        SessaoLocal,
        lambda automacao_id, execucao_id: entregues.append((automacao_id, execucao_id)),
        relogio=relogio,
        intervalo=30.0,
        pool=PoolNaHora(),
    )
    return agendador, entregues


def test_a_unica_vencida_roda_uma_vez_e_fica_concluida(banco, modelo_roteirizado):
    marcada = TERCA_AO_MEIO_DIA - timedelta(minutes=1)
    automacao_id = unica_no_banco(marcada)
    modelo_roteirizado.roteiro(*final("Conferido."))
    agendador = agendador_de_teste(modelo_roteirizado, relogio=lambda: TERCA_AO_MEIO_DIA)

    assert agendador.rodar_uma_vez() == 1
    assert agendador.rodar_uma_vez() == 0  # a segunda rodada não repete

    (execucao,) = execucoes_de(automacao_id)
    assert (execucao.origem, execucao.situacao) == ("agenda", "concluida")
    automacao = automacao_no_banco(automacao_id)
    assert (automacao.ativa, automacao.motivo_pausa) == (False, automacoes.PAUSA_CONCLUIDA)


def test_a_unica_ainda_roda_atrasada_dentro_do_prazo(banco):
    marcada = TERCA_AO_MEIO_DIA - automacoes.ATRASO_QUE_AINDA_RODA
    automacao_id = unica_no_banco(marcada)
    agendador, entregues = agendador_que_anota(lambda: TERCA_AO_MEIO_DIA)

    assert agendador.rodar_uma_vez() == 1

    assert [entrega[0] for entrega in entregues] == [automacao_id]
    assert automacao_no_banco(automacao_id).motivo_pausa == automacoes.PAUSA_CONCLUIDA


def test_a_unica_que_passou_do_prazo_e_encerrada_como_perdida_e_nao_roda(banco):
    marcada = TERCA_AO_MEIO_DIA - automacoes.ATRASO_QUE_AINDA_RODA - timedelta(minutes=1)
    automacao_id = unica_no_banco(marcada)
    agendador, entregues = agendador_que_anota(lambda: TERCA_AO_MEIO_DIA)

    assert agendador.rodar_uma_vez() == 0

    assert entregues == [] and execucoes_de(automacao_id) == []
    automacao = automacao_no_banco(automacao_id)
    assert (automacao.ativa, automacao.motivo_pausa) == (False, automacoes.PAUSA_PERDIDA)
    with SessaoLocal() as sessao:
        acoes = list(sessao.scalars(select(models.Auditoria.acao).where(models.Auditoria.alvo == automacao_id)))
    assert "AUTOMACAO_PAUSADA_PERDIDA" in acoes


def test_a_unica_que_ainda_nao_venceu_espera(banco):
    automacao_id = unica_no_banco(TERCA_AO_MEIO_DIA + timedelta(minutes=1))
    agendador, entregues = agendador_que_anota(lambda: TERCA_AO_MEIO_DIA)

    assert agendador.rodar_uma_vez() == 0

    assert entregues == []
    assert automacao_no_banco(automacao_id).ativa is True


def test_a_recorrente_continua_indo_para_a_proxima_data(banco):
    automacao_id = inserir_automacao(proxima_execucao=TERCA_AO_MEIO_DIA - timedelta(minutes=1))
    agendador, _ = agendador_que_anota(lambda: TERCA_AO_MEIO_DIA)

    assert agendador.rodar_uma_vez() == 1

    automacao = automacao_no_banco(automacao_id)
    assert automacao.ativa is True and automacao.proxima_execucao.replace(tzinfo=UTC) > TERCA_AO_MEIO_DIA


def test_rodar_a_unica_na_mao_nao_a_conclui(ambiente):
    criada = ambiente.cliente.post("/automacoes", json=corpo_unico(), headers=cabecalho(ambiente)).json()
    ambiente.modelo.roteiro(*final("Teste feito."))

    resposta = ambiente.cliente.post(f"/automacoes/{criada['id']}/rodar", headers=cabecalho(ambiente))

    assert resposta.status_code in (200, 202), resposta.text
    automacao = automacao_no_banco(criada["id"])
    assert automacao.ativa is True and automacao.motivo_pausa is None


# ---------------------------------------------------------------- interpretador
def agenda_da_frase(frase, agora=TERCA_AO_MEIO_DIA):
    frequencia, dias, hora, data, deducoes = interpretar_automacao.interpretar_agenda(frase, agora)
    return frequencia, dias, hora, data.isoformat() if data else None, deducoes


@pytest.mark.parametrize(
    ("frase", "hora", "data"),
    [
        ("daqui a 2 horas", "14:01", "2026-12-08"),
        ("daqui a duas horas", "14:01", "2026-12-08"),
        ("daqui a 30 minutos", "12:31", "2026-12-08"),
        ("daqui a meia hora", "12:31", "2026-12-08"),
        ("em 2 horas", "14:01", "2026-12-08"),
        ("em meia hora", "12:31", "2026-12-08"),
        ("amanhã às 9h", "09:00", "2026-12-09"),
        ("amanhã às 14h30", "14:30", "2026-12-09"),
        ("hoje às 15h30", "15:30", "2026-12-08"),
        ("depois de amanhã às 8h", "08:00", "2026-12-10"),
        ("dia 15/12 às 8h", "08:00", "2026-12-15"),
        ("25/12/2027 às 8h", "08:00", "2027-12-25"),
        ("próxima segunda às 10h", "10:00", "2026-12-14"),
        ("terça que vem às 10h", "10:00", "2026-12-15"),
    ],
)
def test_frases_de_data_viram_execucao_unica(frase, hora, data):
    frequencia, dias, hora_lida, data_lida, deducoes = agenda_da_frase(frase)

    assert (frequencia, dias, hora_lida, data_lida) == ("uma_vez", [], hora, data)
    assert deducoes == []


def test_data_sem_hora_usa_nove_da_manha_e_avisa():
    frequencia, _, hora, data, deducoes = agenda_da_frase("amanhã")

    assert (frequencia, hora, data) == ("uma_vez", "09:00", "2026-12-09")
    assert deducoes == [interpretar_automacao.DEDUCAO_HORA]


def test_dia_do_mes_sem_mes_usa_o_proximo_que_vem_pela_frente():
    _, _, _, data, deducoes = agenda_da_frase("dia 20 às 8h")
    _, _, _, data_do_mes_que_vem, _ = agenda_da_frase("dia 5 às 8h")

    assert data == "2026-12-20" and data_do_mes_que_vem == "2027-01-05"
    assert deducoes == [interpretar_automacao.DEDUCAO_MES.format(dia=20)]


def test_data_numerica_que_ja_passou_neste_ano_vai_para_o_ano_seguinte():
    assert agenda_da_frase("02/03 às 8h")[3] == "2027-03-02"


def test_dia_inexistente_nao_vira_execucao_unica():
    assert agenda_da_frase("31/02 às 8h")[0] != "uma_vez"


def test_daqui_a_tres_dias_pede_a_hora_ou_usa_a_padrao():
    assert agenda_da_frase("daqui a 3 dias às 10h")[:4] == ("uma_vez", [], "10:00", "2026-12-11")
    assert agenda_da_frase("daqui a 3 dias")[2] == "09:00"


@pytest.mark.parametrize(
    "frase", ["toda segunda às 9h", "todo dia às 18h", "nos dias úteis às 8h", "toda segunda, a partir de amanhã"]
)
def test_pedido_que_repete_nunca_vira_execucao_unica(frase):
    assert agenda_da_frase(frase)[0] != "uma_vez"


def test_numa_frase_solta_hoje_e_amanha_sem_hora_sao_assunto_do_pedido():
    sugestao = interpretar_automacao.interpretar("Liste os chamados de hoje", [], None, agora=TERCA_AO_MEIO_DIA)

    assert sugestao["sugestao"]["frequencia"] != "uma_vez"
    assert sugestao["sugestao"]["data"] is None


def test_numa_frase_solta_em_duas_horas_e_prazo_e_nao_agenda():
    sugestao = interpretar_automacao.interpretar(
        "Todo dia confira os chamados com SLA em 2 horas", [], None, agora=TERCA_AO_MEIO_DIA
    )

    assert sugestao["sugestao"]["frequencia"] == "diaria"


def test_a_frase_inteira_traz_a_agenda_unica_e_tira_o_trecho_do_pedido():
    sugestao = interpretar_automacao.interpretar(
        "Amanhã às 9h liste os chamados abertos do lojista M00001", [], None, agora=TERCA_AO_MEIO_DIA
    )

    dados = sugestao["sugestao"]
    assert (dados["frequencia"], dados["hora"], dados["data"]) == ("uma_vez", "09:00", "2026-12-09")
    assert dados["instrucao"] == "Liste os chamados abertos do lojista M00001"
    assert sugestao["entendimento"].startswith("Entendi assim: amanhã, 09/12 às 09:00")
    assert sugestao["deducoes"] == [] or all("frequência" not in texto for texto in sugestao["deducoes"])


def test_a_rota_interpretar_devolve_a_data(ambiente):
    resposta = ambiente.cliente.post(
        "/automacoes/interpretar",
        json={"frase": "Dia 15/12 às 8h liste os chamados abertos do lojista M00001"},
        headers=cabecalho(ambiente),
    )

    assert resposta.status_code == 200, resposta.text
    sugestao = resposta.json()["sugestao"]
    assert (sugestao["frequencia"], sugestao["hora"]) == ("uma_vez", "08:00")
    assert sugestao["data"].endswith("-12-15")


# ---------------------------------------------------------------- pedido pelo chat
def valores_do_cartao(corpo):
    return {campo["rotulo"]: campo["valor"] for campo in corpo["confirmacao"]["campos"]}


def test_pedir_para_amanha_no_chat_monta_o_cartao_e_so_a_confirmacao_cria(ambiente):
    conversa_id, corpo, entrada = pedir(ambiente, roteiro=roteiro_criar_automacao(quando="amanhã às 9h"))

    assert corpo["tipo"] == "confirmacao"
    amanha = agenda.hoje_em_brasilia() + timedelta(days=1)
    assert valores_do_cartao(corpo)["Quando"] == f"Amanhã, {amanha:%d/%m} às 09:00"
    assert automacoes_do_dono(ATENDENTE) == []

    feito = decidir(ambiente, conversa_id, corpo["confirmacao"], entrada)

    assert feito.status_code == 200, feito.text
    assert feito.json()["resposta"].startswith('Pronto. A automação "')
    assert f"vai rodar amanhã, {amanha:%d/%m} às 09:00." in feito.json()["resposta"]
    (criada,) = automacoes_do_dono(ATENDENTE)
    assert (criada.frequencia, criada.dias_semana, criada.hora, criada.data_unica) == ("uma_vez", [], "09:00", amanha)
    assert (criada.ativa, criada.criada_por) == (True, "chat")
    assert criada.proxima_execucao.replace(tzinfo=UTC) == agenda.instante_da_data(amanha, "09:00")


def test_daqui_a_poucas_horas_vira_hora_cheia_de_hoje_ou_de_amanha(ambiente):
    _, corpo, _ = pedir(ambiente, roteiro=roteiro_criar_automacao(quando="daqui a 3 horas"))

    assert corpo["tipo"] == "confirmacao"
    texto = valores_do_cartao(corpo)["Quando"]
    assert texto.startswith(("Hoje, ", "Amanhã, "))
    assert "Deduzi" not in valores_do_cartao(corpo)


def test_horario_unico_que_ja_passou_nao_gera_cartao_nem_automacao(ambiente):
    _, corpo, _ = pedir(ambiente, roteiro=roteiro_criar_automacao(quando="hoje às 00:00"))

    assert corpo["tipo"] != "confirmacao"
    assert automacoes_do_dono(ATENDENTE) == []


@pytest.mark.parametrize("quando", ["daqui a 1 minuto", "daqui a 3 minutos"])
def test_daqui_a_poucos_minutos_ja_gera_o_cartao(ambiente, quando):
    _, corpo, _ = pedir(ambiente, roteiro=roteiro_criar_automacao(quando=quando))

    assert corpo["tipo"] == "confirmacao", corpo
    assert valores_do_cartao(corpo)["Quando"].startswith(("Hoje, ", "Amanhã, "))


def test_o_horario_que_vence_enquanto_o_cartao_espera_e_recusado_ao_confirmar(ambiente):
    conversa_id, corpo, entrada = pedir(ambiente, roteiro=roteiro_criar_automacao(quando="daqui a 6 minutos"))
    assert corpo["tipo"] == "confirmacao"
    agora = datetime.now(UTC)

    class RelogioAdiantado(datetime):
        @classmethod
        def now(cls, tz=None):
            return (agora + timedelta(minutes=10)).astimezone(tz) if tz else agora + timedelta(minutes=10)

    original = automacoes.datetime
    automacoes.datetime = RelogioAdiantado
    try:
        feito = decidir(ambiente, conversa_id, corpo["confirmacao"], entrada)
    finally:
        automacoes.datetime = original

    assert feito.status_code == 200, feito.text
    assert feito.json()["automacao_id"] is None
    assert feito.json()["resposta"].startswith(agenda.MENSAGEM_HORARIO_PASSADO)  # a prévia continua valendo
    assert automacoes_do_dono(ATENDENTE) == []


def test_o_agente_da_automacao_unica_nao_enxerga_a_ferramenta_de_criar(ambiente):
    """Automação nunca cria automação, nem a de execução única: a regra é a mesma das recorrentes."""
    from ferramentas import catalogo

    assert "criar_automacao" not in catalogo.ferramentas_para_automacao(["criar_automacao", "consultar_cliente"])
