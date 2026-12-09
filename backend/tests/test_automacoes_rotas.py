"""As rotas de automações (CONTRATO_API.md, §6.7): CRUD, quem pode, limites, dado pessoal, rodar agora, pendências e a
retomada pela conversa. O modelo segue um roteiro e o agendador roda na hora (`apoio_automacoes.py`)."""

from datetime import UTC, datetime, timedelta

import pytest
from ferramentas import confirmacoes, diretorio
from sqlalchemy import select

from app import automacoes, models
from app.db import SessaoLocal

from .apoio_automacoes import (
    ADMIN,
    AUDITOR,
    GESTOR,
    SUPERVISOR,
    cabecalho,
    corpo_da_automacao,
    final,
    pergunta,
)
from .apoio_conectores import cpf_formatado_de_teste
from .test_conversas import roteiro_abrir_chamado

OUTRA_PESSOA = "F0002"
PERFIS_SEM_FERRAMENTAS = (ADMIN, AUDITOR, GESTOR)
MENSAGEM_DADO_PESSOAL = automacoes.MENSAGEM_DADO_PESSOAL


def criar(ambiente, id_usuario="F0001", **mudancas):
    resposta = ambiente.cliente.post(
        "/automacoes", json=corpo_da_automacao(**mudancas), headers=cabecalho(ambiente, id_usuario)
    )
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


def rodar_agora(ambiente, automacao_id, id_usuario="F0001"):
    return ambiente.cliente.post(f"/automacoes/{automacao_id}/rodar", headers=cabecalho(ambiente, id_usuario))


def ver(ambiente, automacao_id, id_usuario="F0001"):
    resposta = ambiente.cliente.get(f"/automacoes/{automacao_id}", headers=cabecalho(ambiente, id_usuario))
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def pendencias(ambiente, id_usuario="F0001"):
    resposta = ambiente.cliente.get("/automacoes/pendencias", headers=cabecalho(ambiente, id_usuario))
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def linhas(tabela, *condicoes):
    with SessaoLocal() as sessao:
        return list(sessao.scalars(select(tabela).where(*condicoes)))


# ---------------------------------------------------------------- criar, listar e ver
def test_criar_devolve_a_automacao_no_formato_do_contrato(ambiente):
    automacao = criar(ambiente)

    assert automacao["id"].startswith("au_")
    assert {
        "nome": "Chamados de segunda",
        "agente_id": "ag-atendimento",
        "agente_nome": "Assistente de Atendimento",
        "frequencia": "semanal",
        "dias_semana": [0],
        "hora": "09:00",
        "agenda_texto": "Toda segunda às 09:00",
        "ativa": True,
        "motivo_pausa": None,
        "falhas_seguidas": 0,
        "ultima_execucao": None,
        "pendencias": 0,
        "criada_por": "tela",
    }.items() <= automacao.items()
    assert automacao["proxima_execucao"].endswith("-03:00")
    assert datetime.fromisoformat(automacao["proxima_execucao"]) > datetime.now(UTC)
    assert automacao["criada_em"].endswith("-03:00")


def test_a_automacao_nao_traz_custo_nem_retorno_nem_tempo_economizado(ambiente):
    """Custo e retorno são do Monitoramento; o corpo antigo com minutos é aceito e o campo, ignorado."""
    resposta = ambiente.cliente.post(
        "/automacoes", json=corpo_da_automacao(minutos_economizados=30), headers=cabecalho(ambiente)
    )
    assert resposta.status_code == 201, resposta.text
    criada = resposta.json()
    da_lista = ambiente.cliente.get("/automacoes", headers=cabecalho(ambiente)).json()[0]
    for automacao in (criada, ver(ambiente, criada["id"]), da_lista):
        assert {"minutos_economizados", "custo", "retorno"}.isdisjoint(automacao)


