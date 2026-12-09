"""criar_automacao em duas fases: o agente monta a prévia e só a confirmação de quem pediu cria a automação.

A ferramenta não conhece o back-end: ela fala com o encaixe `automacoes_da_plataforma`, que aqui é trocado por funções
falsas. O que o back-end faz por trás do encaixe está em `test_automacoes_chat.py`.
"""

import json

import pytest
from ferramentas import automacoes_da_plataforma as encaixe
from ferramentas import catalogo, confirmacoes, governanca

from .apoio_conectores import cpf_formatado_de_teste
from .apoio_ferramentas import (
    CARGOS_COM_FERRAMENTA,
    CARGOS_TRANSVERSAIS,
    FUNCIONARIO_DO_CARGO,
    limpar_estado,
    mundo_do_mock,
    usuario_do_diretorio,
)

CRIAR = "criar_automacao"
ID_DA_AUTOMACAO = "au_" + "a1" * 16
AGENTE_DA_CONVERSA = "ag-atendimento"
EXECUCAO = "exec-de-teste"
PEDIDO = {"pedido": "Liste os chamados abertos do lojista M00001.", "quando": "toda segunda às 9h"}
ENTENDIDO = {
    "nome": "Chamados do lojista M00001",
    "agente_nome": "Assistente de Atendimento",
    "frequencia": "semanal",
    "dias_semana": [0],
    "hora": "09:00",
    "agenda_texto": "Toda segunda às 09:00",
    "deducoes": [],
}
CONTEXTO = {"execucao_id": EXECUCAO, "agente_id": AGENTE_DA_CONVERSA}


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
def chamadas():
    """Liga o encaixe a funções falsas que guardam o que receberam."""
    anotadas = {"interpretar": [], "criar": []}

    def interpretar(*argumentos):
        anotadas["interpretar"].append(argumentos)
        return dict(ENTENDIDO)

    def criar(*argumentos):
        anotadas["criar"].append(argumentos)
        return {"id": ID_DA_AUTOMACAO, "agenda_texto": ENTENDIDO["agenda_texto"]}

    encaixe.ligar(interpretar, criar)
    return anotadas


def preparar(usuario, argumentos=PEDIDO, contexto=CONTEXTO, agente=(CRIAR,)):
    return catalogo.executar(CRIAR, argumentos, usuario, agente, contexto)


def cartao(usuario):
    return confirmacoes.confirmacao_da_execucao(EXECUCAO, usuario)


# --- a ficha -------------------------------------------------------------------------------------
def test_a_ficha_e_de_escrita_em_duas_fases_sem_categoria_de_dado():
    ficha = catalogo.carregar()[CRIAR]
    assert (ficha.area, ficha.acesso, ficha.nivel_minimo, ficha.areas_permitidas) == (
        "plataforma", "escrita", "N1", ("todas",)
    )
    assert (ficha.categorias_dados, ficha.sensibilidade, ficha.status, ficha.titulo) == (
        (), "interna", "ativa", "Criar automação"
    )
    assert CRIAR in governanca.ESCRITA_COM_CONFIRMACAO
    assert ficha.age_ao_executar is False


@pytest.mark.parametrize("cargo", CARGOS_COM_FERRAMENTA)
def test_todo_cargo_com_ferramenta_alcanca(engine, cargo):
    pessoa = usuario_do_diretorio(engine, FUNCIONARIO_DO_CARGO[cargo])
    assert catalogo.ferramentas_liberadas(pessoa, (CRIAR,)) == [CRIAR]


@pytest.mark.parametrize("cargo", CARGOS_TRANSVERSAIS)
def test_auditor_e_admin_nao_alcancam(engine, cargo):
    pessoa = usuario_do_diretorio(engine, FUNCIONARIO_DO_CARGO[cargo])
    assert catalogo.ferramentas_liberadas(pessoa, (CRIAR,)) == []


def test_automacao_nao_recebe_a_ferramenta_de_criar_automacao():
    nomes = ("consultar_cliente", CRIAR, "enviar_email", "abrir_chamado")
    assert catalogo.ferramentas_para_automacao(nomes) == ("consultar_cliente", "enviar_email", "abrir_chamado")


# --- fase 1: a prévia ----------------------------------------------------------------------------
def test_previa_mostra_nome_agente_quando_e_o_que_faz_e_nao_cria_nada(ana, chamadas):
    resposta = preparar(ana)

    assert resposta["status"] == "ok"
    assert resposta["dados"]["situacao"] == "aguardando_confirmacao"
    assert chamadas["criar"] == []
    previa = cartao(ana)
    assert previa["ferramenta"] == CRIAR and previa["titulo"] == "Criar automação"
    assert previa["campos"] == [
        {"rotulo": "Nome", "valor": "Chamados do lojista M00001"},
        {"rotulo": "Agente", "valor": "Assistente de Atendimento"},
        {"rotulo": "Quando", "valor": "Toda segunda às 09:00"},
        {"rotulo": "O que faz", "valor": PEDIDO["pedido"]},
    ]
    assert previa["aviso"] is None


