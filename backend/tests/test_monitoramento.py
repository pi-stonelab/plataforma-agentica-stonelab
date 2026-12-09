"""Monitoramento (CONTRATO_API.md §6.5 e `uso_mes` de §4.1): escopo por perfil, somas, erros, alertas e privacidade.

Os dados entram direto nas tabelas que a plataforma já grava (`conversas`, `mensagens`, `uso_modelo`,
`execucoes_ferramenta`, `automacoes`): o monitoramento só lê e calcula, então é isso que se testa.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import models, monitoramento
from app.config import configuracao
from app.datas import em_brasilia
from app.db import Base, SessaoLocal, engine
from app.main import app
from app.permissoes import montar_acesso
from app.registro import custo_simulado
from app.seed import semear, semear_agentes

from .apoio_ferramentas import limpar_estado, mundo_do_mock

SENHA = "senha-de-teste"
ROTAS = ("resumo", "uso-diario", "agentes", "alertas")
SEGREDO_DA_PERGUNTA = "PERGUNTA-QUE-NAO-PODE-VAZAR"
SEGREDO_DA_RESPOSTA = "RESPOSTA-QUE-NAO-PODE-VAZAR"


@pytest.fixture
def cliente():
    limpar_estado()
    mundo_do_mock()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessaoLocal() as sessao:
        semear(sessao, SENHA)
        semear_agentes(sessao)
    with TestClient(app) as cliente:
        yield cliente
    limpar_estado()


def entrar(cliente, id_usuario):
    with SessaoLocal() as sessao:
        email = sessao.get(models.Usuario, id_usuario).email
    token = cliente.post("/auth/login", json={"email": email, "senha": SENHA}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def agora():
    return datetime.now(UTC)


def registrar_resposta(
    sessao,
    usuario,
    agente,
    quando,
    *,
    tipo="final",
    motivo=None,
    tokens=(100, 20),
    latencia_ms=500,
    ferramentas=(),
    origem="chat",
):
    """Uma resposta do agente como a plataforma grava: conversa, duas mensagens, uso do modelo e as ferramentas."""
    sufixo = uuid4().hex[:10]
    conversa_id, execucao_id = f"cv_{sufixo}", f"ex_{sufixo}"
    sessao.add(
        models.Conversa(
            id=conversa_id, usuario_id=usuario, agente_id=agente, origem=origem, criada_em=quando, atualizada_em=quando
        )
    )
    sessao.add(
        models.Mensagem(
            id=f"m1_{sufixo}",
            conversa_id=conversa_id,
            ordem=1,
            autor="usuario",
            texto=SEGREDO_DA_PERGUNTA,
            criada_em=quando - timedelta(seconds=3),
        )
    )
    sessao.add(
        models.Mensagem(
            id=f"m2_{sufixo}",
            conversa_id=conversa_id,
            ordem=2,
            autor="agente",
            texto=SEGREDO_DA_RESPOSTA,
            tipo=tipo,
            motivo=motivo,
            execucao_id=execucao_id,
            criada_em=quando,
        )
    )
    sessao.add(
        models.UsoModelo(
            momento=quando - timedelta(seconds=1),
            usuario_id=usuario,
            conversa_id=conversa_id,
            execucao_id=execucao_id,
            modelo="teste",
            tokens_entrada=tokens[0],
            tokens_saida=tokens[1],
            latencia_ms=latencia_ms,
            custo_simulado=custo_simulado(*tokens),
        )
    )
    for passo, (nome, tipo_erro) in enumerate(ferramentas, start=1):
        sessao.add(
            models.ExecucaoFerramenta(
                momento=quando - timedelta(seconds=2),
                execucao_id=execucao_id,
                passo=passo,
                agente_id=agente,
                ferramenta=nome,
                id_usuario=usuario,
                integracoes=[],
                categorias_dados=[],
                status="erro" if tipo_erro else "ok",
                tipo_erro=tipo_erro,
                duracao_ms=10,
            )
        )
    sessao.commit()
    return execucao_id


def pausar_automacao(sessao, dono, motivo, falhas=3, quando=None):
    sessao.add(
        models.Automacao(
            id=f"au_{uuid4().hex[:10]}",
            dono_id=dono,
            agente_id="ag-atendimento",
            nome="Resumo da manhã",
            instrucao="Resuma os chamados abertos.",
            frequencia="diaria",
            dias_semana=[],
            hora="08:00",
            ativa=False,
            motivo_pausa=motivo,
            falhas_seguidas=falhas,
            proxima_execucao=quando or agora(),
            atualizada_em=quando or agora(),
        )
    )
    sessao.commit()


def ler(cliente, rota, id_usuario, **parametros):
    return cliente.get(f"/monitoramento/{rota}", params=parametros, headers=entrar(cliente, id_usuario))


# ---------------------------------------------------------------- acesso
@pytest.mark.parametrize("rota", ROTAS)
def test_sem_token_e_recusado(cliente, rota):
    assert cliente.get(f"/monitoramento/{rota}").status_code == 401


@pytest.mark.parametrize("rota", ROTAS)
def test_gestor_de_acessos_nao_acompanha_uso(cliente, rota):
    resposta = ler(cliente, rota, "G0001")
    assert resposta.status_code == 403
    assert resposta.json() == {"detail": "Acesso negado."}


@pytest.mark.parametrize("dias", [0, 91, -1, "tres"])
@pytest.mark.parametrize("rota", ["resumo", "uso-diario", "agentes"])
def test_dias_fora_do_intervalo_e_422(cliente, rota, dias):
    assert ler(cliente, rota, "F0001", dias=dias).status_code == 422


def test_dias_padrao_e_30(cliente):
    assert ler(cliente, "resumo", "F0001").json()["dias"] == 30
    assert len(ler(cliente, "uso-diario", "F0001").json()) == 30


# ---------------------------------------------------------------- escopo
def test_colaborador_ve_so_o_proprio_uso(cliente):
    with SessaoLocal() as sessao:
        for minutos in (5, 6):
            registrar_resposta(sessao, "F0001", "ag-atendimento", agora() - timedelta(minutes=minutos))
        registrar_resposta(sessao, "F0004", "ag-atendimento", agora() - timedelta(minutes=7))
    resumo = ler(cliente, "resumo", "F0001").json()
    assert (resumo["escopo"], resumo["rotulo_escopo"]) == ("pessoal", "Seu uso")
    assert resumo["execucoes"] == 2
    assert resumo["chamadas_modelo"] == 2
    lista = ler(cliente, "agentes", "F0001").json()
    assert [(item["agente_id"], item["execucoes"]) for item in lista] == [("ag-atendimento", 2)]


def test_automacao_conta_no_uso_de_quem_a_criou(cliente):
    with SessaoLocal() as sessao:
        registrar_resposta(sessao, "F0001", "ag-atendimento", agora() - timedelta(minutes=5), origem="automacao")
    assert ler(cliente, "resumo", "F0001").json()["execucoes"] == 1


def test_supervisor_ve_os_agentes_da_area_sem_nomear_o_privado_de_outra_pessoa(cliente):
    with SessaoLocal() as sessao:
        for usuario in ("F0001", "F0001", "F0004"):
            registrar_resposta(sessao, usuario, "ag-atendimento", agora() - timedelta(minutes=5))
        registrar_resposta(sessao, "F0001", "ag-chamados", agora() - timedelta(minutes=6))  # privado de F0001
        registrar_resposta(sessao, "F0008", "ag-cobranca", agora() - timedelta(minutes=7))  # outra área
    resumo = ler(cliente, "resumo", "F0006").json()
    assert (resumo["escopo"], resumo["rotulo_escopo"]) == ("area", "Agentes da sua área")
    assert resumo["execucoes"] == 4  # o privado conta no total da área
    lista = ler(cliente, "agentes", "F0006").json()
    assert [(item["agente_id"], item["execucoes"]) for item in lista] == [("ag-atendimento", 3)]


def test_admin_ve_a_plataforma_inteira_mas_so_nomeia_agente_nao_privado(cliente):
    with SessaoLocal() as sessao:
        registrar_resposta(sessao, "F0001", "ag-atendimento", agora() - timedelta(minutes=5))
        registrar_resposta(sessao, "F0001", "ag-chamados", agora() - timedelta(minutes=6))  # privado
        registrar_resposta(sessao, "F0008", "ag-cobranca", agora() - timedelta(minutes=7))  # só convidados
    resumo = ler(cliente, "resumo", "F0013").json()
    assert (resumo["escopo"], resumo["rotulo_escopo"]) == ("plataforma", "Toda a plataforma")
    assert resumo["execucoes"] == 3
    assert resumo["limite_mes"] is None
    nomeados = {item["agente_id"] for item in ler(cliente, "agentes", "F0013").json()}
    assert nomeados == {"ag-atendimento", "ag-cobranca"}


def test_auditor_cai_no_escopo_pessoal(cliente):
    resumo = ler(cliente, "resumo", "F0012").json()
    assert resumo["escopo"] == "pessoal"
    assert resumo["execucoes"] == 0


# ---------------------------------------------------------------- somas
def test_somas_do_resumo_batem_com_o_que_foi_gravado(cliente):
    with SessaoLocal() as sessao:
        registrar_resposta(sessao, "F0001", "ag-atendimento", agora() - timedelta(minutes=5), tokens=(100, 20))
        registrar_resposta(
            sessao, "F0001", "ag-atendimento", agora() - timedelta(minutes=6), tokens=(300, 40), latencia_ms=1500
        )
    resumo = ler(cliente, "resumo", "F0001", dias=7).json()
    assert resumo["dias"] == 7
    assert resumo["execucoes"] == 2
    assert resumo["erros"] == 0
    assert resumo["taxa_erro"] == 0
    assert resumo["chamadas_modelo"] == 2
    assert (resumo["tokens_entrada"], resumo["tokens_saida"]) == (400, 60)
    assert resumo["latencia_media_ms"] == 1000
    assert resumo["custo_periodo"] == pytest.approx(0.0035)  # 400 de entrada a R$ 5 e 60 de saída a R$ 25, por milhão
    assert resumo["gasto_mes"] == pytest.approx(0.0035)
    assert resumo["limite_mes"] == 70.0
    assert "aproximados" in resumo["aviso_custo"]
    assert "R$ 5 por milhão" in resumo["aviso_custo"]
    assert "R$ 25 por milhão" in resumo["aviso_custo"]


def test_sem_uso_tudo_zera_sem_dividir_por_zero(cliente):
    resumo = ler(cliente, "resumo", "F0001").json()
    assert resumo["execucoes"] == 0
    assert resumo["taxa_erro"] == 0
    assert resumo["latencia_media_ms"] == 0
    assert resumo["custo_periodo"] == 0
    assert ler(cliente, "agentes", "F0001").json() == []
    assert all(dia["execucoes"] == 0 and dia["custo"] == 0 for dia in ler(cliente, "uso-diario", "F0001").json())


def test_numeros_crescem_com_cada_resposta_nova(cliente):
    cabecalho = entrar(cliente, "F0001")
    vistos = []
    for _ in range(3):
        vistos.append(cliente.get("/monitoramento/resumo", headers=cabecalho).json()["execucoes"])
        with SessaoLocal() as sessao:
            registrar_resposta(sessao, "F0001", "ag-atendimento", agora() - timedelta(minutes=1))
    assert vistos == [0, 1, 2]


# ---------------------------------------------------------------- o que conta como erro
def test_falha_de_ferramenta_conta_como_erro(cliente):
    with SessaoLocal() as sessao:
        registrar_resposta(sessao, "F0001", "ag-atendimento", agora() - timedelta(minutes=5))
        registrar_resposta(
            sessao,
            "F0001",
            "ag-atendimento",
            agora() - timedelta(minutes=6),
            ferramentas=[("consultar_cliente", "erro_interno"), ("consultar_endereco_cep", None)],
        )
    resumo = ler(cliente, "resumo", "F0001").json()
    assert (resumo["execucoes"], resumo["erros"]) == (2, 1)
    assert resumo["taxa_erro"] == pytest.approx(0.5)


def test_permissao_negada_e_a_barreira_funcionando_e_nao_conta_como_erro(cliente):
    with SessaoLocal() as sessao:
        registrar_resposta(
            sessao, "F0001", "ag-atendimento", agora() - timedelta(minutes=5),
            ferramentas=[("consultar_cliente", "permissao_negada")],
        )
    resumo = ler(cliente, "resumo", "F0001").json()
    assert (resumo["execucoes"], resumo["erros"]) == (1, 0)
    assert ler(cliente, "alertas", "F0001").json() == []


def test_modelo_fora_do_ar_conta_como_erro_mas_outros_limites_nao(cliente):
    with SessaoLocal() as sessao:
        registrar_resposta(sessao, "F0001", "ag-atendimento", agora() - timedelta(minutes=5), tipo="limite", motivo="modelo_indisponivel")
        registrar_resposta(sessao, "F0001", "ag-atendimento", agora() - timedelta(minutes=6), tipo="limite", motivo="max_passos")
        registrar_resposta(sessao, "F0001", "ag-atendimento", agora() - timedelta(minutes=7), tipo="pergunta")
    resumo = ler(cliente, "resumo", "F0001").json()
    assert (resumo["execucoes"], resumo["erros"]) == (3, 1)


# ---------------------------------------------------------------- uso diário
def test_uso_diario_traz_um_item_por_dia_em_ordem_com_zeros(cliente):
    with SessaoLocal() as sessao:
        registrar_resposta(sessao, "F0001", "ag-atendimento", agora() - timedelta(minutes=5), tokens=(100, 20))
    for dias in (7, 30, 90):
        itens = ler(cliente, "uso-diario", "F0001", dias=dias).json()
        assert len(itens) == dias
        assert [item["dia"] for item in itens] == sorted(item["dia"] for item in itens)
        assert sum(item["execucoes"] for item in itens) == 1
        assert sum(item["tokens"] for item in itens) == 120
        assert sum(item["custo"] for item in itens) == pytest.approx(0.001)
        assert set(itens[0]) == {"dia", "custo", "execucoes", "erros", "tokens"}


def test_o_dia_e_o_de_brasilia_e_o_periodo_e_de_dias_inteiros(cliente):
    relogio = datetime(2026, 12, 9, 15, 0, tzinfo=UTC)  # 12h de 09/12 em Brasília
    with SessaoLocal() as sessao:
        # 02:30 UTC ainda é 23:30 do dia 08 em Brasília
        registrar_resposta(sessao, "F0001", "ag-atendimento", datetime(2026, 12, 9, 2, 30, tzinfo=UTC))
        # 02:30 UTC de 03/12 é 23:30 do dia 02: fica fora de 7 dias (03/12 a 09/12) e dentro de 30
        registrar_resposta(sessao, "F0001", "ag-atendimento", datetime(2026, 12, 3, 2, 30, tzinfo=UTC))
        acesso = montar_acesso(sessao, "F0001")
        sete = monitoramento.uso_diario(sessao, acesso, 7, relogio)
        trinta = monitoramento.uso_diario(sessao, acesso, 30, relogio)
        resumo_sete = monitoramento.resumo(sessao, acesso, 7, relogio)
    assert [item["dia"] for item in sete] == [f"2026-12-{dia:02d}" for dia in range(3, 10)]
    assert {item["dia"]: item["execucoes"] for item in sete if item["execucoes"]} == {"2026-12-08": 1}
    assert {item["dia"]: item["execucoes"] for item in trinta if item["execucoes"]} == {
        "2026-12-02": 1,
        "2026-12-08": 1,
    }
    assert resumo_sete["execucoes"] == 1


def test_gasto_do_mes_ignora_o_mes_anterior_mas_o_periodo_de_30_dias_nao(cliente):
    relogio = datetime(2026, 12, 9, 15, 0, tzinfo=UTC)
    with SessaoLocal() as sessao:
        registrar_resposta(sessao, "F0001", "ag-atendimento", datetime(2026, 11, 30, 15, 0, tzinfo=UTC), tokens=(1000, 0))
        registrar_resposta(sessao, "F0001", "ag-atendimento", datetime(2026, 12, 5, 15, 0, tzinfo=UTC), tokens=(2000, 0))
        resumo = monitoramento.resumo(sessao, montar_acesso(sessao, "F0001"), 30, relogio)
    assert resumo["gasto_mes"] == pytest.approx(0.01)
    assert resumo["custo_periodo"] == pytest.approx(0.015)


# ---------------------------------------------------------------- agentes
def test_lista_de_agentes_ordem_saude_area_e_ultimo_uso(cliente):
    with SessaoLocal() as sessao:
        for indice in range(10):  # 2 erros em 10: 20%, acima de 15%
            erro = [("consultar_cliente", "erro_interno")] if indice < 2 else []
            registrar_resposta(sessao, "F0001", "ag-atendimento", agora() - timedelta(minutes=10 + indice), ferramentas=erro)
        for indice in range(4):
            registrar_resposta(sessao, "F0001", "ag-chamados", agora() - timedelta(minutes=30 + indice))
        registrar_resposta(sessao, "F0001", "ag-conciliacao", agora() - timedelta(minutes=50))  # desativado
        registrar_resposta(sessao, "F0001", "ag-geral", agora() - timedelta(minutes=51))
    lista = ler(cliente, "agentes", "F0001").json()
    # mais execuções primeiro; no empate (1 e 1, mesmos tokens), por nome: "Assistente Geral" antes de "Conciliação"
    assert [item["agente_id"] for item in lista] == [
        "ag-atendimento", "ag-chamados", "ag-geral", "ag-conciliacao"
    ]
    atendimento, chamados, geral, conciliacao = lista
    assert (atendimento["saude"], atendimento["taxa_sucesso"], atendimento["area"]) == ("critico", 0.8, "AtendimentoCliente")
    assert (chamados["saude"], chamados["taxa_sucesso"]) == ("saudavel", 1.0)
    assert (conciliacao["saude"], conciliacao["ativo"], conciliacao["area"]) == ("inativo", False, "Financeiro")
    assert geral["area"] is None
    assert atendimento["nome"] == "Assistente de Atendimento"
    assert atendimento["ultimo_uso"] == em_brasilia(agora() - timedelta(minutes=10)).date().isoformat()
    assert set(atendimento) == {
        "agente_id", "nome", "area", "ativo", "execucoes", "taxa_sucesso",
        "latencia_media_ms", "tokens", "custo", "ultimo_uso", "saude",
    }


@pytest.mark.parametrize(
    ("ativo", "taxa", "esperado"),
    [
        (True, 0.0, "saudavel"),
        (True, 0.06, "saudavel"),
        (True, 0.0601, "atencao"),
        (True, 0.15, "atencao"),
        (True, 0.1501, "critico"),
        (False, 0.9, "inativo"),
    ],
)
def test_limites_da_saude_do_agente(ativo, taxa, esperado):
    assert monitoramento.saude_do_agente(ativo, taxa) == esperado


# ---------------------------------------------------------------- alertas
def test_alerta_agrupa_falhas_repetidas_da_mesma_ferramenta(cliente):
    with SessaoLocal() as sessao:
        for minutos in (5, 10):
            registrar_resposta(
                sessao, "F0001", "ag-chamados", agora() - timedelta(minutes=minutos),
                ferramentas=[("consultar_cliente", "integracao_indisponivel")],
            )
        registrar_resposta(  # falha de 30 horas atrás: fora da janela
            sessao, "F0001", "ag-chamados", agora() - timedelta(hours=30),
            ferramentas=[("consultar_cliente", "integracao_indisponivel")],
        )
    alertas = ler(cliente, "alertas", "F0001").json()
    assert len(alertas) == 1
    alerta = alertas[0]
    assert alerta["id"] == "al-ag-chamados-consultar_cliente-integracao_indisponivel"
    assert alerta["nivel"] == "erro"
    assert alerta["agente"] == {"id": "ag-chamados", "nome": "Resumo de Chamados"}
    assert alerta["ocorrencias"] == 2
    assert alerta["falha"].startswith("A integração não respondeu")
    assert alerta["etapa"] == "Passo 1: USAR consultar_cliente"
    assert alerta["o_que_fazer"]
    assert set(alerta) == {"id", "nivel", "agente", "falha", "etapa", "quando", "ocorrencias", "o_que_fazer"}


def test_alerta_do_modelo_fora_do_ar(cliente):
    with SessaoLocal() as sessao:
        registrar_resposta(sessao, "F0001", "ag-chamados", agora() - timedelta(minutes=5), tipo="limite", motivo="modelo_indisponivel")
    (alerta,) = ler(cliente, "alertas", "F0001").json()
    assert (alerta["nivel"], alerta["falha"], alerta["etapa"]) == ("erro", "O modelo não respondeu", "Chamada ao modelo")


def test_alertas_vem_do_mais_grave_para_o_menos_grave(cliente):
    with SessaoLocal() as sessao:
        registrar_resposta(
            sessao, "F0001", "ag-chamados", agora() - timedelta(minutes=30),
            ferramentas=[("consultar_cliente", "integracao_indisponivel")],
        )
        registrar_resposta(
            sessao, "F0001", "ag-chamados", agora() - timedelta(minutes=2),
            ferramentas=[("consultar_cep", "parametro_invalido")],
        )
        registrar_resposta(
            sessao, "F0001", "ag-chamados", agora() - timedelta(minutes=1),
            ferramentas=[("consultar_cep", "nao_encontrado")],
        )
    assert [alerta["nivel"] for alerta in ler(cliente, "alertas", "F0001").json()] == ["erro", "aviso", "info"]


def test_alerta_so_chega_a_quem_pode_ver_o_agente(cliente):
    with SessaoLocal() as sessao:
        registrar_resposta(
            sessao, "F0001", "ag-chamados", agora() - timedelta(minutes=5),  # privado de F0001
            ferramentas=[("consultar_cliente", "erro_interno")],
        )
        registrar_resposta(
            sessao, "F0004", "ag-atendimento", agora() - timedelta(minutes=5),  # público, de F0006
            ferramentas=[("consultar_cliente", "erro_interno")],
        )
    assert [a["agente"]["id"] for a in ler(cliente, "alertas", "F0001").json()] == ["ag-chamados"]
    assert ler(cliente, "alertas", "F0004").json() == []  # quem só usou não é dono
    assert [a["agente"]["id"] for a in ler(cliente, "alertas", "F0006").json()] == ["ag-atendimento"]
    assert [a["agente"]["id"] for a in ler(cliente, "alertas", "F0013").json()] == ["ag-atendimento"]


@pytest.mark.parametrize(
    ("tokens", "nivel", "texto"),
    [(158_000, None, None), (170_000, "aviso", "85%"), (240_000, "erro", "120%")],
)
def test_alerta_do_limite_de_gasto_em_80_e_100_por_cento(cliente, monkeypatch, tokens, nivel, texto):
    monkeypatch.setattr(configuracao, "limite_gasto_colaborador", 1.0)
    with SessaoLocal() as sessao:
        registrar_resposta(sessao, "F0001", "ag-atendimento", agora() - timedelta(minutes=5), tokens=(tokens, 0))
    alertas = ler(cliente, "alertas", "F0001").json()
    if nivel is None:
        assert alertas == []
        return
    (alerta,) = alertas
    assert (alerta["id"], alerta["nivel"], alerta["agente"]) == ("al-limite", nivel, None)
    assert texto in alerta["falha"]
    assert "nada é bloqueado" in alerta["o_que_fazer"]


def test_automacao_pausada_avisa_so_a_dona_e_pausa_manual_nao_avisa(cliente):
    with SessaoLocal() as sessao:
        pausar_automacao(sessao, "F0001", "falhas_seguidas", falhas=3)
        pausar_automacao(sessao, "F0001", "manual")
        pausar_automacao(sessao, "F0001", "concluida")
    (alerta,) = ler(cliente, "alertas", "F0001").json()
    assert alerta["nivel"] == "erro"
    assert alerta["agente"] is None
    assert alerta["ocorrencias"] == 3
    assert '"Resumo da manhã"' in alerta["falha"]
    assert ler(cliente, "alertas", "F0004").json() == []
    assert ler(cliente, "alertas", "F0013").json() == []


# ---------------------------------------------------------------- uso_mes em GET /me
def test_me_traz_o_gasto_e_o_limite_do_mes(cliente):
    with SessaoLocal() as sessao:
        registrar_resposta(sessao, "F0001", "ag-atendimento", agora() - timedelta(minutes=5), tokens=(10_000, 0))
    assert cliente.get("/me", headers=entrar(cliente, "F0001")).json()["uso_mes"] == {"gasto": 0.05, "limite": 70.0}
    assert cliente.get("/me", headers=entrar(cliente, "F0006")).json()["uso_mes"] == {"gasto": 0.0, "limite": 85.0}


@pytest.mark.parametrize("id_usuario", ["F0013", "F0012", "G0001"])
def test_me_sem_limite_nao_traz_uso_mes(cliente, id_usuario):
    assert cliente.get("/me", headers=entrar(cliente, id_usuario)).json()["uso_mes"] is None


def test_limite_zero_desliga_o_limite_do_perfil(cliente, monkeypatch):
    monkeypatch.setattr(configuracao, "limite_gasto_colaborador", 0.0)
    assert cliente.get("/me", headers=entrar(cliente, "F0001")).json()["uso_mes"] is None
    assert ler(cliente, "resumo", "F0001").json()["limite_mes"] is None


def test_limite_vem_da_configuracao(cliente, monkeypatch):
    monkeypatch.setattr(configuracao, "limite_gasto_supervisor", 55.5)
    assert cliente.get("/me", headers=entrar(cliente, "F0006")).json()["uso_mes"]["limite"] == 55.5


# ---------------------------------------------------------------- privacidade (LGPD)
@pytest.mark.parametrize("id_usuario", ["F0001", "F0006", "F0013"])
def test_nenhuma_resposta_traz_texto_de_conversa(cliente, id_usuario):
    with SessaoLocal() as sessao:
        registrar_resposta(
            sessao, "F0001", "ag-atendimento", agora() - timedelta(minutes=5),
            ferramentas=[("consultar_cliente", "erro_interno")],
        )
        registrar_resposta(sessao, "F0001", "ag-chamados", agora() - timedelta(minutes=6), tipo="limite", motivo="tempo")
    corpos = [ler(cliente, rota, id_usuario).text for rota in ROTAS]
    for corpo in corpos:
        assert SEGREDO_DA_PERGUNTA not in corpo
        assert SEGREDO_DA_RESPOSTA not in corpo
