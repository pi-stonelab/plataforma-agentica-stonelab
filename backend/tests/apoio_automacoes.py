"""Apoio dos testes de automações: o banco novo com as contas da demo, um modelo roteirizado e um agendador que roda na hora.

A rodada de uma automação roda numa thread do pool. Com o SQLite em memória (uma conexão só, compartilhada) thread de
verdade deixaria o teste instável: aqui o pool executa na mesma thread, no momento em que a rodada é entregue.
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import automacoes, models
from app.agendador import Agendador
from app.db import Base, SessaoLocal, engine
from app.main import app
from app.rotas.automacoes import obter_agendador
from app.rotas.conversas import obter_llm
from app.seed import semear, semear_agentes

from .apoio_ferramentas import limpar_estado, mundo_do_mock
from .test_conversas import SENHA, ModeloRoteirizado, entrar

ATENDENTE, SUPERVISOR, COORDENADOR, AUDITOR, ADMIN, GESTOR, DESLIGADO = (
    "F0001", "F0006", "F0011", "F0012", "F0013", "G0001", "F0014",
)
AGENTE_DE_ATENDIMENTO = "ag-atendimento"


class PoolNaHora:
    """No lugar do ThreadPoolExecutor: roda a função quando ela é entregue, na mesma thread."""

    def submit(self, funcao, *argumentos):
        funcao(*argumentos)

    def shutdown(self, wait=False, cancel_futures=False):
        pass


def banco_novo():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessaoLocal() as sessao:
        semear(sessao, SENHA)
        semear_agentes(sessao)


def agendador_de_teste(modelo, relogio=None):
    return Agendador(
        SessaoLocal,
        lambda automacao_id, execucao_id: automacoes.executar_automacao(automacao_id, execucao_id, modelo),
        relogio=relogio,
        pool=PoolNaHora(),
    )


@pytest.fixture
def banco():
    """O banco novo com as contas e os agentes da demo, sem a API: para o que roda direto sobre as funções."""
    limpar_estado()
    mundo_do_mock()
    banco_novo()
    yield
    limpar_estado()


@pytest.fixture
def modelo_roteirizado():
    return ModeloRoteirizado()


@pytest.fixture
def ambiente(modelo_roteirizado):
    """A API no ar com o banco novo, o modelo roteirizado e o agendador que roda na hora. Agendador ligado só no teste."""
    limpar_estado()
    mundo_do_mock()
    banco_novo()
    agendador = agendador_de_teste(modelo_roteirizado)
    app.dependency_overrides[obter_llm] = lambda: modelo_roteirizado
    app.dependency_overrides[obter_agendador] = lambda: agendador
    with TestClient(app) as cliente:
        yield SimpleNamespace(cliente=cliente, modelo=modelo_roteirizado, agendador=agendador)
    app.dependency_overrides.clear()
    limpar_estado()


def cabecalho(ambiente, id_usuario=ATENDENTE):
    return entrar(ambiente.cliente, id_usuario)


def corpo_da_automacao(**mudancas):
    base = {
        "nome": "Chamados de segunda",
        "agente_id": AGENTE_DE_ATENDIMENTO,
        "instrucao": "Liste os chamados abertos do lojista M00001.",
        "frequencia": "semanal",
        "dias_semana": [0],
        "hora": "09:00",
    }
    return {**base, **mudancas}


def inserir_automacao(dono_id=ATENDENTE, agente_id=AGENTE_DE_ATENDIMENTO, **campos) -> str:
    """Grava uma automação direto no banco e devolve o id (para o teste que não passa pelas rotas)."""
    dados = {
        "id": automacoes.novo_id_de_automacao(),
        "dono_id": dono_id,
        "agente_id": agente_id,
        "nome": "Chamados do M00001",
        "instrucao": "Liste os chamados abertos do lojista M00001.",
        "frequencia": "diaria",
        "dias_semana": [],
        "hora": "09:00",
        "ativa": True,
        "falhas_seguidas": 0,
        "proxima_execucao": datetime.now(UTC) + timedelta(days=1),
        **campos,
    }
    with SessaoLocal() as sessao:
        sessao.add(models.Automacao(**dados))
        sessao.commit()
    return dados["id"]


def rodar(modelo, automacao_id, origem=automacoes.ORIGEM_MANUAL) -> models.AutomacaoExecucao:
    """Uma rodada completa (abre a linha, executa, fecha) e a linha da execução como ficou no banco."""
    with SessaoLocal() as sessao:
        execucao_linha_id = automacoes.abrir_execucao(sessao, automacao_id, origem).id
    automacoes.executar_automacao(automacao_id, execucao_linha_id, modelo)
    with SessaoLocal() as sessao:
        return sessao.get(models.AutomacaoExecucao, execucao_linha_id)


def automacao_no_banco(automacao_id) -> models.Automacao:
    with SessaoLocal() as sessao:
        return sessao.get(models.Automacao, automacao_id)


def final(texto="Tudo conferido."):
    """O roteiro de um turno que lê o índice (o motor exige) e responde."""
    return ("PENSAMENTO: ver as ferramentas.\nLER: ", f"PENSAMENTO: conferir.\nFINAL: {texto}")


def pergunta(texto="Qual lojista devo conferir?"):
    return (f"PENSAMENTO: falta um dado.\nPERGUNTAR: {texto}",)
