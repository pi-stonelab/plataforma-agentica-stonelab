"""Da frase à sugestão de automação: agenda por regras, o que falta vira dedução, o agente sai das palavras em comum e,
com o modelo real, o nome e a instrução são reescritos (e voltam às regras se o modelo falhar)."""

import json

import pytest

from app import interpretar_automacao as interpretar
from app import models
from app.automacoes import MENSAGEM_DADO_PESSOAL
from app.config import configuracao
from app.interpretar_automacao import Candidato
from app.interpretar_automacao import interpretar as sugerir
from app.llm_client import ErroLLM, RespostaLLM
from app.main import app
from app.rotas.conversas import obter_llm

from .apoio_automacoes import cabecalho
from .apoio_conectores import cpf_formatado_de_teste
from .test_automacoes_rotas import linhas

COBRANCA = Candidato("ag-cobranca", "Agente de Cobrança", "Acompanha faturas em atraso e cobranças de lojistas")
CHARGEBACK = Candidato("ag-chargeback", "Agente de Chargeback", "Acompanha chargebacks e disputas perto do prazo")
GERAL = Candidato("ag-geral", "Assistente Geral", "Responde dúvidas gerais da plataforma")
AGENTES = [COBRANCA, CHARGEBACK, GERAL]


def sugestao_para(frase, agentes=AGENTES):
    return sugerir(interpretar.validar_frase(frase), agentes, GERAL.id)


# ---------------------------------------------------------------- agenda por regras
@pytest.mark.parametrize(
    ("frase", "frequencia", "dias", "hora"),
    [
        ("Toda segunda às 9h cobrar os lojistas em atraso", "semanal", [0], "09:00"),
        ("Todo dia às 9:30 conferir as faturas", "diaria", [], "09:30"),
        ("Diariamente às 18h listar as liquidações que falharam", "diaria", [], "18:00"),
        ("Todos os dias às 7h conferir os chamados", "diaria", [], "07:00"),
        ("Nos dias úteis às 8h30 resumir os chamados", "dias_uteis", [], "08:30"),
        ("De segunda a sexta às 18h conferir as liquidações", "dias_uteis", [], "18:00"),
        ("Às terças e quintas 8h da manhã listar os chamados", "semanal", [1, 3], "08:00"),
        ("Toda sexta às 17:00 mandar o relatório da semana", "semanal", [4], "17:00"),
        ("Todo sábado e domingo às 10h conferir os pagamentos", "semanal", [5, 6], "10:00"),
        ("De sexta a segunda às 9h conferir os pagamentos", "semanal", [0, 4, 5, 6], "09:00"),
        ("Toda quarta às 6h da tarde revisar os acordos", "semanal", [2], "18:00"),
        ("Todo dia ao meio-dia conferir as faturas", "diaria", [], "12:00"),
        ("Toda segunda-feira às 9h cobrar os lojistas", "semanal", [0], "09:00"),
        ("Dias úteis às 9h30 conferir as faturas", "dias_uteis", [], "09:30"),
        ("Toda segunda às 9 conferir as faturas", "semanal", [0], "09:00"),
    ],
)
def test_agenda_da_frase(frase, frequencia, dias, hora):
    sugestao = sugestao_para(frase)["sugestao"]
    assert (sugestao["frequencia"], sugestao["dias_semana"], sugestao["hora"]) == (frequencia, dias, hora)


def test_o_que_a_frase_diz_nao_vira_deducao():
    resposta = sugestao_para("Toda segunda às 9h cobrar os lojistas com faturas em atraso")
    assert resposta["deducoes"] == []
    assert resposta["confianca"] == "alta"


def test_sem_horario_usa_09_00_e_diz_que_deduziu():
    resposta = sugestao_para("Todo dia cobrar as faturas em atraso")
    assert resposta["sugestao"]["hora"] == "09:00"
    assert interpretar.DEDUCAO_HORA in resposta["deducoes"]


def test_sem_frequencia_usa_dias_uteis_e_diz_que_deduziu():
    resposta = sugestao_para("Às 8h conferir as faturas em atraso")
    assert (resposta["sugestao"]["frequencia"], resposta["sugestao"]["hora"]) == ("dias_uteis", "08:00")
    assert interpretar.DEDUCAO_FREQUENCIA in resposta["deducoes"]


def test_semanal_sem_dia_usa_segunda_e_mensal_cai_em_dias_uteis():
    semanal = sugestao_para("Relatório semanal de cobrança às 9h")
    assert (semanal["sugestao"]["frequencia"], semanal["sugestao"]["dias_semana"]) == ("semanal", [0])
    assert interpretar.DEDUCAO_DIA in semanal["deducoes"]
    mensal = sugestao_para("Todo mês conferir as faturas às 9h")
    assert mensal["sugestao"]["frequencia"] == "dias_uteis"
    assert interpretar.DEDUCAO_MENSAL in mensal["deducoes"]