def test_o_back_end_recebe_pessoa_agente_da_conversa_e_o_texto_da_pessoa(ana, chamadas):
    preparar(ana, {**PEDIDO, "nome": "Meus chamados"})
    assert chamadas["interpretar"] == [
        (ana.id_usuario, AGENTE_DA_CONVERSA, PEDIDO["pedido"], PEDIDO["quando"], "Meus chamados")
    ]


def test_sem_nome_o_back_end_decide_o_nome(ana, chamadas):
    preparar(ana)
    assert chamadas["interpretar"][0][4] is None


def test_o_agente_da_automacao_e_o_da_conversa_e_o_modelo_nao_o_escolhe(ana, chamadas):
    escolhido_pelo_modelo = preparar(ana, {**PEDIDO, "agente_id": "ag-cobranca"})
    assert escolhido_pelo_modelo["tipo_erro"] == "parametro_invalido"
    assert chamadas["interpretar"] == []


def test_sem_agente_no_contexto_a_ferramenta_nao_inventa_um(ana, chamadas):
    preparar(ana, contexto={"execucao_id": EXECUCAO})
    assert chamadas["interpretar"][0][1] is None


def test_com_deducao_a_previa_mostra_o_que_foi_deduzido_e_manda_conferir_a_agenda(ana):
    deducoes = ["Você não disse o horário: usei 09:00.", "Você não disse o dia da semana: usei segunda."]
    encaixe.ligar(lambda *_: {**ENTENDIDO, "deducoes": deducoes}, lambda *_: None)

    resposta = preparar(ana)

    assert resposta["dados"]["aviso"] == "Confira a agenda: eu deduzi parte dela."
    previa = cartao(ana)
    assert previa["campos"][-1] == {"rotulo": "Deduzi", "valor": " ".join(deducoes)}
    assert previa["aviso"] == "Confira a agenda: eu deduzi parte dela."


@pytest.mark.parametrize("campo", ["pedido", "quando", "nome"])
def test_dado_pessoal_e_recusado_com_mensagem_fixa_que_nao_repete_o_dado(ana, chamadas, campo):
    cpf = cpf_formatado_de_teste()
    email = "maria" + "@" + "exemplo" + ".example"
    telefone = "(21) 98765-" + "4321"
    for dado in (cpf, email, telefone):
        resposta = preparar(ana, {**PEDIDO, "nome": "Meus chamados", campo: f"Cobrar {dado}"})
        assert (resposta["status"], resposta["tipo_erro"]) == ("erro", "parametro_invalido")
        assert resposta["mensagem"] == encaixe.MENSAGEM_DADO_PESSOAL
        assert dado not in json.dumps(resposta)
    assert chamadas["interpretar"] == [] and confirmacoes.pendentes(ana) == []


def test_codigo_de_lojista_nao_e_dado_pessoal(ana, chamadas):
    assert preparar(ana, {**PEDIDO, "pedido": "Veja o M00001, o M00013 e o M00003."})["status"] == "ok"


@pytest.mark.parametrize("mudanca", [{"pedido": "i" * 1001}, {"quando": "q" * 201}, {"nome": "n" * 81}])
def test_texto_acima_do_limite_e_parametro_invalido(ana, chamadas, mudanca):
    assert preparar(ana, {**PEDIDO, **mudanca})["tipo_erro"] == "parametro_invalido"
    assert chamadas["interpretar"] == []


def test_faltando_o_quando_a_ferramenta_pede_o_parametro(ana, chamadas):
    resposta = preparar(ana, {"pedido": PEDIDO["pedido"]})
    assert (resposta["tipo_erro"], resposta["mensagem"]) == ("parametro_invalido", "Falta o parâmetro quando.")


def test_sem_o_encaixe_ligado_responde_integracao_indisponivel_com_mensagem_fixa(ana):
    resposta = preparar(ana)  # nenhum encaixe: o back-end não ligou
    assert (resposta["status"], resposta["tipo_erro"]) == ("erro", "integracao_indisponivel")
    assert resposta["mensagem"] == encaixe.MENSAGEM_SEM_ENCAIXE
    assert confirmacoes.pendentes(ana) == []


