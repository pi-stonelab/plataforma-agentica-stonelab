"""Uma rodada de automação: a situação de cada tipo de turno, o dono lido de novo, a escrita que só vira prévia e o
`execucao_id` próprio de cada rodada. O modelo segue um roteiro; o catálogo, a governança e o mock rodam de verdade."""

import logging
import re
from datetime import timedelta

from ferramentas import catalogo, confirmacoes, diretorio, governanca
from sqlalchemy import select

from app import automacoes, models, orquestrador
from app.config import configuracao
from app.db import SessaoLocal
from app.registro import gravar_execucao

from .apoio_automacoes import (
    ADMIN,
    ATENDENTE,
    COORDENADOR,
    DESLIGADO,
    automacao_no_banco,
    final,
    inserir_automacao,
    pergunta,
    rodar,
)
from .test_conversas import roteiro_abrir_chamado, roteiro_consultar_cliente


def linhas(tabela, *condicoes):
    with SessaoLocal() as sessao:
        return list(sessao.scalars(select(tabela).where(*condicoes)))


def conversa_da(execucao):
    with SessaoLocal() as sessao:
        return sessao.get(models.Conversa, execucao.conversa_id)


def mensagens_da(conversa_id):
    return sorted(linhas(models.Mensagem, models.Mensagem.conversa_id == conversa_id), key=lambda m: m.ordem)


def pendencias_de(id_usuario):
    with SessaoLocal() as sessao:
        return automacoes.pendencias_do_dono(sessao, id_usuario, diretorio.buscar_usuario(id_usuario))


# ---------------------------------------------------------------- situação de cada turno
def test_final_comum_conclui_e_grava_a_conversa_automatica(banco, modelo_roteirizado):
    automacao_id = inserir_automacao(nome="Chamados do M00001")
    modelo_roteirizado.roteiro(*final("Há dois chamados abertos."))

    execucao = rodar(modelo_roteirizado, automacao_id)

    assert (execucao.situacao, execucao.motivo) == (automacoes.CONCLUIDA, None)
    assert execucao.fim is not None
    conversa = conversa_da(execucao)
    assert (conversa.origem, conversa.automacao_id, conversa.usuario_id) == ("automacao", automacao_id, ATENDENTE)
    assert conversa.titulo.startswith("Chamados do M00001 · ")
    pessoa, agente = mensagens_da(conversa.id)
    assert (pessoa.autor, pessoa.texto) == ("usuario", "Liste os chamados abertos do lojista M00001.")
    assert (agente.autor, agente.tipo, agente.texto) == ("agente", "final", "Há dois chamados abertos.")
    assert agente.execucao_id == execucao.execucao_id
    assert automacao_no_banco(automacao_id).falhas_seguidas == 0


def test_titulo_longo_perde_o_nome_e_nao_a_data(banco, modelo_roteirizado):
    automacao_id = inserir_automacao(nome="N" * 80)
    modelo_roteirizado.roteiro(*final())
    titulo = conversa_da(rodar(modelo_roteirizado, automacao_id)).titulo
    assert len(titulo) == 60
    assert re.fullmatch(r"N+ · \d\d/\d\d \d\d:\d\d", titulo)  # o nome encurta, a data fica


def test_sem_novidades_no_comeco_da_resposta_vira_situacao_propria(banco, modelo_roteirizado):
    automacao_id = inserir_automacao()
    modelo_roteirizado.roteiro(*final("SEM NOVIDADES: nenhuma fatura em atraso."))
    assert rodar(modelo_roteirizado, automacao_id).situacao == automacoes.SEM_NOVIDADES


def test_sem_novidades_no_meio_do_texto_nao_conta(banco, modelo_roteirizado):
    automacao_id = inserir_automacao()
    modelo_roteirizado.roteiro(*final("Conferi tudo e há SEM NOVIDADES só no lojista A."))
    assert rodar(modelo_roteirizado, automacao_id).situacao == automacoes.CONCLUIDA


def test_pergunta_deixa_a_execucao_aguardando_a_pessoa(banco, modelo_roteirizado):
    automacao_id = inserir_automacao()
    modelo_roteirizado.roteiro(*pergunta("Qual lojista devo conferir?"))

    execucao = rodar(modelo_roteirizado, automacao_id)

    assert execucao.situacao == automacoes.AGUARDANDO_VOCE
    assert execucao.fim is None
    conversa = conversa_da(execucao)
    assert conversa.estado is not None  # a pessoa retoma o turno de onde ele parou
    assert mensagens_da(conversa.id)[-1].tipo == "pergunta"
    assert [(i["tipo"], i["conversa_id"]) for i in pendencias_de(ATENDENTE)] == [("pergunta", conversa.id)]