def test_prazo_na_frase_nao_e_o_horario_da_automacao():
    resposta = sugestao_para("Todo dia conferir os chargebacks com prazo de 48h")
    assert resposta["sugestao"]["hora"] == "09:00"
    assert interpretar.DEDUCAO_HORA in resposta["deducoes"]
    assert sugestao_para("Todo dia perto do prazo às 8h30 avisar")["sugestao"]["hora"] == "08:30"


def test_segunda_via_nao_e_segunda_feira():
    sugestao = sugestao_para("Todo dia às 9h enviar a segunda via do boleto")["sugestao"]
    assert (sugestao["frequencia"], sugestao["dias_semana"]) == ("diaria", [])


def test_duas_deducoes_ou_mais_deixam_a_confianca_baixa():
    resposta = sugestao_para("avisar sobre cadastros novos")
    assert len(resposta["deducoes"]) >= 2
    assert resposta["confianca"] == "baixa"


def test_o_entendimento_diz_a_agenda_o_agente_e_o_pedido():
    resposta = sugestao_para("Toda segunda às 9h cobrar os lojistas com faturas em atraso")
    assert resposta["entendimento"] == (
        "Entendi assim: toda segunda às 09:00, o Agente de Cobrança vai fazer o seguinte: "
        "Cobrar os lojistas com faturas em atraso"
    )


# ---------------------------------------------------------------- nome e instrução sem o modelo
def test_nome_e_instrucao_saem_da_frase_sem_a_parte_da_agenda():
    sugestao = sugestao_para("Toda segunda às 9h, cobrar os lojistas com faturas em atraso")["sugestao"]
    assert sugestao["instrucao"] == "Cobrar os lojistas com faturas em atraso"
    assert sugestao["nome"] == "Cobrar os lojistas com faturas"  # as primeiras palavras, sem terminar em "em"


def test_frase_so_com_a_agenda_mantem_o_texto_inteiro_para_a_pessoa_corrigir():
    sugestao = sugestao_para("Todo dia às 9h")["sugestao"]
    assert sugestao["instrucao"] == "Todo dia às 9h"


# ---------------------------------------------------------------- escolha do agente
def test_agente_com_mais_palavras_em_comum_vence():
    resposta = sugestao_para("Todo dia às 8h avisar os chargebacks perto do prazo")
    assert resposta["sugestao"]["agente_id"] == CHARGEBACK.id
    assert not any("agente" in d for d in resposta["deducoes"])


def test_empate_ou_nenhum_cai_no_agente_geral_com_deducao():
    nenhum = sugestao_para("Todo dia às 8h enviar flores")
    assert nenhum["sugestao"]["agente_id"] == GERAL.id
    assert interpretar.DEDUCAO_SEM_AGENTE in nenhum["deducoes"]
    empate = sugestao_para("Todo dia às 8h conferir faturas e chargebacks", [COBRANCA, CHARGEBACK, GERAL])
    assert empate["sugestao"]["agente_id"] == GERAL.id
    assert interpretar.DEDUCAO_EMPATE in empate["deducoes"]


def test_sem_agente_disponivel_a_sugestao_sai_sem_agente():
    resposta = sugestao_para("Todo dia às 8h conferir faturas", [])
    assert resposta["sugestao"]["agente_id"] is None
    assert resposta["deducoes"][-1] == interpretar.DEDUCAO_SEM_AGENTE_DISPONIVEL


# ---------------------------------------------------------------- a rota
def interpretar_pela_api(ambiente, frase, id_usuario="F0001"):
    return ambiente.cliente.post("/automacoes/interpretar", json={"frase": frase}, headers=cabecalho(ambiente, id_usuario))


def test_rota_devolve_a_sugestao_no_formato_do_contrato(ambiente):
    resposta = interpretar_pela_api(ambiente, "Toda segunda às 9h resumir os chamados abertos do lojista M00001")

    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert set(corpo) == {"sugestao", "entendimento", "deducoes", "confianca"}
    assert corpo["sugestao"] == {
        "nome": "Resumir os chamados abertos do lojista",
        "agente_id": "ag-chamados",
        "instrucao": "Resumir os chamados abertos do lojista M00001",
        "frequencia": "semanal",
        "dias_semana": [0],
        "hora": "09:00",
        "data": None,
    }
    assert corpo["entendimento"].startswith("Entendi assim: toda segunda às 09:00, o Resumo de Chamados vai fazer")
    assert corpo["confianca"] == "alta"


def test_rota_so_oferece_agentes_que_a_pessoa_pode_executar(ambiente):
    # "Cobrança e Multas" é só para convidados da área financeira: o atendente não o recebe como sugestão.
    corpo = interpretar_pela_api(ambiente, "Todo dia às 9h calcular a multa de faturas em atraso").json()
    assert corpo["sugestao"]["agente_id"] != "ag-cobranca"
    corpo = interpretar_pela_api(ambiente, "Todo dia às 9h calcular a multa de faturas em atraso", "F0008").json()
    assert corpo["sugestao"]["agente_id"] == "ag-cobranca"


