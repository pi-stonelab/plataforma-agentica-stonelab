"""Criar automação conversando: a ferramenta `criar_automacao` no chat, do pedido ao cartão e do cartão à automação.

O modelo é roteirizado (ele diz o que usar) e a API roda inteira, com o encaixe ligado pelo `lifespan`. O que a ferramenta
faz sozinha, com o encaixe falso, está em `test_ferramentas_criar_automacao.py`.
"""

import json

import pytest
from ferramentas import automacoes_da_plataforma as encaixe
from ferramentas import catalogo, diretorio
from sqlalchemy import select

from app import automacoes, automacoes_do_chat, models
from app.db import SessaoLocal

from .apoio_automacoes import (
    ADMIN,
    ATENDENTE,
    DESLIGADO,
    GESTOR,
    SUPERVISOR,
    cabecalho,
    corpo_da_automacao,
    final,
    inserir_automacao,
    pergunta,
    rodar,
)
from .apoio_conectores import cpf_formatado_de_teste
from .apoio_ferramentas import NEGADO_PELO_CATALOGO
from .test_conversas import abrir, roteiro_abrir_chamado

PEDIDO = "Liste os chamados abertos do lojista M00001 e diga quais estão atrasados."
QUANDO = "toda segunda às 9h"
AGENDA_ESPERADA = "Toda segunda às 09:00"
COBRANCA = "F0008"
AGENTE_PRIVADO_DE_OUTRA_AREA = "ag-cobranca"


def roteiro_criar_automacao(pedido=PEDIDO, quando=QUANDO, **extras):
    argumentos = json.dumps({"pedido": pedido, "quando": quando, **extras})
    return (
        "PENSAMENTO: ver áreas.\nLER: ",
        "PENSAMENTO: ler a ficha.\nLER: plataforma/criar_automacao",
        f"PENSAMENTO: preparar.\nUSAR: criar_automacao | {argumentos}",
        "PENSAMENTO: avisar.\nFINAL: A automação está esperando a sua confirmação.",
    )


def pedir(ambiente, id_usuario=ATENDENTE, agente_id="ag-atendimento", roteiro=None, texto="Toda segunda, liste os chamados."):
    """A pessoa pede no chat e o agente monta a prévia. Devolve (conversa, resposta do turno, cabeçalho)."""
    entrada = cabecalho(ambiente, id_usuario)
    conversa_id = abrir(ambiente.cliente, entrada, agente_id)
    ambiente.modelo.roteiro(*(roteiro or roteiro_criar_automacao()))
    resposta = ambiente.cliente.post(f"/conversas/{conversa_id}/mensagens", json={"texto": texto}, headers=entrada)
    assert resposta.status_code == 200, resposta.text
    return conversa_id, resposta.json(), entrada


def decidir(ambiente, conversa_id, confirmacao, entrada, aprovar=True):
    return ambiente.cliente.post(
        f"/conversas/{conversa_id}/confirmacoes/{confirmacao['id']}", json={"aprovar": aprovar}, headers=entrada
    )


def automacoes_de(id_usuario):
    with SessaoLocal() as sessao:
        return list(sessao.scalars(select(models.Automacao).where(models.Automacao.dono_id == id_usuario)))


