"""Ferramentas que olham a carteira inteira (listar_clientes, resumir_carteira, listar_chamados_abertos,
listar_liquidacoes_com_falha): escopo por cargo, páginas, filtros e janela de dias. Mundo do mock de verdade, em memória."""

import pytest
from ferramentas.base import MENSAGEM_TERCEIROS

from .apoio_bloco_c import chamar, dados_de, resultado, usuario
from .apoio_ferramentas import limpar_estado, mundo_do_mock

OK = ("ok", None)
INVALIDO = ("erro", "parametro_invalido")
NEGADA = ("erro", "permissao_negada")
BLOQUEADA = ("erro", "ferramenta_inexistente")
CARGOS_DE_TODAS_AS_CARTEIRAS = ("supervisor_atendimento", "analista_cobranca", "coordenador_financeiro")
CARGOS_DA_CARTEIRA_DO_TIME = ("atendente_n1", "especialista_n2")


@pytest.fixture(scope="module")
def engine():
    return mundo_do_mock()


@pytest.fixture(autouse=True)
def estado_limpo(engine):
    limpar_estado()
    yield
    limpar_estado()


def codigos(lojistas):
    return [lojista["codigo"] for lojista in lojistas]


# --- listar_clientes ----------------------------------------------------------------------------


@pytest.mark.parametrize("cargo", CARGOS_DE_TODAS_AS_CARTEIRAS)
def test_listar_clientes_traz_todas_as_carteiras_a_quem_enxerga_todas(engine, cargo):
    dados = dados_de(chamar("listar_clientes", {"limite": 50}, usuario(engine, cargo)))
    assert dados["total_encontrado"] == 20 and len(dados["lojistas"]) == 20 and dados["truncado"] is False
    assert {lojista["carteira"] for lojista in dados["lojistas"]} == {"varejo", "pme", "contas_chave"}


@pytest.mark.parametrize("cargo", CARGOS_DA_CARTEIRA_DO_TIME)
def test_listar_clientes_so_traz_a_carteira_do_time(engine, cargo):
    pessoa = usuario(engine, cargo)
    dados = dados_de(chamar("listar_clientes", {"limite": 50}, pessoa))
    assert {lojista["carteira"] for lojista in dados["lojistas"]} == set(pessoa.carteiras)
    assert dados["total_encontrado"] < 20


def test_listar_clientes_nao_vaza_carteira_de_fora_nem_pelo_filtro(engine):
    resposta = chamar("listar_clientes", {"carteira_do_lojista": "contas_chave"}, usuario(engine, "atendente_n1"))
    assert resultado(resposta) == OK
    assert dados_de(resposta)["lojistas"] == [] and dados_de(resposta)["total_encontrado"] == 0


def test_listar_clientes_pagina_sem_repetir_nem_perder_ninguem(engine):
    pessoa = usuario(engine, "analista_cobranca")
    primeira = dados_de(chamar("listar_clientes", {"limite": 8, "pagina": 1}, pessoa))
    segunda = dados_de(chamar("listar_clientes", {"limite": 8, "pagina": 2}, pessoa))
    terceira = dados_de(chamar("listar_clientes", {"limite": 8, "pagina": 3}, pessoa))
    assert [primeira["truncado"], segunda["truncado"], terceira["truncado"]] == [True, True, False]
    juntos = codigos(primeira["lojistas"]) + codigos(segunda["lojistas"]) + codigos(terceira["lojistas"])
    assert len(juntos) == 20 == len(set(juntos))
    nomes = [lojista["nome_fantasia"] for pagina in (primeira, segunda, terceira) for lojista in pagina["lojistas"]]
    assert nomes == sorted(nomes)


def test_listar_clientes_pagina_alem_do_fim_vem_vazia(engine):
    dados = dados_de(chamar("listar_clientes", {"limite": 50, "pagina": 2}, usuario(engine, "analista_cobranca")))
    assert dados["lojistas"] == [] and dados["total_encontrado"] == 20 and dados["truncado"] is False