def test_modelo_fora_do_ar_falha_com_o_motivo_do_turno(banco, modelo_roteirizado):
    automacao_id = inserir_automacao()
    modelo_roteirizado.roteiro()  # sem resposta: o roteiro levanta ErroLLM

    execucao = rodar(modelo_roteirizado, automacao_id)

    assert (execucao.situacao, execucao.motivo) == (automacoes.FALHOU, "modelo_indisponivel")
    assert automacao_no_banco(automacao_id).falhas_seguidas == 1
    assert mensagens_da(conversa_da(execucao).id)[-1].tipo == "limite"


def test_excecao_inesperada_vira_falha_sem_conteudo_no_log(banco, modelo_roteirizado, monkeypatch, caplog):
    automacao_id = inserir_automacao(instrucao="Instrução que não pode ir para o log M00001.")

    def quebrar(*_args, **_kwargs):
        raise RuntimeError("texto interno com a instrução que não pode ir para o log")

    monkeypatch.setattr(automacoes, "executar_agente", quebrar)
    with caplog.at_level(logging.DEBUG):
        execucao = rodar(modelo_roteirizado, automacao_id)

    assert (execucao.situacao, execucao.motivo) == (automacoes.FALHOU, "erro_interno")
    assert "RuntimeError" in caplog.text
    assert "não pode ir para o log" not in caplog.text


def test_a_automacao_roda_com_o_limite_de_passos_proprio(banco, modelo_roteirizado, monkeypatch):
    automacao_id = inserir_automacao()
    monkeypatch.setattr(configuracao, "automacoes_max_passos", 15)
    contextos = []
    original = orquestrador.rodar_turno

    def espiar(*args, **kwargs):
        contextos.append(kwargs["contexto"])
        return original(*args, **kwargs)

    monkeypatch.setattr(orquestrador, "rodar_turno", espiar)
    modelo_roteirizado.roteiro(*final("Pronto."))

    rodar(modelo_roteirizado, automacao_id)

    assert contextos[0]["max_passos"] == 15


def test_diretorio_fora_do_ar_e_falha_e_nao_perda_de_acesso(banco, modelo_roteirizado, monkeypatch):
    automacao_id = inserir_automacao()

    def fora(_id):
        raise ConnectionError("diretório fora")

    monkeypatch.setattr(diretorio, "buscar_usuario", fora)
    execucao = rodar(modelo_roteirizado, automacao_id)

    assert (execucao.situacao, execucao.motivo) == (automacoes.FALHOU, "diretorio_indisponivel")
    assert automacao_no_banco(automacao_id).ativa is True


def test_uso_do_modelo_que_nao_grava_falha_a_execucao(banco, modelo_roteirizado, monkeypatch):
    automacao_id = inserir_automacao()
    modelo_roteirizado.roteiro(*final())

    def sem_banco(*_args, **_kwargs):
        raise OSError("banco fora")

    monkeypatch.setattr(orquestrador, "gravar_uso", sem_banco)
    execucao = rodar(modelo_roteirizado, automacao_id)

    assert (execucao.situacao, execucao.motivo) == (automacoes.FALHOU, "registro_de_uso")


# ---------------------------------------------------------------- saúde: falhas seguidas
def test_tres_falhas_seguidas_pausam_a_automacao_e_vao_para_a_auditoria(banco, modelo_roteirizado):
    automacao_id = inserir_automacao()
    for esperadas in (1, 2):
        modelo_roteirizado.roteiro()
        rodar(modelo_roteirizado, automacao_id)
        automacao = automacao_no_banco(automacao_id)
        assert (automacao.falhas_seguidas, automacao.ativa) == (esperadas, True)

    modelo_roteirizado.roteiro()
    rodar(modelo_roteirizado, automacao_id)

    automacao = automacao_no_banco(automacao_id)
    assert (automacao.falhas_seguidas, automacao.ativa, automacao.motivo_pausa) == (3, False, "falhas_seguidas")
    acoes = {e.acao for e in linhas(models.Auditoria, models.Auditoria.alvo == automacao_id)}
    assert {"AUTOMACAO_EXECUTADA", "AUTOMACAO_PAUSADA_FALHAS_SEGUIDAS"} <= acoes


def test_sucesso_zera_as_falhas_seguidas(banco, modelo_roteirizado):
    automacao_id = inserir_automacao()
    for _ in range(2):
        modelo_roteirizado.roteiro()
        rodar(modelo_roteirizado, automacao_id)
    modelo_roteirizado.roteiro(*final())
    rodar(modelo_roteirizado, automacao_id)

    automacao = automacao_no_banco(automacao_id)
    assert (automacao.falhas_seguidas, automacao.ativa) == (0, True)