def test_listar_traz_so_as_do_dono_da_mais_nova_para_a_mais_antiga(ambiente):
    primeira = criar(ambiente, nome="Primeira")
    segunda = criar(ambiente, nome="Segunda")
    criar(ambiente, id_usuario=OUTRA_PESSOA, nome="De outra pessoa")

    lista = ambiente.cliente.get("/automacoes", headers=cabecalho(ambiente)).json()

    assert [a["id"] for a in lista] == [segunda["id"], primeira["id"]]


def test_detalhe_traz_as_ultimas_execucoes(ambiente):
    automacao = criar(ambiente)
    with SessaoLocal() as sessao:
        for passo in range(25):
            sessao.add(
                models.AutomacaoExecucao(
                    id=f"ae_{passo:02d}",
                    automacao_id=automacao["id"],
                    execucao_id=f"exec{passo:02d}",
                    origem="agenda",
                    situacao="concluida",
                    inicio=datetime.now(UTC) - timedelta(hours=25 - passo),
                )
            )
        sessao.commit()

    detalhe = ver(ambiente, automacao["id"])

    assert len(detalhe["execucoes"]) == 20
    assert detalhe["execucoes"][0]["id"] == "ae_24"  # a mais recente primeiro
    assert {"id", "automacao_id", "conversa_id", "origem", "situacao", "motivo", "inicio", "fim"} == set(
        detalhe["execucoes"][0]
    )
    assert detalhe["ultima_execucao"]["id"] == "ae_24"


def test_criada_pausada_nao_tem_proxima_execucao(ambiente):
    automacao = criar(ambiente, ativa=False)
    assert (automacao["ativa"], automacao["motivo_pausa"], automacao["proxima_execucao"]) == (False, "manual", None)


# ---------------------------------------------------------------- quem pode
@pytest.mark.parametrize("id_usuario", PERFIS_SEM_FERRAMENTAS)
def test_perfis_sem_ferramentas_recebem_403_generico_em_todas_as_rotas(ambiente, id_usuario):
    automacao = criar(ambiente)
    entrada = cabecalho(ambiente, id_usuario)
    chamadas = (
        ambiente.cliente.get("/automacoes", headers=entrada),
        ambiente.cliente.post("/automacoes", json=corpo_da_automacao(), headers=entrada),
        ambiente.cliente.get("/automacoes/pendencias", headers=entrada),
        ambiente.cliente.post("/automacoes/interpretar", json={"frase": "todo dia"}, headers=entrada),
        ambiente.cliente.get("/automacoes/destinos", headers=entrada),
        ambiente.cliente.get(f"/automacoes/{automacao['id']}", headers=entrada),
        ambiente.cliente.patch(f"/automacoes/{automacao['id']}", json={"nome": "X"}, headers=entrada),
        ambiente.cliente.delete(f"/automacoes/{automacao['id']}", headers=entrada),
        ambiente.cliente.post(f"/automacoes/{automacao['id']}/rodar", headers=entrada),
    )
    assert [c.status_code for c in chamadas] == [403] * 9
    assert {c.json()["detail"] for c in chamadas} == {"Acesso negado."}


def test_sem_token_responde_401(ambiente):
    assert ambiente.cliente.get("/automacoes").status_code == 401
    assert ambiente.cliente.post("/automacoes/interpretar", json={"frase": "x"}).status_code == 401


def test_automacao_de_outra_pessoa_responde_404_em_tudo(ambiente):
    automacao = criar(ambiente)
    outra = cabecalho(ambiente, OUTRA_PESSOA)
    caminho = f"/automacoes/{automacao['id']}"
    respostas = (
        ambiente.cliente.get(caminho, headers=outra),
        ambiente.cliente.patch(caminho, json={"nome": "Roubada"}, headers=outra),
        ambiente.cliente.delete(caminho, headers=outra),
        ambiente.cliente.post(f"{caminho}/rodar", headers=outra),
    )
    assert [r.status_code for r in respostas] == [404] * 4
    assert {r.json()["detail"] for r in respostas} == {"Automação não encontrada."}
    assert ver(ambiente, automacao["id"])["nome"] == "Chamados de segunda"  # nada mudou
    assert ambiente.cliente.get("/automacoes/au_inexistente", headers=outra).status_code == 404