def test_listar_clientes_filtra_por_carteira_e_uf_sem_diferenciar_caixa(engine):
    pessoa = usuario(engine, "analista_cobranca")
    pme = dados_de(chamar("listar_clientes", {"carteira_do_lojista": "PME"}, pessoa))
    assert {lojista["carteira"] for lojista in pme["lojistas"]} == {"pme"} and pme["total_encontrado"] == 3
    uf = pme["lojistas"][0]["uf"]
    por_uf = dados_de(chamar("listar_clientes", {"uf": uf.lower(), "limite": 50}, pessoa))
    assert por_uf["lojistas"] and {lojista["uf"] for lojista in por_uf["lojistas"]} == {uf}


def test_listar_clientes_filtra_por_situacao(engine):
    pessoa = usuario(engine, "analista_cobranca")
    assert dados_de(chamar("listar_clientes", {"situacao": "ativo", "limite": 50}, pessoa))["total_encontrado"] == 20
    assert dados_de(chamar("listar_clientes", {"situacao": "bloqueado"}, pessoa))["lojistas"] == []


@pytest.mark.parametrize(
    "argumentos",
    [{"situacao": "talvez"}, {"carteira_do_lojista": "todas"}, {"limite": 0}, {"limite": 51}, {"pagina": 0}, {"pagina": 101}],
)
def test_listar_clientes_recusa_filtro_e_pagina_fora_do_intervalo(engine, argumentos):
    assert resultado(chamar("listar_clientes", argumentos, usuario(engine, "analista_cobranca"))) == INVALIDO


def test_listar_clientes_marca_o_nome_fantasia_como_dado_de_terceiros(engine):
    resposta = chamar("listar_clientes", {}, usuario(engine, "analista_cobranca"))
    assert resposta["mensagem"] == MENSAGEM_TERCEIROS and "conteudo_de_terceiros" in resposta["dados"]


@pytest.mark.parametrize("cargo", ("auditor_compliance", "admin_plataforma"))
def test_listar_clientes_nao_vale_para_cargo_sem_area(engine, cargo):
    assert resultado(chamar("listar_clientes", {}, usuario(engine, cargo))) in (NEGADA, BLOQUEADA)


# --- resumir_carteira ----------------------------------------------------------------------------


@pytest.mark.parametrize("cargo", CARGOS_DE_TODAS_AS_CARTEIRAS + CARGOS_DA_CARTEIRA_DO_TIME)
def test_resumo_bate_com_a_lista_do_mesmo_escopo(engine, cargo):
    pessoa = usuario(engine, cargo)
    resumo = dados_de(chamar("resumir_carteira", {}, pessoa))
    lista = dados_de(chamar("listar_clientes", {"limite": 50}, pessoa))
    assert resumo["total"] == lista["total_encontrado"] == sum(resumo["por_carteira"].values())
    assert resumo["total"] == sum(resumo["por_situacao"].values()) == sum(resumo["por_porte"].values())
    assert set(resumo["por_carteira"]) == {lojista["carteira"] for lojista in lista["lojistas"]}


def test_resumo_nao_traz_nome_nem_codigo_de_lojista(engine):
    resposta = chamar("resumir_carteira", {}, usuario(engine, "analista_cobranca"))
    assert set(resposta["dados"]) == {"total", "por_situacao", "por_carteira", "por_porte"}
    assert "mensagem" not in resposta or resposta["mensagem"] != MENSAGEM_TERCEIROS


# --- listar_chamados_abertos ---------------------------------------------------------------------


def test_chamados_abertos_respeitam_o_escopo_e_nao_trazem_resolvidos(engine):
    time = dados_de(chamar("listar_chamados_abertos", {"limite": 50}, usuario(engine, "atendente_n1")))
    todos = dados_de(chamar("listar_chamados_abertos", {"limite": 50}, usuario(engine, "supervisor_atendimento")))
    assert time["total_encontrado"] < todos["total_encontrado"]
    assert {chamado["situacao"] for chamado in todos["chamados"]} <= {
        "novo", "em_atendimento", "aguardando_lojista", "aguardando_area_interna",
    }
    assert set(codigos_dos_chamados(time)) <= set(codigos_dos_chamados(todos))


def codigos_dos_chamados(dados):
    return [chamado["codigo"] for chamado in dados["chamados"]]


def test_chamados_abertos_vem_pelo_prazo_e_sem_texto_livre(engine):
    dados = dados_de(chamar("listar_chamados_abertos", {"limite": 50}, usuario(engine, "supervisor_atendimento")))
    prazos = [chamado["prazo_em"] for chamado in dados["chamados"]]
    assert prazos == sorted(prazos)
    assert "id_cliente" in dados["chamados"][0] and "id_lojista" not in dados["chamados"][0]
    assert not {"resumo", "texto", "mensagem"} & set(dados["chamados"][0])