# ---------------------------------------------------------------- do pedido à automação
def test_o_pedido_vira_cartao_e_so_a_confirmacao_cria_a_automacao_do_chat(ambiente):
    conversa_id, corpo, entrada = pedir(ambiente)

    assert corpo["tipo"] == "confirmacao"
    cartao = corpo["confirmacao"]
    assert cartao["ferramenta"] == "criar_automacao" and cartao["titulo"] == "Criar automação"
    assert [campo["rotulo"] for campo in cartao["campos"]] == ["Nome", "Agente", "Quando", "O que faz"]
    valores = {campo["rotulo"]: campo["valor"] for campo in cartao["campos"]}
    assert valores["Agente"] == "Assistente de Atendimento"
    assert valores["Quando"] == AGENDA_ESPERADA
    assert valores["O que faz"] == PEDIDO
    assert cartao["aviso"] is None
    assert automacoes_de(ATENDENTE) == []  # nada foi criado antes de confirmar

    feito = decidir(ambiente, conversa_id, cartao, entrada)

    assert feito.status_code == 200, feito.text
    corpo = feito.json()
    assert corpo["automacao_id"].startswith("au_")
    assert corpo["resposta"] == (
        f'Pronto. A automação "{valores["Nome"]}" vai rodar toda segunda às 09:00. Ela aparece em Automações.'
    )
    (criada,) = automacoes_de(ATENDENTE)
    assert criada.id == corpo["automacao_id"]
    assert (criada.criada_por, criada.agente_id, criada.instrucao) == ("chat", "ag-atendimento", PEDIDO)
    assert (criada.frequencia, criada.dias_semana, criada.hora, criada.ativa) == ("semanal", [0], "09:00", True)
    assert criada.proxima_execucao is not None


def test_a_automacao_criada_aparece_na_lista_como_criada_pelo_chat(ambiente):
    conversa_id, corpo, entrada = pedir(ambiente)
    decidir(ambiente, conversa_id, corpo["confirmacao"], entrada)

    lista = ambiente.cliente.get("/automacoes", headers=entrada).json()

    assert [(a["criada_por"], a["agenda_texto"], a["ativa"]) for a in lista] == [("chat", AGENDA_ESPERADA, True)]
    assert {"minutos_economizados", "custo", "retorno"}.isdisjoint(lista[0])


def mensagens_da(ambiente, conversa_id, entrada):
    resposta = ambiente.cliente.get(f"/conversas/{conversa_id}", headers=entrada)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()["mensagens"]


def test_ao_recarregar_a_conversa_a_resposta_da_confirmacao_ainda_traz_o_id_da_automacao(ambiente):
    conversa_id, corpo, entrada = pedir(ambiente)
    feito = decidir(ambiente, conversa_id, corpo["confirmacao"], entrada).json()

    mensagens = mensagens_da(ambiente, conversa_id, entrada)

    assert [m["autor"] for m in mensagens] == ["usuario", "agente", "agente"]
    assert [m["automacao_id"] for m in mensagens] == [None, None, feito["automacao_id"]]
    assert mensagens[2]["automacao_id"].startswith("au_")
    assert mensagens[2]["id"] == feito["id"]


def test_cancelar_ou_confirmar_outra_acao_deixa_o_id_da_automacao_nulo_ao_recarregar(ambiente):
    cancelada, corpo, entrada = pedir(ambiente)
    decidir(ambiente, cancelada, corpo["confirmacao"], entrada, aprovar=False)
    outra, corpo_outra, _ = pedir(ambiente, roteiro=roteiro_abrir_chamado(), texto="Abra um chamado.")
    decidir(ambiente, outra, corpo_outra["confirmacao"], entrada)

    for conversa_id in (cancelada, outra):
        assert {m["automacao_id"] for m in mensagens_da(ambiente, conversa_id, entrada)} == {None}


def test_apagar_a_automacao_tira_o_id_da_mensagem_da_conversa(ambiente):
    conversa_id, corpo, entrada = pedir(ambiente)
    automacao_id = decidir(ambiente, conversa_id, corpo["confirmacao"], entrada).json()["automacao_id"]

    apagada = ambiente.cliente.delete(f"/automacoes/{automacao_id}", headers=entrada)

    assert apagada.status_code == 204
    assert {m["automacao_id"] for m in mensagens_da(ambiente, conversa_id, entrada)} == {None}


def test_o_agente_da_automacao_e_o_da_conversa(ambiente):
    conversa_id, corpo, entrada = pedir(ambiente, agente_id="ag-geral")
    assert corpo["confirmacao"]["campos"][1] == {"rotulo": "Agente", "valor": "Assistente Geral"}

    decidir(ambiente, conversa_id, corpo["confirmacao"], entrada)

    assert [a.agente_id for a in automacoes_de(ATENDENTE)] == ["ag-geral"]