def test_agente_que_a_pessoa_nao_ve_responde_404_e_o_que_ve_sem_poder_executar_responde_403(ambiente):
    privado_de_outra_pessoa = ambiente.cliente.post(
        "/automacoes", json=corpo_da_automacao(agente_id="ag-chamados"), headers=cabecalho(ambiente, OUTRA_PESSOA)
    )
    assert privado_de_outra_pessoa.status_code == 404
    desativado = ambiente.cliente.post(
        "/automacoes",
        json=corpo_da_automacao(agente_id="ag-conciliacao"),
        headers=cabecalho(ambiente, "F0011"),
    )
    assert desativado.status_code == 403
    assert linhas(models.Automacao) == []


# ---------------------------------------------------------------- validação
@pytest.mark.parametrize(
    ("mudanca", "mensagem"),
    [
        ({"nome": "  "}, automacoes.MENSAGEM_NOME_VAZIO),
        ({"nome": "n" * 81}, automacoes.MENSAGEM_NOME_LONGO),
        ({"instrucao": ""}, automacoes.MENSAGEM_INSTRUCAO_VAZIA),
        ({"instrucao": "i" * 1001}, automacoes.MENSAGEM_INSTRUCAO_LONGA),
        ({"frequencia": "mensal"}, "Escolha a frequência: todo dia, dias úteis, semanal ou uma vez."),
        ({"hora": "9h"}, "Informe a hora como HH:MM, por exemplo 09:00."),
        ({"dias_semana": []}, "Escolha ao menos um dia da semana (de segunda a domingo)."),
    ],
)
def test_validacao_responde_422_com_mensagem_fixa(ambiente, mudanca, mensagem):
    resposta = ambiente.cliente.post(
        "/automacoes", json=corpo_da_automacao(**mudanca), headers=cabecalho(ambiente)
    )
    assert resposta.status_code == 422
    assert resposta.json() == {"detail": mensagem}
    assert linhas(models.Automacao) == []


def test_limites_dos_campos_valem_na_borda(ambiente):
    criar(ambiente, nome="n" * 80, instrucao="i" * 1000)


def test_dado_pessoal_na_instrucao_ou_no_nome_responde_422_sem_repetir_o_dado(ambiente):
    cpf = cpf_formatado_de_teste()
    email = "joao" + "@" + "exemplo" + ".example"
    telefone = "(21) 98765-" + "4321"
    for campo, texto in (
        ("instrucao", f"Cobrar o lojista do CPF {cpf}"),
        ("instrucao", f"Avisar {email} sobre a fatura"),
        ("instrucao", f"Ligar para {telefone}"),
        ("nome", f"Cobrança {cpf}"),
    ):
        resposta = ambiente.cliente.post(
            "/automacoes", json=corpo_da_automacao(**{campo: texto}), headers=cabecalho(ambiente)
        )
        assert resposta.status_code == 422, texto
        assert resposta.json() == {"detail": MENSAGEM_DADO_PESSOAL}
        assert cpf not in resposta.text and email not in resposta.text
    assert linhas(models.Automacao) == []


def test_codigo_de_lojista_na_instrucao_e_permitido(ambiente):
    assert criar(ambiente, instrucao="Liste as faturas em atraso do M00001 e do M00002.")["id"]


def test_dado_pessoal_tambem_e_recusado_na_edicao(ambiente):
    automacao = criar(ambiente)
    resposta = ambiente.cliente.patch(
        f"/automacoes/{automacao['id']}",
        json={"instrucao": f"Cobrar CPF {cpf_formatado_de_teste()}"},
        headers=cabecalho(ambiente),
    )
    assert (resposta.status_code, resposta.json()) == (422, {"detail": MENSAGEM_DADO_PESSOAL})
    assert ver(ambiente, automacao["id"])["instrucao"] == automacao["instrucao"]


