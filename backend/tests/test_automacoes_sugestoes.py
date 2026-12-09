"""As sugestões da tela Automações (`GET /automacoes/sugestoes`): quem recebe, o que vem e se dá para criar a partir delas."""

import pytest
from ferramentas import catalogo, mascara
from mock.regras import AREAS, area_do_cargo

from app import agenda, automacoes, interpretar_automacao, sugestoes_automacao
from app.agentes_do_pedido import AgentesDoPedido
from app.db import SessaoLocal
from app.permissoes import montar_acesso
from app.sugestoes_automacao import MAXIMO_DE_SUGESTOES, MODELOS

from .apoio_automacoes import ADMIN, AUDITOR, GESTOR, cabecalho
from .apoio_ferramentas import CARGOS_COM_FERRAMENTA, FUNCIONARIO_DO_CARGO

CAMPOS = {
    "id", "titulo", "descricao", "nome", "instrucao", "frequencia", "dias_semana", "hora", "agente_id", "agente_nome",
}
MODELO_POR_ID = {modelo.id: modelo for modelo in MODELOS}
COBRANCA = FUNCIONARIO_DO_CARGO["analista_cobranca"]
ATENDENTE = FUNCIONARIO_DO_CARGO["atendente_n1"]


def sugestoes_do_cargo(cargo):
    with SessaoLocal() as sessao:
        return sugestoes_automacao.sugestoes_da_pessoa(sessao, montar_acesso(sessao, FUNCIONARIO_DO_CARGO[cargo]))


def sugestoes_pela_api(ambiente, id_usuario):
    resposta = ambiente.cliente.get("/automacoes/sugestoes", headers=cabecalho(ambiente, id_usuario))
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


# ---------------------------------------------------------------- o que cada cargo recebe
@pytest.mark.parametrize("cargo", CARGOS_COM_FERRAMENTA)
def test_cada_cargo_recebe_de_3_a_6_sugestoes_da_propria_area(banco, cargo):
    sugestoes = sugestoes_do_cargo(cargo)

    assert 3 <= len(sugestoes) <= MAXIMO_DE_SUGESTOES
    assert {MODELO_POR_ID[s["id"]].area for s in sugestoes} == {area_do_cargo(cargo)}
    assert len({s["id"] for s in sugestoes}) == len(sugestoes)


@pytest.mark.parametrize("cargo", CARGOS_COM_FERRAMENTA)
def test_toda_sugestao_traz_so_os_campos_do_contrato_e_serve_para_criar(banco, cargo):
    for sugestao in sugestoes_do_cargo(cargo):
        assert set(sugestao) == CAMPOS
        assert sugestao["nome"] == sugestao["titulo"]
        assert automacoes.validar_nome(sugestao["nome"]) == sugestao["nome"]
        assert automacoes.validar_instrucao(sugestao["instrucao"]) == sugestao["instrucao"]
        agenda.validar(sugestao["frequencia"], sugestao["dias_semana"], sugestao["hora"])
        assert not mascara.contem_dado_pessoal(f"{sugestao['titulo']} {sugestao['descricao']} {sugestao['instrucao']}")


@pytest.mark.parametrize("cargo", CARGOS_COM_FERRAMENTA)
def test_o_agente_da_sugestao_e_executavel_pela_pessoa_e_tem_as_ferramentas_do_pedido(banco, cargo):
    with SessaoLocal() as sessao:
        acesso = montar_acesso(sessao, FUNCIONARIO_DO_CARGO[cargo])
        agentes = AgentesDoPedido(sessao, acesso)
        candidatos, _ = interpretar_automacao.candidatos_executaveis(agentes)
        ferramentas_dos_agentes = {linha.id: set(agentes.ferramentas(linha)) for linha in agentes.linhas}
        nomes = {candidato.id: candidato.nome for candidato in candidatos}
        sugestoes = sugestoes_automacao.sugestoes_da_pessoa(sessao, acesso)

    for sugestao in sugestoes:
        assert nomes[sugestao["agente_id"]] == sugestao["agente_nome"]
        assert ferramentas_dos_agentes[sugestao["agente_id"]] >= set(MODELO_POR_ID[sugestao["id"]].ferramentas)