def test_todo_agente_tem_a_ferramenta_no_chat_sem_ela_estar_na_lista_salva_dele(ambiente):
    with SessaoLocal() as sessao:
        assert "criar_automacao" not in sessao.get(models.Agente, "ag-atendimento").ferramentas
    agente = ambiente.cliente.get("/agentes/ag-atendimento", headers=cabecalho(ambiente)).json()
    assert "criar_automacao" in agente["ferramentas"]


def test_cancelar_o_cartao_nao_cria_nada_e_nao_traz_id(ambiente):
    conversa_id, corpo, entrada = pedir(ambiente)

    cancelado = decidir(ambiente, conversa_id, corpo["confirmacao"], entrada, aprovar=False)

    assert cancelado.status_code == 200
    assert cancelado.json()["automacao_id"] is None
    assert automacoes_de(ATENDENTE) == []


def test_outras_acoes_confirmadas_respondem_com_automacao_id_nulo(ambiente):
    conversa_id, corpo, entrada = pedir(ambiente, roteiro=roteiro_abrir_chamado(), texto="Abra um chamado.")

    feito = decidir(ambiente, conversa_id, corpo["confirmacao"], entrada)

    assert feito.status_code == 200, feito.text
    assert feito.json()["automacao_id"] is None


def test_quando_incompleto_vira_deducao_no_cartao_e_no_aviso(ambiente):
    _, corpo, _ = pedir(ambiente, roteiro=roteiro_criar_automacao(quando="toda segunda"))

    cartao = corpo["confirmacao"]
    valores = {campo["rotulo"]: campo["valor"] for campo in cartao["campos"]}
    assert valores["Quando"] == "Toda segunda às 09:00"
    assert valores["Deduzi"] == "Você não disse o horário: usei 09:00."
    assert cartao["aviso"] == "Confira a agenda: eu deduzi parte dela."


def test_o_nome_dado_pelo_agente_vale_e_sem_nome_vem_das_primeiras_palavras(ambiente):
    _, com_nome, _ = pedir(ambiente, roteiro=roteiro_criar_automacao(nome="Atrasados de segunda"))
    _, sem_nome, _ = pedir(ambiente)

    assert com_nome["confirmacao"]["campos"][0]["valor"] == "Atrasados de segunda"
    assert sem_nome["confirmacao"]["campos"][0]["valor"] == "Liste os chamados abertos do lojista"


def test_dado_pessoal_no_pedido_nao_gera_cartao_nem_automacao_e_nao_aparece_na_resposta(ambiente):
    cpf = cpf_formatado_de_teste()
    roteiro = roteiro_criar_automacao(pedido=f"Cobrar o lojista do CPF {cpf}")

    _, corpo, entrada = pedir(ambiente, roteiro=roteiro)

    assert corpo["confirmacao"] is None
    assert cpf not in json.dumps(corpo)
    assert automacoes_de(ATENDENTE) == []
    assert ambiente.cliente.get("/automacoes/pendencias", headers=entrada).json()["total"] == 0


def test_com_10_ativas_o_cartao_nem_chega_a_ser_montado(ambiente):
    for numero in range(automacoes.LIMITE_DE_ATIVAS):
        inserir_automacao(nome=f"Automação {numero}")

    _, corpo, _ = pedir(ambiente)

    assert corpo["confirmacao"] is None
    assert len(automacoes_de(ATENDENTE)) == automacoes.LIMITE_DE_ATIVAS