# ---------------------------------------------------------------- limite de ativas
def test_a_11a_automacao_ativa_responde_422_e_pausada_nao_conta(ambiente):
    for numero in range(10):
        criar(ambiente, nome=f"Automação {numero}")
    resposta = ambiente.cliente.post("/automacoes", json=corpo_da_automacao(), headers=cabecalho(ambiente))
    assert (resposta.status_code, resposta.json()) == (422, {"detail": automacoes.MENSAGEM_LIMITE_DE_ATIVAS})

    pausada = criar(ambiente, nome="Pausada", ativa=False)
    ativar = ambiente.cliente.patch(
        f"/automacoes/{pausada['id']}", json={"ativa": True}, headers=cabecalho(ambiente)
    )
    assert (ativar.status_code, ativar.json()) == (422, {"detail": automacoes.MENSAGEM_LIMITE_DE_ATIVAS})
    assert criar(ambiente, id_usuario=OUTRA_PESSOA)["id"]  # o limite é por pessoa


# ---------------------------------------------------------------- editar
def test_editar_campos_parciais_recalcula_a_proxima_execucao(ambiente):
    automacao = criar(ambiente)
    resposta = ambiente.cliente.patch(
        f"/automacoes/{automacao['id']}",
        json={"nome": "Novo nome", "frequencia": "diaria", "hora": "18:30"},
        headers=cabecalho(ambiente),
    )
    editada = resposta.json()
    assert resposta.status_code == 200, resposta.text
    assert (editada["nome"], editada["agenda_texto"], editada["dias_semana"]) == ("Novo nome", "Todo dia às 18:30", [])
    assert editada["instrucao"] == automacao["instrucao"]  # o que não veio não mudou
    assert editada["proxima_execucao"] != automacao["proxima_execucao"]
    assert editada["proxima_execucao"][11:16] == "18:30"


def test_trocar_para_semanal_sem_dia_responde_422(ambiente):
    automacao = criar(ambiente, frequencia="diaria", dias_semana=[])
    resposta = ambiente.cliente.patch(
        f"/automacoes/{automacao['id']}", json={"frequencia": "semanal"}, headers=cabecalho(ambiente)
    )
    assert resposta.status_code == 422


def test_trocar_o_agente_confere_o_acesso(ambiente):
    automacao = criar(ambiente)
    outra = ambiente.cliente.patch(
        f"/automacoes/{automacao['id']}", json={"agente_id": "ag-cobranca"}, headers=cabecalho(ambiente)
    )
    assert outra.status_code == 404  # convidados de outra área: ela não vê
    certa = ambiente.cliente.patch(
        f"/automacoes/{automacao['id']}", json={"agente_id": "ag-geral"}, headers=cabecalho(ambiente)
    )
    assert (certa.status_code, certa.json()["agente_id"]) == (200, "ag-geral")


def test_pausar_e_retomar_zera_as_falhas_e_recalcula_a_proxima_execucao(ambiente):
    automacao = criar(ambiente)
    with SessaoLocal() as sessao:  # o estado em que o agendador a deixaria após 3 falhas
        linha = sessao.get(models.Automacao, automacao["id"])
        linha.ativa, linha.motivo_pausa, linha.falhas_seguidas = False, "falhas_seguidas", 3
        linha.proxima_execucao = datetime(2020, 1, 1, tzinfo=UTC)
        sessao.commit()

    pausada = ver(ambiente, automacao["id"])
    assert (pausada["ativa"], pausada["motivo_pausa"], pausada["falhas_seguidas"]) == (False, "falhas_seguidas", 3)
    assert pausada["proxima_execucao"] is None

    retomada = ambiente.cliente.patch(
        f"/automacoes/{automacao['id']}", json={"ativa": True}, headers=cabecalho(ambiente)
    ).json()
    assert (retomada["ativa"], retomada["motivo_pausa"], retomada["falhas_seguidas"]) == (True, None, 0)
    assert datetime.fromisoformat(retomada["proxima_execucao"]) > datetime.now(UTC)

    de_novo = ambiente.cliente.patch(
        f"/automacoes/{automacao['id']}", json={"ativa": False}, headers=cabecalho(ambiente)
    ).json()
    assert (de_novo["ativa"], de_novo["motivo_pausa"]) == (False, "manual")