def test_pergunta_pendente_nao_conta_como_falha(banco, modelo_roteirizado):
    automacao_id = inserir_automacao(falhas_seguidas=2)
    modelo_roteirizado.roteiro(*pergunta())
    rodar(modelo_roteirizado, automacao_id)
    assert automacao_no_banco(automacao_id).falhas_seguidas == 0


# ---------------------------------------------------------------- o dono é lido de novo a cada rodada
def test_dono_desligado_gera_execucao_negada_e_pausa(banco, modelo_roteirizado):
    automacao_id = inserir_automacao(dono_id=DESLIGADO)

    execucao = rodar(modelo_roteirizado, automacao_id)

    assert (execucao.situacao, execucao.motivo, execucao.conversa_id) == (automacoes.NEGADA, "sem_acesso", None)
    automacao = automacao_no_banco(automacao_id)
    assert (automacao.ativa, automacao.motivo_pausa) == (False, "sem_acesso")
    assert modelo_roteirizado.chamadas == []  # nem chegou a chamar o modelo
    assert linhas(models.Conversa, models.Conversa.automacao_id == automacao_id) == []
    negada = [e for e in linhas(models.Auditoria) if e.acao == "AUTOMACAO_EXECUTADA" and e.alvo == automacao_id]
    assert [e.permitido for e in negada] == [False]


def test_dono_com_perfil_fora_da_lista_e_negado(banco, modelo_roteirizado):
    automacao_id = inserir_automacao()
    with SessaoLocal() as sessao:
        sessao.get(models.Usuario, ATENDENTE).perfil = "PerfilQueNaoExiste"
        sessao.commit()
    assert rodar(modelo_roteirizado, automacao_id).situacao == automacoes.NEGADA


def test_dono_que_virou_admin_nao_roda_ferramentas(banco, modelo_roteirizado):
    automacao_id = inserir_automacao(dono_id=ADMIN)
    execucao = rodar(modelo_roteirizado, automacao_id)
    assert (execucao.situacao, execucao.motivo) == (automacoes.NEGADA, "sem_acesso")


def test_agente_desativado_e_acesso_perdido(banco, modelo_roteirizado):
    automacao_id = inserir_automacao(dono_id=COORDENADOR, agente_id="ag-conciliacao")  # o agente está desativado
    execucao = rodar(modelo_roteirizado, automacao_id)
    assert (execucao.situacao, execucao.motivo) == (automacoes.NEGADA, "sem_acesso")
    assert automacao_no_banco(automacao_id).motivo_pausa == "sem_acesso"


def test_perder_o_acesso_descarta_a_previa_pendente(banco, modelo_roteirizado):
    automacao_id = inserir_automacao()
    modelo_roteirizado.roteiro(*roteiro_abrir_chamado())
    assert rodar(modelo_roteirizado, automacao_id).situacao == automacoes.AGUARDANDO_VOCE
    ana = diretorio.buscar_usuario(ATENDENTE)
    assert len(confirmacoes.pendentes(ana)) == 1

    with SessaoLocal() as sessao:
        sessao.get(models.Usuario, ATENDENTE).perfil = "PerfilQueNaoExiste"
        sessao.commit()
    assert rodar(modelo_roteirizado, automacao_id).situacao == automacoes.NEGADA

    assert confirmacoes.pendentes(ana) == []


# ---------------------------------------------------------------- escrita sem ninguém olhando
def test_lista_de_ferramentas_da_automacao_tira_a_escrita_direta():
    nomes = ("consultar_cliente", "abrir_chamado", "solicitar_ferramenta_ausente", "ferramenta_que_nao_existe")
    assert catalogo.ferramentas_para_automacao(nomes) == ("consultar_cliente", "abrir_chamado")


def test_o_modelo_so_ve_as_ferramentas_de_leitura_e_de_duas_fases(banco, modelo_roteirizado):
    automacao_id = inserir_automacao()  # o agente de atendimento tem abrir_chamado e solicitar_ferramenta_ausente
    modelo_roteirizado.roteiro(*final())

    rodar(modelo_roteirizado, automacao_id)

    indice = modelo_roteirizado.chamadas[1]["prompt"]
    assert "abrir_chamado" in indice and "consultar_cliente" in indice
    assert "solicitar_ferramenta_ausente" not in indice