def test_vaga_que_acabou_depois_do_cartao_deixa_a_previa_valendo_ate_a_pessoa_abrir_uma(ambiente):
    conversa_id, corpo, entrada = pedir(ambiente)
    ids = [inserir_automacao(nome=f"Automação {numero}") for numero in range(automacoes.LIMITE_DE_ATIVAS)]

    sem_vaga = decidir(ambiente, conversa_id, corpo["confirmacao"], entrada)

    assert sem_vaga.status_code == 200
    assert sem_vaga.json()["automacao_id"] is None
    assert automacoes.MENSAGEM_LIMITE_DE_ATIVAS in sem_vaga.json()["resposta"]
    assert len(automacoes_de(ATENDENTE)) == automacoes.LIMITE_DE_ATIVAS

    ambiente.cliente.patch(f"/automacoes/{ids[0]}", json={"ativa": False}, headers=entrada)
    com_vaga = decidir(ambiente, conversa_id, corpo["confirmacao"], entrada)

    assert com_vaga.json()["automacao_id"] is not None
    assert len(automacoes_de(ATENDENTE)) == automacoes.LIMITE_DE_ATIVAS + 1


def test_quem_perdeu_o_acesso_ao_agente_entre_o_cartao_e_a_confirmacao_recebe_403_e_nada_e_criado(ambiente):
    conversa_id, corpo, entrada = pedir(ambiente, id_usuario="F0009", agente_id=AGENTE_PRIVADO_DE_OUTRA_AREA)
    assert corpo["tipo"] == "confirmacao"
    with SessaoLocal() as sessao:
        convite = sessao.scalar(select(models.AgenteConvidado).where(models.AgenteConvidado.usuario_id == "F0009"))
        sessao.delete(convite)
        sessao.commit()

    recusada = decidir(ambiente, conversa_id, corpo["confirmacao"], entrada)

    assert recusada.status_code == 403
    assert automacoes_de("F0009") == []


# ---------------------------------------------------------------- auditoria
def test_a_criacao_pelo_chat_gera_o_mesmo_evento_de_auditoria_e_o_registro_com_so_o_id(ambiente):
    conversa_id, corpo, entrada = pedir(ambiente)
    automacao_id = decidir(ambiente, conversa_id, corpo["confirmacao"], entrada).json()["automacao_id"]

    with SessaoLocal() as sessao:
        eventos = list(sessao.scalars(select(models.Auditoria).where(models.Auditoria.acao == "AUTOMACAO_CRIADA")))
        registros = list(
            sessao.scalars(select(models.ExecucaoFerramenta).where(models.ExecucaoFerramenta.ferramenta == "criar_automacao"))
        )

    assert [(e.id_usuario, e.alvo, e.permitido) for e in eventos] == [(ATENDENTE, automacao_id, True)]
    assert [(r.status, r.referencia_externa) for r in registros] == [
        ("iniciada", None), ("ok", None), ("iniciada", None), ("ok", automacao_id),
    ]
    assert PEDIDO not in json.dumps([(r.ferramenta, r.referencia_externa) for r in registros])


# ---------------------------------------------------------------- automação não cria automação
def prompts(ambiente):
    return " ".join(chamada["prompt"] for chamada in ambiente.modelo.chamadas)


def test_o_modelo_de_uma_automacao_nao_enxerga_a_ferramenta_nem_a_ficha_dela(ambiente):
    automacao_id = inserir_automacao(agente_id="ag-geral")
    ambiente.modelo.roteiro(
        "PENSAMENTO: ver.\nLER: ",
        "PENSAMENTO: ver a ficha.\nLER: plataforma/criar_automacao",
        "PENSAMENTO: acabou.\nFINAL: Não consegui.",
    )

    execucao = rodar(ambiente.modelo, automacao_id)

    assert "criar_automacao" not in ambiente.modelo.chamadas[1]["prompt"]  # o índice que ele leu não a lista
    assert "Caminho não encontrado ou não liberado para você." in ambiente.modelo.chamadas[-1]["prompt"]
    assert execucao.situacao == "concluida"
    assert [a.id for a in automacoes_de(ATENDENTE)] == [automacao_id]