def test_chamados_abertos_filtra_por_prazo_estourado_e_prioridade(engine):
    pessoa = usuario(engine, "supervisor_atendimento")
    atrasados = dados_de(chamar("listar_chamados_abertos", {"prazo": "estourado", "limite": 50}, pessoa))
    assert all(chamado["prazo_estourado"] for chamado in atrasados["chamados"])
    altas = dados_de(chamar("listar_chamados_abertos", {"prioridade": "ALTA", "limite": 50}, pessoa))
    assert {chamado["prioridade"] for chamado in altas["chamados"]} <= {"alta"}


def test_chamados_abertos_pagina_sem_repetir(engine):
    pessoa = usuario(engine, "supervisor_atendimento")
    todos = dados_de(chamar("listar_chamados_abertos", {"limite": 50}, pessoa))
    primeira = dados_de(chamar("listar_chamados_abertos", {"limite": 4, "pagina": 1}, pessoa))
    segunda = dados_de(chamar("listar_chamados_abertos", {"limite": 4, "pagina": 2}, pessoa))
    assert primeira["truncado"] is True
    assert codigos_dos_chamados(primeira) + codigos_dos_chamados(segunda) == codigos_dos_chamados(todos)[:8]


@pytest.mark.parametrize(
    "argumentos", [{"prioridade": "urgente"}, {"situacao": "fechado"}, {"prazo": "amanha"}, {"categoria": "Outra"}]
)
def test_chamados_abertos_recusa_filtro_fora_da_lista(engine, argumentos):
    resposta = chamar("listar_chamados_abertos", argumentos, usuario(engine, "supervisor_atendimento"))
    assert resultado(resposta) == INVALIDO


def test_chamados_abertos_nao_vale_para_o_financeiro(engine):
    assert resultado(chamar("listar_chamados_abertos", {}, usuario(engine, "analista_cobranca"))) == BLOQUEADA


# --- listar_liquidacoes_com_falha ----------------------------------------------------------------


def test_liquidacoes_com_falha_trazem_so_falha_ou_devolucao_com_o_lojista(engine):
    dados = dados_de(chamar("listar_liquidacoes_com_falha", {}, usuario(engine, "coordenador_financeiro")))
    assert dados["total_encontrado"] >= 1
    for liquidacao in dados["liquidacoes"]:
        assert liquidacao["situacao"] in ("falhou", "devolvida") and liquidacao["motivo_falha"]
        assert liquidacao["id_cliente"].startswith("M") and liquidacao["valor"].startswith("R$")
    datas = [liquidacao["data"] for liquidacao in dados["liquidacoes"]]
    assert datas == sorted(datas, reverse=True)


def test_liquidacoes_com_falha_do_atendente_so_olham_a_carteira_do_time(engine):
    time = dados_de(chamar("listar_liquidacoes_com_falha", {}, usuario(engine, "atendente_n1")))
    todas = dados_de(chamar("listar_liquidacoes_com_falha", {}, usuario(engine, "coordenador_financeiro")))
    ids_do_time = {liquidacao["id_liquidacao"] for liquidacao in time["liquidacoes"]}
    assert ids_do_time <= {liquidacao["id_liquidacao"] for liquidacao in todas["liquidacoes"]}
    assert time["janela_dias"] == 90 and todas["janela_dias"] is None


def test_liquidacoes_com_falha_negam_periodo_fora_da_janela_do_cargo(engine):
    resposta = chamar(
        "listar_liquidacoes_com_falha", {"data_inicio": "2025-01-01", "data_fim": "2025-01-31"}, usuario(engine, "atendente_n1")
    )
    assert resultado(resposta) == NEGADA


@pytest.mark.parametrize(
    "argumentos", [{"data_inicio": "2026-10-10", "data_fim": "2026-10-01"}, {"limite": 51}, {"pagina": 0}]
)
def test_liquidacoes_com_falha_recusam_pedido_invalido(engine, argumentos):
    resposta = chamar("listar_liquidacoes_com_falha", argumentos, usuario(engine, "coordenador_financeiro"))
    assert resultado(resposta) == INVALIDO