def test_ciclo_de_vida_vai_para_a_auditoria_so_com_ids(ambiente):
    automacao = criar(ambiente)
    entrada = cabecalho(ambiente)
    ambiente.cliente.patch(f"/automacoes/{automacao['id']}", json={"nome": "Outro"}, headers=entrada)
    ambiente.cliente.patch(f"/automacoes/{automacao['id']}", json={"ativa": False}, headers=entrada)
    ambiente.cliente.patch(f"/automacoes/{automacao['id']}", json={"ativa": True}, headers=entrada)
    ambiente.cliente.delete(f"/automacoes/{automacao['id']}", headers=entrada)

    eventos = linhas(models.Auditoria, models.Auditoria.alvo == automacao["id"])
    assert [e.acao for e in eventos] == [
        "AUTOMACAO_CRIADA",
        "AUTOMACAO_EDITADA",
        "AUTOMACAO_PAUSADA_MANUAL",
        "AUTOMACAO_ATIVADA",
        "AUTOMACAO_APAGADA",
    ]
    assert {e.id_usuario for e in eventos} == {"F0001"}
    auditoria = ambiente.cliente.get("/auditoria", headers=cabecalho(ambiente, AUDITOR)).json()
    assert "AUTOMACAO_CRIADA" in {e["acao"] for e in auditoria}


# ---------------------------------------------------------------- rodar agora
def test_rodar_agora_responde_202_rodando_e_a_conversa_nasce_automatica(ambiente):
    automacao = criar(ambiente)
    ambiente.modelo.roteiro(*final("Há dois chamados abertos."))

    resposta = rodar_agora(ambiente, automacao["id"])

    assert resposta.status_code == 202, resposta.text
    execucao = resposta.json()
    assert (execucao["situacao"], execucao["origem"], execucao["fim"]) == ("rodando", "manual", None)
    assert execucao["automacao_id"] == automacao["id"]

    detalhe = ver(ambiente, automacao["id"])
    assert detalhe["execucoes"][0]["id"] == execucao["id"]
    assert detalhe["execucoes"][0]["situacao"] == "concluida"  # o pool de teste já rodou
    assert detalhe["ultima_execucao"]["situacao"] == "concluida"

    conversa = ambiente.cliente.get(f"/conversas/{detalhe['execucoes'][0]['conversa_id']}", headers=cabecalho(ambiente)).json()
    assert (conversa["origem"], conversa["automacao_id"], conversa["automacao_nome"]) == (
        "automacao",
        automacao["id"],
        "Chamados de segunda",
    )
    assert conversa["mensagens"][-1]["texto"] == "Há dois chamados abertos."


def test_conversas_comuns_dizem_que_sao_do_chat(ambiente):
    entrada = cabecalho(ambiente)
    aberta = ambiente.cliente.post("/conversas", json={"agente_id": "ag-atendimento"}, headers=entrada).json()
    assert (aberta["origem"], aberta["automacao_id"], aberta["automacao_nome"]) == ("chat", None, None)
    automacao = criar(ambiente)
    ambiente.modelo.roteiro(*final())
    rodar_agora(ambiente, automacao["id"])

    lista = ambiente.cliente.get("/conversas", headers=entrada).json()

    por_origem = {c["origem"]: c for c in lista}
    assert set(por_origem) == {"chat", "automacao"}
    assert por_origem["automacao"]["automacao_nome"] == "Chamados de segunda"
    assert por_origem["automacao"]["titulo"].startswith("Chamados de segunda · ")
    assert por_origem["chat"]["automacao_id"] is None