def test_pedir_a_ferramenta_com_a_lista_da_automacao_responde_como_se_ela_nao_existisse(banco):
    lista_da_automacao = catalogo.ferramentas_para_automacao(catalogo.nomes())

    resposta = catalogo.executar(
        "criar_automacao", {"pedido": PEDIDO, "quando": QUANDO}, diretorio.buscar_usuario(ATENDENTE), lista_da_automacao
    )

    assert resposta == NEGADO_PELO_CATALOGO
    assert automacoes_de(ATENDENTE) == []


def test_o_mesmo_agente_no_chat_enxerga_a_ferramenta(ambiente):
    _, corpo, _ = pedir(ambiente, agente_id="ag-geral")
    assert "criar_automacao" in prompts(ambiente)
    assert corpo["tipo"] == "confirmacao"


def test_na_resposta_da_pessoa_dentro_da_conversa_de_uma_automacao_a_ferramenta_tambem_nao_aparece(ambiente):
    automacao_id = inserir_automacao(agente_id="ag-geral")
    ambiente.modelo.roteiro(*pergunta())
    execucao = rodar(ambiente.modelo, automacao_id)
    ambiente.modelo.chamadas.clear()
    ambiente.modelo.roteiro(*final("Combinado."))

    resposta = ambiente.cliente.post(
        f"/conversas/{execucao.conversa_id}/mensagens", json={"texto": "O lojista é o M00001."}, headers=cabecalho(ambiente)
    )

    assert resposta.status_code == 200, resposta.text
    assert ambiente.modelo.chamadas
    assert "criar_automacao" not in prompts(ambiente)


# ---------------------------------------------------------------- o lado do back-end do encaixe
def test_o_lifespan_liga_e_desliga_o_encaixe(ambiente):
    assert encaixe._ENCAIXE["criar"] is automacoes_do_chat.criar_para_ferramenta
    assert encaixe._ENCAIXE["interpretar"] is automacoes_do_chat.interpretar_para_ferramenta


def interpretar(id_usuario=ATENDENTE, agente_id="ag-atendimento", pedido=PEDIDO, quando=QUANDO, nome=None):
    return automacoes_do_chat.interpretar_para_ferramenta(id_usuario, agente_id, pedido, quando, nome)


def test_interpretar_entende_a_agenda_e_devolve_o_que_a_previa_mostra(banco):
    assert interpretar() == {
        "nome": "Liste os chamados abertos do lojista",
        "agente_nome": "Assistente de Atendimento",
        "frequencia": "semanal",
        "dias_semana": [0],
        "hora": "09:00",
        "data": None,
        "agenda_texto": AGENDA_ESPERADA,
        "deducoes": [],
    }


@pytest.mark.parametrize(
    ("quando", "agenda_texto", "deducoes"),
    [
        ("todo dia às 18h", "Todo dia às 18:00", []),
        ("nos dias úteis de manhã", "Dias úteis às 09:00", ["Você não disse o horário: usei 09:00."]),
        ("sexta às 16:30", "Toda sexta às 16:30", []),
        (
            "de vez em quando",
            "Dias úteis às 09:00",
            ["Você não disse a frequência: usei dias úteis.", "Você não disse o horário: usei 09:00."],
        ),
    ],
)
def test_interpretar_usa_as_mesmas_regras_de_agenda_da_frase(banco, quando, agenda_texto, deducoes):
    entendido = interpretar(quando=quando)
    assert (entendido["agenda_texto"], entendido["deducoes"]) == (agenda_texto, deducoes)


def test_interpretar_nao_grava_nada(banco):
    interpretar()
    assert automacoes_de(ATENDENTE) == []


