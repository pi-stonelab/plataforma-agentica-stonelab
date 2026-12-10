"""Passos por turno: o limite do motor (`MAX_PASSOS`, 50; a KAN-38 previa 10) vale para o chat; quem passa `contexto["max_passos"]`
(as automações) troca o limite, até o teto. A repetição e o prazo do turno seguem valendo com qualquer limite."""

import inspect
import unittest

from agentes.agente_atendimento import agente

from app import orquestrador
from app.config import Configuracao

from . import apoio_agente as apoio
from .apoio_agente import modelo_roteirizado

MULTA = 'USAR: calcular_multa_atraso | {"valor_fatura": 1000, "dias_atraso": 30}'


def rodar_lendo_sempre(contexto=None):
    """Um modelo que nunca termina: devolve `LER:` até o motor parar. Devolve o Turno e quantas chamadas fez."""
    chamadas = []
    turno = agente.rodar_turno(
        "p",
        apoio.coordenador_financeiro(),
        apoio.AGENTE_COMPLETO,
        lambda sistema, prompt: chamadas.append(prompt) or "LER:",
        contexto=contexto,
    )
    return turno, len(chamadas)


class TestPassosPorTurno(unittest.TestCase):
    def setUp(self):
        apoio.limpar()

    def test_sem_contexto_vale_o_limite_da_kan_38(self):
        turno, chamadas = rodar_lendo_sempre()
        self.assertEqual((turno.tipo, turno.motivo), ("limite", "max_passos"))
        self.assertEqual(chamadas, agente.MAX_PASSOS)
        self.assertEqual(turno.resposta, agente.MENSAGEM_LIMITE_PASSOS)

    def test_contexto_troca_o_limite_e_a_mensagem_diz_quantos(self):
        turno, chamadas = rodar_lendo_sempre({"max_passos": 15})
        self.assertEqual((turno.tipo, turno.motivo), ("limite", "max_passos"))
        self.assertEqual((chamadas, len(turno.trajetoria)), (15, 15))
        self.assertIn("em 15 passos", turno.resposta)

    def test_o_teto_e_aceito_e_menos_passos_tambem(self):
        self.assertEqual(rodar_lendo_sempre({"max_passos": agente.PASSOS_MAXIMOS_POR_TURNO})[1], agente.PASSOS_MAXIMOS_POR_TURNO)
        self.assertEqual(rodar_lendo_sempre({"max_passos": 3})[1], 3)

    def test_valor_invalido_ou_acima_do_teto_volta_ao_limite_da_kan_38(self):
        invalidos = (0, -3, True, False, 12.0, "15", None, [15], agente.PASSOS_MAXIMOS_POR_TURNO + 1, 10**9)
        for valor in invalidos:
            with self.subTest(valor=valor):
                self.assertEqual(agente._passos_do_turno({"max_passos": valor}), agente.MAX_PASSOS)
        self.assertEqual(agente._passos_do_turno({}), agente.MAX_PASSOS)

    def test_a_repeticao_da_mesma_ferramenta_continua_parando_o_turno(self):
        linhas = ["LER:", "LER: financeiro/calcular_multa_atraso", MULTA, MULTA, MULTA]
        turno = agente.rodar_turno(
            "p", apoio.coordenador_financeiro(), apoio.AGENTE_COMPLETO, modelo_roteirizado(linhas),
            contexto={"max_passos": agente.PASSOS_MAXIMOS_POR_TURNO},
        )
        self.assertEqual((turno.tipo, turno.motivo), ("limite", "repeticao"))

    def test_o_prazo_do_turno_continua_valendo_com_mais_passos(self):
        agora = [0.0]

        def modelo_lento(sistema, prompt):
            agora[0] += 50
            return "LER:"

        turno = agente.rodar_turno(
            "p", apoio.coordenador_financeiro(), apoio.AGENTE_COMPLETO, modelo_lento,
            contexto={"max_passos": agente.PASSOS_MAXIMOS_POR_TURNO, "segundos_por_turno": 120},
            relogio=lambda: agora[0],
        )
        self.assertEqual((turno.tipo, turno.motivo), ("limite", "tempo"))


class TestPassosDasAutomacoes(unittest.TestCase):
    def test_o_chat_nao_passa_limite_de_passos_ao_orquestrador(self):
        parametro = inspect.signature(orquestrador.executar_agente).parameters["max_passos"]
        self.assertIsNone(parametro.default)

    def test_o_padrao_das_automacoes_segue_o_do_chat_e_cabe_no_teto(self):
        padrao = Configuracao.model_fields["automacoes_max_passos"].default
        self.assertTrue(agente.MAX_PASSOS <= padrao <= agente.PASSOS_MAXIMOS_POR_TURNO)
