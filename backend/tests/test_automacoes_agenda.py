"""A agenda de uma automação: a próxima execução (em UTC, contada no fuso de Brasília), o texto em português e a validação."""

import re
from datetime import UTC, datetime

import pytest

from app import agenda
from app.datas import BRASILIA


def utc(ano, mes, dia, hora=0, minuto=0):
    return datetime(ano, mes, dia, hora, minuto, tzinfo=UTC)


def brasilia(momento):
    return momento.astimezone(BRASILIA).strftime("%Y-%m-%d %H:%M")


# 8/12/2026 é uma terça-feira. Brasília fica 3 horas atrás do UTC.
def test_diaria_antes_da_hora_dispara_no_mesmo_dia():
    proxima = agenda.proxima_execucao("diaria", [], "09:00", utc(2026, 12, 8, 11, 0))  # 08:00 em Brasília
    assert proxima == utc(2026, 12, 8, 12, 0)
    assert proxima.tzinfo is UTC


def test_hora_que_ja_passou_no_dia_vai_para_o_dia_seguinte():
    proxima = agenda.proxima_execucao("diaria", [], "09:00", utc(2026, 12, 8, 13, 0))  # 10:00 em Brasília
    assert brasilia(proxima) == "2026-12-09 09:00"


def test_o_instante_exato_nao_conta_e_a_proxima_vem_depois():
    exato = utc(2026, 12, 8, 12, 0)
    assert brasilia(agenda.proxima_execucao("diaria", [], "09:00", exato)) == "2026-12-09 09:00"


def test_fuso_de_brasilia_decide_o_dia_e_nao_o_utc():
    # 01:00 UTC de terça é 22:00 de segunda em Brasília: ainda falta a execução de "09:00" de terça.
    proxima = agenda.proxima_execucao("diaria", [], "09:00", utc(2026, 12, 8, 1, 0))
    assert brasilia(proxima) == "2026-12-08 09:00"


def test_hora_perto_da_meia_noite_de_brasilia_cai_no_dia_certo_em_utc():
    proxima = agenda.proxima_execucao("diaria", [], "23:30", utc(2026, 12, 8, 12, 0))
    assert proxima == utc(2026, 12, 9, 2, 30)  # 23:30 de terça em Brasília já é quarta em UTC


def test_dias_uteis_de_sexta_pulam_para_segunda():
    sexta_depois_da_hora = utc(2026, 12, 11, 13, 0)
    proxima = agenda.proxima_execucao("dias_uteis", [], "09:00", sexta_depois_da_hora)
    assert brasilia(proxima) == "2026-12-14 09:00"
    assert proxima.astimezone(BRASILIA).weekday() == 0


def test_dias_uteis_no_sabado_vao_para_segunda():
    assert brasilia(agenda.proxima_execucao("dias_uteis", [], "08:30", utc(2026, 12, 12, 15))) == "2026-12-14 08:30"


def test_semanal_com_varios_dias_escolhe_o_primeiro_que_vem():
    segunda_e_quinta = [0, 3]
    terca = utc(2026, 12, 8, 15)
    assert brasilia(agenda.proxima_execucao("semanal", segunda_e_quinta, "09:00", terca)) == "2026-12-10 09:00"
    quinta_depois_da_hora = utc(2026, 12, 10, 15)
    assert brasilia(agenda.proxima_execucao("semanal", segunda_e_quinta, "09:00", quinta_depois_da_hora)) == "2026-12-14 09:00"


def test_semanal_de_um_dia_so_volta_na_semana_seguinte():
    segunda = utc(2026, 12, 7, 15)  # segunda, 12:00 em Brasília, depois das 09:00
    assert brasilia(agenda.proxima_execucao("semanal", [0], "09:00", segunda)) == "2026-12-14 09:00"


def test_virada_de_mes():
    assert brasilia(agenda.proxima_execucao("diaria", [], "09:00", utc(2026, 11, 30, 20))) == "2026-12-01 09:00"


def test_virada_de_ano():
    assert brasilia(agenda.proxima_execucao("diaria", [], "09:00", utc(2026, 12, 31, 20))) == "2027-01-01 09:00"


def test_data_sem_fuso_vale_como_utc():
    sem_fuso = datetime(2026, 12, 8, 11, 0)  # o SQLite devolve assim, sem fuso
    assert agenda.proxima_execucao("diaria", [], "09:00", sem_fuso) == utc(2026, 12, 8, 12, 0)


def test_dias_repetidos_e_fora_de_ordem_sao_normalizados():
    assert agenda.validar("semanal", [3, 0, 3], "09:00") == ("semanal", [0, 3], "09:00")


def test_dias_da_semana_so_valem_na_semanal():
    assert agenda.validar("diaria", [1, 2], "09:00") == ("diaria", [], "09:00")
    assert agenda.validar("dias_uteis", [1], "09:00") == ("dias_uteis", [], "09:00")


@pytest.mark.parametrize(
    ("frequencia", "dias", "hora", "texto"),
    [
        ("diaria", [], "09:00", "Todo dia às 09:00"),
        ("dias_uteis", [], "08:30", "Dias úteis às 08:30"),
        ("semanal", [0], "09:00", "Toda segunda às 09:00"),
        ("semanal", [3, 0], "09:00", "Toda segunda e quinta às 09:00"),
        ("semanal", [0, 2, 4], "07:15", "Toda segunda, quarta e sexta às 07:15"),
        ("semanal", [5, 6], "10:00", "Todo sábado e domingo às 10:00"),
    ],
)
def test_texto_da_agenda(frequencia, dias, hora, texto):
    assert agenda.texto_da_agenda(frequencia, dias, hora) == texto


@pytest.mark.parametrize(
    ("frequencia", "dias", "hora", "mensagem"),
    [
        ("mensal", [], "09:00", agenda.MENSAGEM_FREQUENCIA),
        (None, [], "09:00", agenda.MENSAGEM_FREQUENCIA),
        ("diaria", [], "9:00", agenda.MENSAGEM_HORA),
        ("diaria", [], "24:00", agenda.MENSAGEM_HORA),
        ("diaria", [], "09:60", agenda.MENSAGEM_HORA),
        ("diaria", [], "09:00:00", agenda.MENSAGEM_HORA),
        ("diaria", [], 900, agenda.MENSAGEM_HORA),
        ("semanal", [], "09:00", agenda.MENSAGEM_DIAS),
        ("semanal", [7], "09:00", agenda.MENSAGEM_DIAS),
        ("semanal", [-1], "09:00", agenda.MENSAGEM_DIAS),
        ("semanal", [True], "09:00", agenda.MENSAGEM_DIAS),
        ("semanal", "segunda", "09:00", agenda.MENSAGEM_DIAS),
    ],
)
def test_validacao_recusa_com_a_mensagem_certa(frequencia, dias, hora, mensagem):
    with pytest.raises(ValueError, match=re.escape(mensagem)):
        agenda.validar(frequencia, dias, hora)


def test_proxima_execucao_tambem_valida():
    with pytest.raises(ValueError, match=re.escape(agenda.MENSAGEM_HORA)):
        agenda.proxima_execucao("diaria", [], "25:00", utc(2026, 12, 8))