@pytest.mark.parametrize("tipo", ["parametro_invalido", "permissao_negada", "integracao_indisponivel"])
def test_a_recusa_do_back_end_vira_o_erro_da_ferramenta_com_a_mesma_mensagem(ana, tipo):
    def recusa(*_):
        raise encaixe.AutomacaoRecusada("Você já tem 10 automações ativas.", tipo)

    encaixe.ligar(recusa, lambda *_: None)

    resposta = preparar(ana)

    assert (resposta["tipo_erro"], resposta["mensagem"]) == (tipo, "Você já tem 10 automações ativas.")
    assert confirmacoes.pendentes(ana) == []


# --- fase 2: a confirmação -----------------------------------------------------------------------
def test_confirmar_cria_pelo_encaixe_com_o_que_a_previa_mostrou_e_devolve_o_id(ana, chamadas):
    confirmacao_id = preparar(ana)["dados"]["confirmacao_id"]

    resposta = confirmacoes.confirmar(confirmacao_id, ana)

    assert resposta["status"] == "ok"
    assert resposta["mensagem"] == (
        'Pronto. A automação "Chamados do lojista M00001" vai rodar toda segunda às 09:00. '
        "Ela aparece em Automações."
    )
    assert resposta["dados"]["automacao_id"] == ID_DA_AUTOMACAO
    assert chamadas["criar"] == [
        (
            ana.id_usuario,
            AGENTE_DA_CONVERSA,
            {
                "nome": "Chamados do lojista M00001",
                "instrucao": PEDIDO["pedido"],
                "frequencia": "semanal",
                "dias_semana": [0],
                "hora": "09:00",
                "data": None,
                "envio": None,
            },
        )
    ]
    assert confirmacoes.confirmar(confirmacao_id, ana)["tipo_erro"] == "nao_encontrado"  # uso único
    assert len(chamadas["criar"]) == 1


def test_cancelar_nao_cria_nada(ana, chamadas):
    confirmacao_id = preparar(ana)["dados"]["confirmacao_id"]
    assert confirmacoes.cancelar(confirmacao_id, ana)["dados"]["situacao"] == "cancelada"
    assert chamadas["criar"] == []


def test_outra_pessoa_nao_confirma(engine, ana, chamadas):
    confirmacao_id = preparar(ana)["dados"]["confirmacao_id"]
    supervisor = usuario_do_diretorio(engine, FUNCIONARIO_DO_CARGO["supervisor_atendimento"])
    assert confirmacoes.confirmar(confirmacao_id, supervisor)["tipo_erro"] == "nao_encontrado"
    assert chamadas["criar"] == []


def test_o_registro_guarda_so_o_id_da_automacao_e_nunca_o_texto_da_pessoa(ana, chamadas):
    confirmacao_id = preparar(ana, {**PEDIDO, "nome": "Meus chamados"})["dados"]["confirmacao_id"]
    confirmacoes.confirmar(confirmacao_id, ana)

    registros = [r for r in governanca.REGISTROS if r["ferramenta"] == CRIAR]

    assert [r["status"] for r in registros] == ["iniciada", "ok", "iniciada", "ok"]
    assert [r["referencia_externa"] for r in registros] == [None, None, None, ID_DA_AUTOMACAO]
    texto = json.dumps(registros)
    assert PEDIDO["pedido"] not in texto and PEDIDO["quando"] not in texto and "Meus chamados" not in texto


def test_recusa_que_pode_passar_deixa_a_previa_valendo(ana):
    """O limite de 10 ativas pode abrir vaga (a pessoa pausa uma): a mesma prévia confirma depois, sem pedir outra."""

    def criar_sem_vaga(*_):
        raise encaixe.AutomacaoRecusada("Você já tem 10 automações ativas. Pause uma para ativar outra.")

    encaixe.ligar(lambda *_: dict(ENTENDIDO), criar_sem_vaga)
    confirmacao_id = preparar(ana)["dados"]["confirmacao_id"]

    resposta = confirmacoes.confirmar(confirmacao_id, ana)

    assert (resposta["status"], resposta["tipo_erro"]) == ("erro", "parametro_invalido")
    assert resposta["mensagem"].startswith("Você já tem 10 automações ativas.")
    assert [p["confirmacao_id"] for p in confirmacoes.pendentes(ana)] == [confirmacao_id]


def test_perda_de_acesso_ao_agente_encerra_a_previa(ana):
    def criar_sem_acesso(*_):
        raise encaixe.AutomacaoRecusada("Você não pode usar o agente desta conversa.", "permissao_negada")

    encaixe.ligar(lambda *_: dict(ENTENDIDO), criar_sem_acesso)
    confirmacao_id = preparar(ana)["dados"]["confirmacao_id"]

    resposta = confirmacoes.confirmar(confirmacao_id, ana)

    assert (resposta["status"], resposta["tipo_erro"]) == ("erro", "permissao_negada")
    assert confirmacoes.pendentes(ana) == []