def test_a_cobranca_recebe_a_sugestao_das_faturas_no_agente_de_cobranca(banco):
    por_id = {s["id"]: s for s in sugestoes_do_cargo("analista_cobranca")}

    assert por_id["cobranca-faturas-vencidas"]["agente_id"] == "ag-cobranca"


def test_quem_nao_alcanca_uma_ferramenta_do_pedido_nao_recebe_a_sugestao(banco):
    ids_do_atendente_n1 = {s["id"] for s in sugestoes_do_cargo("atendente_n1")}
    ids_do_supervisor = {s["id"] for s in sugestoes_do_cargo("supervisor_atendimento")}

    assert ids_do_atendente_n1 < ids_do_supervisor


# ---------------------------------------------------------------- os modelos em si
@pytest.mark.parametrize("modelo", MODELOS, ids=lambda modelo: modelo.id)
def test_todo_modelo_usa_so_ferramentas_ativas_que_uma_automacao_roda(modelo):
    nomes = catalogo.nomes()

    assert modelo.ferramentas and set(modelo.ferramentas) <= set(nomes)
    assert catalogo.ferramentas_para_automacao(modelo.ferramentas) == modelo.ferramentas
    assert modelo.area in AREAS


# ---------------------------------------------------------------- a rota
def test_a_rota_devolve_a_lista_no_formato_do_contrato_e_nao_e_lida_como_id_de_automacao(ambiente):
    sugestoes = sugestoes_pela_api(ambiente, COBRANCA)

    assert 3 <= len(sugestoes) <= MAXIMO_DE_SUGESTOES
    assert all(set(sugestao) == CAMPOS for sugestao in sugestoes)
    assert sugestoes == sugestoes_do_cargo("analista_cobranca")


def test_a_rota_entrega_a_area_de_cada_pessoa(ambiente):
    financeiro = {MODELO_POR_ID[s["id"]].area for s in sugestoes_pela_api(ambiente, COBRANCA)}
    atendimento = {MODELO_POR_ID[s["id"]].area for s in sugestoes_pela_api(ambiente, ATENDENTE)}

    assert (financeiro, atendimento) == ({"financeiro"}, {"atendimento"})


@pytest.mark.parametrize("quem", [ADMIN, AUDITOR, GESTOR])
def test_quem_nao_usa_ferramentas_nao_recebe_sugestoes(ambiente, quem):
    resposta = ambiente.cliente.get("/automacoes/sugestoes", headers=cabecalho(ambiente, quem))

    assert resposta.status_code == 403


def test_sem_token_a_rota_responde_401(ambiente):
    assert ambiente.cliente.get("/automacoes/sugestoes").status_code == 401


def test_toda_sugestao_vira_automacao_pelo_proprio_corpo(ambiente):
    entrada = cabecalho(ambiente, COBRANCA)
    sugestoes = sugestoes_pela_api(ambiente, COBRANCA)

    for sugestao in sugestoes:
        corpo = {campo: sugestao[campo] for campo in ("nome", "agente_id", "instrucao", "frequencia", "dias_semana", "hora")}
        criada = ambiente.cliente.post("/automacoes", json=corpo, headers=entrada)
        assert criada.status_code == 201, criada.text
        assert criada.json()["criada_por"] == "tela"

    assert len(ambiente.cliente.get("/automacoes", headers=entrada).json()) == len(sugestoes)


# ---------------------------------------------------------------- o que a interface espera ao lado
def test_o_agente_geral_aparece_em_agentes_como_da_plataforma_e_sem_area(ambiente):
    agentes = ambiente.cliente.get("/agentes", headers=cabecalho(ambiente, ATENDENTE)).json()

    geral = next(agente for agente in agentes if agente["id"] == "ag-geral")
    assert geral["dono"]["id"] == "plataforma"
    assert geral["area"] is None
