"""O agendador: reserva cada automação vencida uma vez só, não recupera rodada perdida e limpa o que ficou "rodando"."""

import threading
import time
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import agenda, automacoes, models
from app.agendador import Agendador
from app.config import configuracao
from app.db import SessaoLocal
from app.main import app

from .apoio_automacoes import (
    PoolNaHora,
    agendador_de_teste,
    automacao_no_banco,
    final,
    inserir_automacao,
)

AGORA = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)  # 09:00 em Brasília


def execucoes_de(automacao_id):
    with SessaoLocal() as sessao:
        return list(
            sessao.scalars(
                select(models.AutomacaoExecucao)
                .where(models.AutomacaoExecucao.automacao_id == automacao_id)
                .order_by(models.AutomacaoExecucao.inicio)
            )
        )


def agendador_que_anota(relogio, intervalo=30.0):
    """Um agendador cujas rodadas só ficam anotadas (sem rodar o agente), para olhar a reserva sozinha."""
    entregues = []
    agendador = Agendador(
        SessaoLocal,
        lambda automacao_id, execucao_id: entregues.append((automacao_id, execucao_id)),
        relogio=relogio,
        intervalo=intervalo,
        pool=PoolNaHora(),
    )
    return agendador, entregues


def test_automacao_vencida_roda_e_a_proxima_execucao_vai_para_frente(banco, modelo_roteirizado):
    automacao_id = inserir_automacao(proxima_execucao=AGORA - timedelta(minutes=1))
    modelo_roteirizado.roteiro(*final("Conferido."))
    agendador = agendador_de_teste(modelo_roteirizado, relogio=lambda: AGORA)

    assert agendador.rodar_uma_vez() == 1

    (execucao,) = execucoes_de(automacao_id)
    assert (execucao.origem, execucao.situacao) == ("agenda", "concluida")
    assert execucao.conversa_id is not None
    proxima = automacao_no_banco(automacao_id).proxima_execucao.replace(tzinfo=UTC)
    assert proxima == agenda.proxima_execucao("diaria", [], "09:00", AGORA) == AGORA + timedelta(days=1)


def test_o_que_ainda_nao_venceu_ou_esta_pausado_nao_roda(banco):
    futura = inserir_automacao(proxima_execucao=AGORA + timedelta(minutes=1))
    pausada = inserir_automacao(proxima_execucao=AGORA - timedelta(hours=1), ativa=False, motivo_pausa="manual")
    agendador, entregues = agendador_que_anota(lambda: AGORA)

    assert agendador.rodar_uma_vez() == 0

    assert entregues == []
    assert execucoes_de(futura) == execucoes_de(pausada) == []


def test_duas_chamadas_seguidas_nao_rodam_a_mesma_vez_duas_vezes(banco):
    automacao_id = inserir_automacao(proxima_execucao=AGORA - timedelta(minutes=1))
    agendador, entregues = agendador_que_anota(lambda: AGORA)

    assert (agendador.rodar_uma_vez(), agendador.rodar_uma_vez()) == (1, 0)

    assert len(entregues) == 1 and len(execucoes_de(automacao_id)) == 1


def test_duas_instancias_no_mesmo_banco_nao_rodam_a_mesma_vez_duas_vezes(banco):
    automacao_id = inserir_automacao(proxima_execucao=AGORA - timedelta(minutes=1))
    primeira, entregues_da_primeira = agendador_que_anota(lambda: AGORA)
    segunda, entregues_da_segunda = agendador_que_anota(lambda: AGORA)
    with SessaoLocal() as sessao:
        lida_pela_segunda = sessao.get(models.Automacao, automacao_id)  # a segunda já tinha lido a automação vencida

        assert primeira.rodar_uma_vez() == 1
        assert segunda._reservar(sessao, lida_pela_segunda, AGORA) is None  # a atualização condicional não achou a linha

    assert segunda.rodar_uma_vez() == 0
    assert (len(entregues_da_primeira), len(entregues_da_segunda)) == (1, 0)
    assert len(execucoes_de(automacao_id)) == 1


def test_rodada_perdida_nao_e_recuperada(banco):
    tres_dias_atras = AGORA - timedelta(days=3)  # a API ficou fora do ar: seriam três rodadas atrasadas
    automacao_id = inserir_automacao(proxima_execucao=tres_dias_atras)
    agendador, entregues = agendador_que_anota(lambda: AGORA)

    assert agendador.rodar_uma_vez() == 1
    assert agendador.rodar_uma_vez() == 0

    assert len(entregues) == 1
    assert automacao_no_banco(automacao_id).proxima_execucao.replace(tzinfo=UTC) > AGORA


def test_automacao_com_agenda_estragada_nao_derruba_as_outras(banco):
    estragada = inserir_automacao(proxima_execucao=AGORA - timedelta(hours=1), hora="meio-dia")
    boa = inserir_automacao(proxima_execucao=AGORA - timedelta(hours=1))
    agendador, entregues = agendador_que_anota(lambda: AGORA)

    assert agendador.rodar_uma_vez() == 1

    assert [automacao_id for automacao_id, _ in entregues] == [boa]
    assert execucoes_de(estragada) == []


def test_na_subida_o_que_ficou_rodando_vira_falhou_por_reinicio(banco):
    automacao_id = inserir_automacao(falhas_seguidas=1)
    with SessaoLocal() as sessao:
        presa = automacoes.abrir_execucao(sessao, automacao_id, "agenda").id
        concluida = automacoes.abrir_execucao(sessao, automacao_id, "manual")
        concluida.situacao = "concluida"
        sessao.commit()
        concluida_id = concluida.id
    agendador, _ = agendador_que_anota(lambda: AGORA)

    assert agendador.encerrar_interrompidas() == 1

    with SessaoLocal() as sessao:
        linha = sessao.get(models.AutomacaoExecucao, presa)
        assert (linha.situacao, linha.motivo, linha.fim is not None) == ("falhou", "reinicio", True)
        assert sessao.get(models.AutomacaoExecucao, concluida_id).situacao == "concluida"
    assert automacao_no_banco(automacao_id).falhas_seguidas == 1  # a automação não errou: reinício não conta


def test_a_subida_da_api_limpa_o_que_ficou_rodando_e_nao_liga_a_agenda_nos_testes(banco):
    automacao_id = inserir_automacao()
    with SessaoLocal() as sessao:
        presa = automacoes.abrir_execucao(sessao, automacao_id, "agenda").id
    assert configuracao.automacoes_ligadas is False  # o conftest desliga

    with TestClient(app) as cliente:
        assert cliente.app.state.agendador._fio is None  # só "rodar agora" funciona; a agenda não anda
        with SessaoLocal() as sessao:
            assert sessao.get(models.AutomacaoExecucao, presa).motivo == "reinicio"


def test_a_repeticao_continua_depois_de_um_ciclo_que_falha_e_para_ao_parar(banco):
    ciclos = []
    evento = threading.Event()

    def ciclo():
        ciclos.append(time.monotonic())
        if len(ciclos) == 1:
            raise RuntimeError("ciclo que falha")
        if len(ciclos) >= 3:
            evento.set()
        return 0

    agendador, _ = agendador_que_anota(lambda: AGORA, intervalo=0.01)
    agendador.rodar_uma_vez = ciclo

    agendador.iniciar()
    agendador.iniciar()  # chamar de novo não abre outra repetição
    assert evento.wait(timeout=5), "o agendador deveria ter repetido o ciclo"
    agendador.parar()

    depois = len(ciclos)
    time.sleep(0.1)
    assert len(ciclos) == depois  # parou de verdade
    assert not any(t.name == "agendador" for t in threading.enumerate())