def test_o_prompt_de_sistema_avisa_que_e_uma_execucao_agendada(banco, modelo_roteirizado):
    automacao_id = inserir_automacao(instrucao="Confira as faturas do M00001.")
    modelo_roteirizado.roteiro(*final())

    rodar(modelo_roteirizado, automacao_id)

    chamada = modelo_roteirizado.chamadas[0]
    assert automacoes.AVISO_DE_AUTOMACAO in chamada["sistema"]
    assert "SEM NOVIDADES" in chamada["sistema"]
    assert "Confira as faturas do M00001." in chamada["prompt"]  # a instrução é a pergunta do turno


def test_escrita_em_duas_fases_vira_previa_sem_prazo_e_pendencia(banco, modelo_roteirizado, monkeypatch):
    automacao_id = inserir_automacao()
    modelo_roteirizado.roteiro(*roteiro_abrir_chamado())

    execucao = rodar(modelo_roteirizado, automacao_id)

    assert execucao.situacao == automacoes.AGUARDANDO_VOCE
    cartao = mensagens_da(conversa_da(execucao).id)[-1]
    assert cartao.tipo == "confirmacao"
    assert cartao.confirmacao["situacao"] == "pendente"
    assert cartao.confirmacao["expira_em"] is None  # sem prazo
    assert [i["tipo"] for i in pendencias_de(ATENDENTE)] == ["confirmacao"]

    monkeypatch.setattr(confirmacoes, "agora", lambda: confirmacoes.datetime.now(confirmacoes.UTC) + timedelta(days=3))
    ana = diretorio.buscar_usuario(ATENDENTE)
    assert confirmacoes.confirmacao_para_interface(cartao.confirmacao["id"], ana) is not None  # três dias depois, igual


def test_previa_do_chat_continua_expirando_em_15_minutos(banco, monkeypatch):
    ana = diretorio.buscar_usuario(ATENDENTE)
    argumentos = {"id_cliente": "M00001", "categoria": "Maquininha", "resumo": "Não liga.", "impede_vender": "sim"}
    resposta = catalogo.executar("abrir_chamado", argumentos, ana, ("abrir_chamado",), contexto={"execucao_id": "chat1"})
    assert resposta["status"] == "ok", resposta
    assert len(confirmacoes.pendentes(ana)) == 1

    monkeypatch.setattr(confirmacoes, "agora", lambda: confirmacoes.datetime.now(confirmacoes.UTC) + timedelta(minutes=16))
    assert confirmacoes.pendentes(ana) == []


# ---------------------------------------------------------------- um execucao_id por rodada
def test_cada_rodada_tem_o_proprio_execucao_id_em_todos_os_registros(banco, modelo_roteirizado):
    governanca.adicionar_destino(gravar_execucao)  # na API, o `lifespan` faz isto
    automacao_id = inserir_automacao()
    ids = []
    for _ in range(2):
        modelo_roteirizado.roteiro(*roteiro_consultar_cliente("M00001"))
        ids.append(rodar(modelo_roteirizado, automacao_id).execucao_id)
    assert ids[0] != ids[1]

    for execucao_id in ids:
        assert [e.execucao_id for e in linhas(models.UsoModelo, models.UsoModelo.execucao_id == execucao_id)]
        registros = linhas(models.ExecucaoFerramenta, models.ExecucaoFerramenta.execucao_id == execucao_id)
        assert {r.ferramenta for r in registros} == {"consultar_cliente"}
        acoes = {a.acao for a in linhas(models.Auditoria, models.Auditoria.execucao_id == execucao_id)}
        assert {"EXECUTAR", "AUTOMACAO_EXECUTADA"} <= acoes
        assert len(linhas(models.AutomacaoExecucao, models.AutomacaoExecucao.execucao_id == execucao_id)) == 1


def test_uso_do_modelo_fica_ligado_a_conversa_da_automacao(banco, modelo_roteirizado):
    automacao_id = inserir_automacao()
    modelo_roteirizado.roteiro(*final())
    execucao = rodar(modelo_roteirizado, automacao_id)

    usos = linhas(models.UsoModelo, models.UsoModelo.execucao_id == execucao.execucao_id)
    assert usos and {u.conversa_id for u in usos} == {execucao.conversa_id}
    assert {u.usuario_id for u in usos} == {ATENDENTE}


def test_o_log_so_leva_ids_e_situacao(banco, modelo_roteirizado, caplog):
    automacao_id = inserir_automacao(instrucao="Texto da instrução do M00001 que fica fora do log.")
    modelo_roteirizado.roteiro(*final("Texto da resposta que fica fora do log."))
    with caplog.at_level(logging.DEBUG):
        rodar(modelo_roteirizado, automacao_id)
    assert "fica fora do log" not in caplog.text
    assert f"automacao={automacao_id}" in caplog.text