def test_rodar_agora_funciona_com_a_automacao_pausada(ambiente):
    automacao = criar(ambiente, ativa=False)
    ambiente.modelo.roteiro(*final())
    assert rodar_agora(ambiente, automacao["id"]).status_code == 202
    assert ver(ambiente, automacao["id"])["ultima_execucao"]["situacao"] == "concluida"


def test_rodar_agora_com_a_automacao_ja_rodando_responde_409(ambiente):
    automacao = criar(ambiente)
    with SessaoLocal() as sessao:
        automacoes.abrir_execucao(sessao, automacao["id"], automacoes.ORIGEM_AGENDA)  # fica "rodando"

    resposta = rodar_agora(ambiente, automacao["id"])

    assert (resposta.status_code, resposta.json()) == (409, {"detail": "Esta automação já está rodando. Espere terminar para rodar de novo."})
    assert len(linhas(models.AutomacaoExecucao)) == 1  # não abriu outra linha


def test_linha_rodando_esquecida_ha_horas_nao_trava_o_rodar_agora(ambiente):
    automacao = criar(ambiente)
    with SessaoLocal() as sessao:
        automacoes.abrir_execucao(
            sessao, automacao["id"], automacoes.ORIGEM_AGENDA, datetime.now(UTC) - timedelta(hours=3)
        )
    ambiente.modelo.roteiro(*final())
    assert rodar_agora(ambiente, automacao["id"]).status_code == 202


def test_o_uso_do_modelo_da_rodada_continua_gravado_para_o_monitoramento(ambiente):
    automacao = criar(ambiente)
    ambiente.modelo.roteiro(*final())
    rodar_agora(ambiente, automacao["id"])

    execucao = linhas(models.AutomacaoExecucao)[0]
    usos = linhas(models.UsoModelo, models.UsoModelo.execucao_id == execucao.execucao_id)

    assert usos
    assert sum(uso.custo_simulado for uso in usos) > 0
    assert {"custo", "retorno"}.isdisjoint(ver(ambiente, automacao["id"]))


# ---------------------------------------------------------------- pendências e retomada
def rodar_com_previa(ambiente, automacao_id):
    ambiente.modelo.roteiro(*roteiro_abrir_chamado())
    assert rodar_agora(ambiente, automacao_id).status_code == 202
    return ver(ambiente, automacao_id)["execucoes"][0]


def test_pendencias_listam_pergunta_e_confirmacao_da_mais_antiga_para_a_mais_nova(ambiente):
    com_pergunta = criar(ambiente, nome="Com pergunta")
    com_previa = criar(ambiente, nome="Com prévia")
    ambiente.modelo.roteiro(*pergunta("Qual lojista?"))
    rodar_agora(ambiente, com_pergunta["id"])
    execucao_da_previa = rodar_com_previa(ambiente, com_previa["id"])

    resposta = pendencias(ambiente)

    assert resposta["total"] == 2
    primeiro, segundo = resposta["itens"]
    assert (primeiro["automacao_nome"], primeiro["tipo"]) == ("Com pergunta", "pergunta")
    assert (segundo["automacao_nome"], segundo["tipo"], segundo["conversa_id"]) == (
        "Com prévia",
        "confirmacao",
        execucao_da_previa["conversa_id"],
    )
    assert {"automacao_id", "automacao_nome", "execucao_id", "conversa_id", "tipo", "confirmacao", "desde"} == set(primeiro)
    assert primeiro["confirmacao"] is None
    assert segundo["confirmacao"]["situacao"] == "pendente"
    assert primeiro["desde"].endswith("-03:00") and primeiro["desde"] <= segundo["desde"]
    assert ver(ambiente, com_previa["id"])["pendencias"] == 1
    assert pendencias(ambiente, OUTRA_PESSOA) == {"total": 0, "itens": []}


