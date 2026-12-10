"""Pedido para mais tarde ou repetido: o agente é levado à ferramenta que agenda, sem fazer o pedido agora nem desistir.

A regra mora nos dois prompts (geral e atendimento, base dos agentes criados por pessoas) escrita sem o nome da
ferramenta e condicionada ao índice. Assim ela não faz nada dentro de uma automação, onde `criar_automacao` é
tirada da lista de propósito. O que o modelo vê da ferramenta no índice é a primeira frase da ficha.
"""

import re
import unittest

from agentes.agente_atendimento import agente as motor
from agentes.agente_geral import agente as geral
from ferramentas import catalogo

from app import orquestrador

from . import apoio_agente as apoio
from .apoio_agente import modelo_roteirizado

REGRA = "Se o índice tiver uma ferramenta que agenda tarefas"


class TestPromptDePedidoAgendado(unittest.TestCase):
    def test_os_dois_prompts_mandam_agendar_o_pedido_para_mais_tarde_ou_repetido(self):
        for sistema in (geral.SISTEMA, motor.SISTEMA):
            with self.subTest(sistema=sistema[:30]):
                self.assertIn(REGRA, sistema)
                self.assertIn("mais tarde ou para repetir", sistema)
                self.assertIn("não faça o pedido agora", sistema)
                self.assertIn("Se faltar o horário, use PERGUNTAR.", sistema)

    def test_a_regra_depende_do_indice_e_nao_cita_a_ferramenta_pelo_nome(self):
        # sem a ferramenta no índice (uma execução agendada) a regra não manda fazer nada
        for sistema in (geral.SISTEMA, motor.SISTEMA):
            self.assertNotIn("criar_automacao", sistema)

    def test_as_regras_do_prompt_seguem_numeradas_sem_buraco(self):
        for sistema in (geral.SISTEMA, motor.SISTEMA):
            numeros = [int(n) for n in re.findall(r"(?m)^(\d+)\. ", sistema)]
            self.assertEqual(numeros, list(range(1, len(numeros) + 1)))
            self.assertTrue(sistema.rstrip().splitlines()[-1].startswith(f"{numeros[-1]}. Nunca escreva"))

    def test_o_agente_criado_por_uma_pessoa_herda_a_regra(self):
        prompt = orquestrador.prompt_do_agente("Balcão", "Atender o balcão", "1. Peça o código do lojista.")
        self.assertIn(REGRA, prompt)
        self.assertIn("1. Peça o código do lojista.", prompt)


class TestFichaNoIndice(unittest.TestCase):
    def setUp(self):
        apoio.limpar()

    def test_o_indice_diz_que_a_ferramenta_agenda_para_mais_tarde_ou_repete(self):
        indice = catalogo.ler("", apoio.atendente_n1(), geral.FERRAMENTAS_DO_AGENTE)
        linha = next((linha for linha in indice.splitlines() if "criar_automacao" in linha), "")
        self.assertIn("plataforma/criar_automacao", linha)
        self.assertIn("mais tarde ou para repetir", linha)
        self.assertIn("daqui a 5 minutos", linha)

    def test_o_agente_chega_a_ficha_e_ela_traz_a_antecedencia_de_um_minuto(self):
        turno = geral.rodar_turno_geral(
            "me avise daqui a 5 minutos", apoio.atendente_n1(),
            modelo_roteirizado(["LER:", "LER: plataforma/criar_automacao", "FINAL: ok"]),
        )
        self.assertEqual(turno.tipo, "final")
        self.assertIn("'plataforma/criar_automacao' lido", turno.trajetoria[1])
        ficha = catalogo.ler("plataforma/criar_automacao", apoio.atendente_n1(), geral.FERRAMENTAS_DO_AGENTE)
        self.assertIn("pelo menos 1 minuto", ficha)


if __name__ == "__main__":
    unittest.main()