@pytest.mark.parametrize(
    ("campo", "valor", "mensagem"),
    [
        ("pedido", "   ", automacoes.MENSAGEM_INSTRUCAO_VAZIA),
        ("pedido", "i" * 1001, automacoes.MENSAGEM_INSTRUCAO_LONGA),
        ("quando", "", automacoes.MENSAGEM_QUANDO_VAZIO),
        ("quando", "q" * 201, automacoes.MENSAGEM_QUANDO_LONGO),
        ("nome", "n" * 81, automacoes.MENSAGEM_NOME_LONGO),
        ("pedido", "Ligar para " + "(21) 98765-" + "4321", automacoes.MENSAGEM_DADO_PESSOAL),
    ],
)
def test_interpretar_recusa_texto_invalido_com_a_mensagem_fixa(banco, campo, valor, mensagem):
    with pytest.raises(encaixe.AutomacaoRecusada) as recusa:
        interpretar(**{campo: valor})
    assert (recusa.value.mensagem, recusa.value.tipo_erro) == (mensagem, "parametro_invalido")


@pytest.mark.parametrize("pessoa", [GESTOR, ADMIN, DESLIGADO, "F9999"])
def test_quem_nao_usa_ferramentas_ou_nao_esta_ativo_nao_cria(banco, pessoa):
    with pytest.raises(encaixe.AutomacaoRecusada) as recusa:
        interpretar(id_usuario=pessoa)
    assert recusa.value.tipo_erro == "permissao_negada"


@pytest.mark.parametrize("agente_id", [AGENTE_PRIVADO_DE_OUTRA_AREA, "ag-nao-existe", "ag-conciliacao", None, ""])
def test_agente_que_a_pessoa_nao_executa_e_recusado_na_previa_e_na_criacao(banco, agente_id):
    with pytest.raises(encaixe.AutomacaoRecusada) as na_previa:
        interpretar(agente_id=agente_id)
    with pytest.raises(encaixe.AutomacaoRecusada) as na_criacao:
        automacoes_do_chat.criar_para_ferramenta(ATENDENTE, agente_id, dados_da_criacao())
    assert na_previa.value.tipo_erro == na_criacao.value.tipo_erro
    assert automacoes_de(ATENDENTE) == []


def dados_da_criacao(**mudancas):
    return {
        "nome": "Chamados de segunda",
        "instrucao": PEDIDO,
        "frequencia": "semanal",
        "dias_semana": [0],
        "hora": "09:00",
        **mudancas,
    }


def test_criar_usa_as_regras_de_toda_criacao_e_marca_o_chat(banco):
    criada = automacoes_do_chat.criar_para_ferramenta(ATENDENTE, "ag-atendimento", dados_da_criacao())

    (automacao,) = automacoes_de(ATENDENTE)
    assert criada == {"id": automacao.id, "agenda_texto": AGENDA_ESPERADA}
    assert (automacao.criada_por, automacao.dono_id) == ("chat", ATENDENTE)


def test_criar_pelo_chat_e_pela_rota_recusam_igual_o_mesmo_dado(ambiente):
    texto_com_telefone = "Ligar para " + "(21) 98765-" + "4321"
    corpo = corpo_da_automacao(instrucao=texto_com_telefone)

    pela_rota = ambiente.cliente.post("/automacoes", json=corpo, headers=cabecalho(ambiente))
    with pytest.raises(encaixe.AutomacaoRecusada) as pelo_chat:
        automacoes_do_chat.criar_para_ferramenta(ATENDENTE, "ag-atendimento", dados_da_criacao(instrucao=texto_com_telefone))

    assert pela_rota.status_code == 422
    assert pela_rota.json() == {"detail": pelo_chat.value.mensagem}


def test_o_supervisor_tambem_cria_pelo_chat_com_o_agente_que_executa(ambiente):
    conversa_id, corpo, entrada = pedir(ambiente, id_usuario=SUPERVISOR, agente_id="ag-atendimento")

    feito = decidir(ambiente, conversa_id, corpo["confirmacao"], entrada)

    assert feito.json()["automacao_id"] is not None
    assert [a.criada_por for a in automacoes_de(SUPERVISOR)] == ["chat"]


def test_a_ferramenta_continua_fora_da_lista_de_automacao_mesmo_no_agente_geral():
    assert "criar_automacao" in catalogo.nomes()
    assert "criar_automacao" not in catalogo.ferramentas_para_automacao(catalogo.nomes())