def test_previa_de_automacao_sai_para_a_interface_sem_prazo(ambiente):
    automacao = criar(ambiente)
    execucao = rodar_com_previa(ambiente, automacao["id"])

    conversa = ambiente.cliente.get(f"/conversas/{execucao['conversa_id']}", headers=cabecalho(ambiente)).json()

    cartao = conversa["mensagens"][-1]
    assert cartao["tipo"] == "confirmacao"
    assert cartao["confirmacao"]["situacao"] == "pendente"
    assert cartao["confirmacao"]["expira_em"] is None


def test_com_previa_pendente_a_conversa_automatica_recusa_mensagem_com_409(ambiente):
    automacao = criar(ambiente)
    execucao = rodar_com_previa(ambiente, automacao["id"])
    entrada = cabecalho(ambiente)
    chamadas_antes = len(ambiente.modelo.chamadas)

    resposta = ambiente.cliente.post(
        f"/conversas/{execucao['conversa_id']}/mensagens", json={"texto": "E agora?"}, headers=entrada
    )

    assert (resposta.status_code, resposta.json()) == (
        409,
        {"detail": "Responda ao cartão de confirmação para a automação continuar."},
    )
    conversa = ambiente.cliente.get(f"/conversas/{execucao['conversa_id']}", headers=entrada).json()
    assert len(conversa["mensagens"]) == 2  # nada foi gravado
    assert len(ambiente.modelo.chamadas) == chamadas_antes  # o modelo não foi chamado de novo


def test_depois_de_decidir_o_cartao_a_conversa_volta_a_aceitar_mensagem(ambiente):
    automacao = criar(ambiente)
    execucao = rodar_com_previa(ambiente, automacao["id"])
    entrada = cabecalho(ambiente)
    conversa = ambiente.cliente.get(f"/conversas/{execucao['conversa_id']}", headers=entrada).json()
    cartao = conversa["mensagens"][-1]["confirmacao"]

    decidida = ambiente.cliente.post(
        f"/conversas/{conversa['id']}/confirmacoes/{cartao['id']}", json={"aprovar": False}, headers=entrada
    )
    assert decidida.status_code == 200, decidida.text

    ambiente.modelo.roteiro(*final("Combinado."))
    assert (
        ambiente.cliente.post(f"/conversas/{conversa['id']}/mensagens", json={"texto": "Obrigada"}, headers=entrada).status_code
        == 200
    )


def test_conversa_do_chat_com_previa_pendente_continua_aceitando_mensagem(ambiente):
    entrada = cabecalho(ambiente)
    conversa_id = ambiente.cliente.post("/conversas", json={"agente_id": "ag-atendimento"}, headers=entrada).json()["id"]
    ambiente.modelo.roteiro(*roteiro_abrir_chamado())
    ambiente.cliente.post(f"/conversas/{conversa_id}/mensagens", json={"texto": "Abra um chamado"}, headers=entrada)
    ambiente.modelo.roteiro(*final("Ainda espera a sua confirmação."))
    resposta = ambiente.cliente.post(f"/conversas/{conversa_id}/mensagens", json={"texto": "E então?"}, headers=entrada)
    assert resposta.status_code == 200


def test_confirmar_a_previa_pela_conversa_conclui_a_execucao_e_limpa_a_pendencia(ambiente):
    automacao = criar(ambiente)
    execucao = rodar_com_previa(ambiente, automacao["id"])
    assert execucao["situacao"] == "aguardando_voce"
    entrada = cabecalho(ambiente)
    cartao = ambiente.cliente.get(f"/conversas/{execucao['conversa_id']}", headers=entrada).json()["mensagens"][-1]

    feito = ambiente.cliente.post(
        f"/conversas/{execucao['conversa_id']}/confirmacoes/{cartao['confirmacao']['id']}",
        json={"aprovar": True},
        headers=entrada,
    )

    assert feito.status_code == 200, feito.text
    depois = ver(ambiente, automacao["id"])
    assert depois["execucoes"][0]["situacao"] == "concluida"
    assert depois["execucoes"][0]["fim"] is not None
    assert (depois["pendencias"], pendencias(ambiente)["total"]) == (0, 0)