def test_rota_nao_chama_o_modelo_no_modo_mock(ambiente):
    class ModeloProibido:
        def gerar(self, *_args, **_kwargs):
            raise AssertionError("o modo mock não chama o modelo")

    app.dependency_overrides[obter_llm] = ModeloProibido
    assert interpretar_pela_api(ambiente, "Todo dia às 9h conferir faturas").status_code == 200


def test_frase_vazia_longa_ou_com_dado_pessoal_responde_422(ambiente):
    cpf = cpf_formatado_de_teste()
    casos = (
        ("   ", interpretar.MENSAGEM_FRASE_VAZIA),
        ("a" * 501, interpretar.MENSAGEM_FRASE_LONGA),
        (f"Cobrar o lojista de CPF {cpf} todo dia", MENSAGEM_DADO_PESSOAL),
    )
    for frase, mensagem in casos:
        resposta = interpretar_pela_api(ambiente, frase)
        assert (resposta.status_code, resposta.json()) == (422, {"detail": mensagem})
        assert cpf not in resposta.text
    assert interpretar_pela_api(ambiente, "a" * 500).status_code == 200


# ---------------------------------------------------------------- com o modelo real
class ModeloQueReescreve:
    def __init__(self, texto=None, erro=None):
        self.texto, self.erro, self.chamadas = texto, erro, []

    def gerar(self, prompt, sistema=None, opcoes=None, tempo_limite=None):
        self.chamadas.append({"prompt": prompt, "sistema": sistema, "tempo_limite": tempo_limite})
        if self.erro:
            raise self.erro
        return RespostaLLM(self.texto, "modelo-de-teste", 120, 30, 80)


@pytest.fixture
def modo_real(ambiente, monkeypatch):
    monkeypatch.setattr(configuracao, "llm_modo", "ollama")


def com_modelo(modelo):
    app.dependency_overrides[obter_llm] = lambda: modelo
    return modelo


def test_com_o_modelo_real_nome_e_instrucao_vem_reescritos(ambiente, modo_real):
    modelo = com_modelo(
        ModeloQueReescreve(
            'Claro! {"nome": "Cobrança de segunda", "instrucao": "Liste as faturas em atraso e prepare a cobrança."}'
        )
    )

    corpo = interpretar_pela_api(ambiente, "Toda segunda às 9h cobra o povo atrasado").json()

    assert corpo["sugestao"]["nome"] == "Cobrança de segunda"
    assert corpo["sugestao"]["instrucao"] == "Liste as faturas em atraso e prepare a cobrança."
    assert (corpo["sugestao"]["frequencia"], corpo["sugestao"]["hora"]) == ("semanal", "09:00")  # a agenda é das regras
    assert modelo.chamadas[0]["tempo_limite"] == 60.0
    assert "Cobra o povo atrasado" in modelo.chamadas[0]["prompt"]
    assert "Toda segunda" not in modelo.chamadas[0]["prompt"]  # o modelo recebe só o pedido, sem a agenda


def test_o_uso_da_interpretacao_fica_em_uso_modelo_com_conversa_propria(ambiente, modo_real):
    com_modelo(ModeloQueReescreve('{"nome": "N", "instrucao": "I"}'))
    interpretar_pela_api(ambiente, "Todo dia às 9h conferir faturas")

    usos = linhas(models.UsoModelo)
    assert [(u.usuario_id, u.conversa_id, u.tokens_entrada, u.tokens_saida) for u in usos] == [("F0001", "interpretar", 120, 30)]


@pytest.mark.parametrize(
    "modelo",
    [
        ModeloQueReescreve("Não consegui."),
        ModeloQueReescreve("{nome: sem aspas}"),
        ModeloQueReescreve('{"nome": "Só o nome"}'),
        ModeloQueReescreve('{"nome": 7, "instrucao": ["x"]}'),
        ModeloQueReescreve('{"nome": "", "instrucao": "Algo"}'),
        ModeloQueReescreve(erro=ErroLLM("indisponivel", "Servidor do modelo indisponível.")),
        ModeloQueReescreve(erro=RuntimeError("falha qualquer")),
    ],
)
def test_se_o_modelo_falha_a_sugestao_sai_das_regras(ambiente, modo_real, modelo):
    com_modelo(modelo)
    corpo = interpretar_pela_api(ambiente, "Toda segunda às 9h cobrar os lojistas em atraso").json()
    assert corpo["sugestao"]["instrucao"] == "Cobrar os lojistas em atraso"
    assert corpo["sugestao"]["nome"] == "Cobrar os lojistas em atraso"


def test_resposta_do_modelo_com_dado_pessoal_e_descartada(ambiente, modo_real):
    cpf = cpf_formatado_de_teste()
    resposta_do_modelo = json.dumps({"nome": "Cobrança", "instrucao": f"Cobrar o lojista de CPF {cpf}"})
    com_modelo(ModeloQueReescreve(resposta_do_modelo))

    resposta = interpretar_pela_api(ambiente, "Toda segunda às 9h cobrar os lojistas em atraso")

    assert cpf not in resposta.text
    assert resposta.json()["sugestao"]["instrucao"] == "Cobrar os lojistas em atraso"