def test_responder_a_pergunta_pela_conversa_conclui_ou_mantem_aguardando(ambiente):
    automacao = criar(ambiente)
    ambiente.modelo.roteiro(*pergunta("Qual lojista?"))
    rodar_agora(ambiente, automacao["id"])
    conversa_id = ver(ambiente, automacao["id"])["execucoes"][0]["conversa_id"]
    entrada = cabecalho(ambiente)

    ambiente.modelo.roteiro(*pergunta("E o período?"))  # nova pergunta: segue esperando
    ambiente.cliente.post(f"/conversas/{conversa_id}/mensagens", json={"texto": "M00001"}, headers=entrada)
    assert ver(ambiente, automacao["id"])["execucoes"][0]["situacao"] == "aguardando_voce"

    ambiente.modelo.roteiro(*final("Pronto."))
    ambiente.cliente.post(f"/conversas/{conversa_id}/mensagens", json={"texto": "Últimos 30 dias"}, headers=entrada)
    assert ver(ambiente, automacao["id"])["execucoes"][0]["situacao"] == "concluida"
    assert pendencias(ambiente)["total"] == 0


def test_pendencia_cuja_previa_se_perdeu_fecha_como_concluida(ambiente):
    automacao = criar(ambiente)
    rodar_com_previa(ambiente, automacao["id"])
    confirmacoes.limpar()  # a API reiniciou sem CHAVE_CREDENCIAIS: a fila em memória sumiu

    assert pendencias(ambiente)["total"] == 0
    execucao = ver(ambiente, automacao["id"])["execucoes"][0]
    assert (execucao["situacao"], execucao["motivo"]) == ("concluida", "previa_perdida")


# ---------------------------------------------------------------- apagar
def test_apagar_descarta_a_previa_e_as_conversas_ficam(ambiente):
    automacao = criar(ambiente)
    execucao = rodar_com_previa(ambiente, automacao["id"])
    entrada = cabecalho(ambiente)
    cartao = ambiente.cliente.get(f"/conversas/{execucao['conversa_id']}", headers=entrada).json()["mensagens"][-1]
    ana = diretorio.buscar_usuario("F0001")
    assert len(confirmacoes.pendentes(ana)) == 1

    resposta = ambiente.cliente.delete(f"/automacoes/{automacao['id']}", headers=entrada)

    assert (resposta.status_code, resposta.content) == (204, b"")
    assert confirmacoes.pendentes(ana) == []
    assert ambiente.cliente.get(f"/automacoes/{automacao['id']}", headers=entrada).status_code == 404
    assert linhas(models.AutomacaoExecucao) == []
    conversa = ambiente.cliente.get(f"/conversas/{execucao['conversa_id']}", headers=entrada).json()
    assert (conversa["origem"], conversa["automacao_id"], conversa["automacao_nome"]) == ("automacao", None, None)
    assert conversa["mensagens"][-1]["confirmacao"]["situacao"] == "cancelada"
    ja_decidida = ambiente.cliente.post(
        f"/conversas/{conversa['id']}/confirmacoes/{cartao['confirmacao']['id']}", json={"aprovar": True}, headers=entrada
    )
    assert ja_decidida.status_code == 409
    assert pendencias(ambiente)["total"] == 0


def test_apagar_com_o_deposito_fora_do_ar_nao_apaga_nada(ambiente, monkeypatch):
    automacao = criar(ambiente)
    rodar_com_previa(ambiente, automacao["id"])

    def sem_descartar(*_args, **_kwargs):
        raise confirmacoes.DepositoIndisponivel

    monkeypatch.setattr(confirmacoes, "descartar_da_execucao", sem_descartar)
    resposta = ambiente.cliente.delete(f"/automacoes/{automacao['id']}", headers=cabecalho(ambiente))

    assert resposta.status_code == 503
    assert ver(ambiente, automacao["id"])["pendencias"] == 1  # continua tudo como estava


def test_supervisor_tambem_tem_automacoes(ambiente):
    assert criar(ambiente, id_usuario=SUPERVISOR)["id"]
