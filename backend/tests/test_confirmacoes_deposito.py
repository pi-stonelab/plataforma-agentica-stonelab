"""O depósito das prévias de automação: guarda, devolve depois de um reinício, apaga ao decidir e não deixa o conteúdo em
claro no banco. A prévia do chat segue só em memória e vencendo em 15 minutos."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from cryptography.fernet import Fernet
from ferramentas import catalogo, confirmacoes, diretorio
from pydantic import SecretStr
from sqlalchemy import select

from app import confirmacoes_banco, models
from app.config import configuracao
from app.credenciais_banco import Cifra
from app.db import SessaoLocal

ARGUMENTOS = {"id_cliente": "M00001", "categoria": "Maquininha", "resumo": "Maquininha não liga.", "impede_vender": "sim"}


class DepositoEmMemoria:
    """Faz o papel do banco: guarda cada pedido já em JSON, como o depósito de verdade faria."""

    def __init__(self):
        self.linhas = {}
        self.falha_ao_salvar = self.falha_ao_apagar = False

    def salvar(self, dados):
        if self.falha_ao_salvar:
            raise OSError("depósito fora do ar")
        self.linhas[dados["confirmacao_id"]] = json.dumps(dados)

    def apagar(self, confirmacao_id):
        if self.falha_ao_apagar:
            raise OSError("depósito fora do ar")
        self.linhas.pop(confirmacao_id, None)

    def carregar(self):
        return [json.loads(linha) for linha in self.linhas.values()]


@pytest.fixture
def ana(banco):
    return diretorio.buscar_usuario("F0001")


@pytest.fixture
def deposito(ana):
    deposito = DepositoEmMemoria()
    confirmacoes.ligar_deposito(deposito)
    return deposito


def montar_previa(usuario, origem=None, execucao_id="exec-a"):
    contexto = {"execucao_id": execucao_id, **({"origem": origem} if origem else {})}
    resposta = catalogo.executar("abrir_chamado", ARGUMENTOS, usuario, ("abrir_chamado",), contexto=contexto)
    assert resposta["status"] == "ok", resposta
    return resposta["dados"]["confirmacao_id"]


def reiniciar(deposito):
    """O processo caiu e subiu: a fila em memória some e o depósito devolve o que guardava."""
    confirmacoes.limpar()
    return confirmacoes.ligar_deposito(deposito)


# ---------------------------------------------------------------- o que vai para o depósito
def test_previa_de_automacao_e_guardada_e_a_do_chat_nao(ana, deposito):
    da_automacao = montar_previa(ana, origem="automacao")
    montar_previa(ana, execucao_id="exec-do-chat")
    assert list(deposito.linhas) == [da_automacao]


def test_previa_de_automacao_marcada_pelo_bloco_com_origem_tambem_e_guardada(ana, deposito):
    with confirmacoes.com_origem(confirmacoes.ORIGEM_AUTOMACAO):
        confirmacao_id = montar_previa(ana)
    assert list(deposito.linhas) == [confirmacao_id]


def test_depois_de_reiniciar_a_previa_volta_e_ainda_pode_ser_confirmada(ana, deposito):
    confirmacao_id = montar_previa(ana, origem="automacao")

    assert reiniciar(deposito) == 1

    (pendente,) = confirmacoes.pendentes(ana)
    assert (pendente["confirmacao_id"], pendente["expira_em"]) == (confirmacao_id, None)
    resultado = confirmacoes.confirmar(confirmacao_id, ana)
    assert resultado["status"] == "ok", resultado
    assert deposito.linhas == {}  # decidida: sai do depósito


def test_a_previa_devolvida_e_a_mesma_de_antes_da_queda(ana, deposito):
    confirmacao_id = montar_previa(ana, origem="automacao", execucao_id="exec-b")
    antes = confirmacoes.confirmacao_da_execucao("exec-b", ana)

    reiniciar(deposito)

    assert confirmacoes.confirmacao_da_execucao("exec-b", ana) == antes
    assert antes["id"] == confirmacao_id


def test_a_previa_devolvida_so_e_do_dono(ana, deposito):
    montar_previa(ana, origem="automacao")
    reiniciar(deposito)
    outra = diretorio.buscar_usuario("F0002")
    assert confirmacoes.pendentes(outra) == []


def test_ferramenta_que_saiu_do_catalogo_nao_volta(ana, deposito):
    montar_previa(ana, origem="automacao")
    deposito.linhas = {i: json.dumps({**json.loads(d), "ferramenta": "ferramenta_que_saiu"}) for i, d in deposito.linhas.items()}
    assert reiniciar(deposito) == 0
    assert confirmacoes.pendentes(ana) == []


def test_linha_que_o_codigo_nao_sabe_ler_fica_de_fora(ana, deposito):
    deposito.linhas["CONF-ESTRAGADA"] = json.dumps({"confirmacao_id": "CONF-ESTRAGADA"})
    assert reiniciar(deposito) == 0


# ---------------------------------------------------------------- a linha sai do depósito
def test_cancelar_apaga_do_deposito(ana, deposito):
    confirmacao_id = montar_previa(ana, origem="automacao")
    assert confirmacoes.cancelar(confirmacao_id, ana)["status"] == "ok"
    assert deposito.linhas == {}


def test_descartar_apaga_do_deposito_e_lembra_a_decisao(ana, deposito):
    confirmacao_id = montar_previa(ana, origem="automacao", execucao_id="exec-c")
    montar_previa(ana, origem="automacao", execucao_id="exec-d")

    assert confirmacoes.descartar_da_execucao({"exec-c"}, ana.id_usuario) == 1

    assert len(deposito.linhas) == 1 and confirmacao_id not in deposito.linhas
    assert confirmacoes.situacao_da_decisao(confirmacao_id, ana) == confirmacoes.CANCELADA
    assert confirmacoes.confirmacao_para_interface(confirmacao_id, ana) is None


def test_descartar_so_mexe_nas_previas_do_dono(ana, deposito):
    montar_previa(ana, origem="automacao", execucao_id="exec-e")
    assert confirmacoes.descartar_da_execucao({"exec-e"}, "F0002") == 0
    assert len(confirmacoes.pendentes(ana)) == 1


# ---------------------------------------------------------------- falha fechada
def test_sem_onde_guardar_a_previa_de_automacao_nao_chega_a_existir(ana, deposito):
    deposito.falha_ao_salvar = True
    resposta = catalogo.executar(
        "abrir_chamado", ARGUMENTOS, ana, ("abrir_chamado",), contexto={"execucao_id": "x", "origem": "automacao"}
    )
    assert (resposta["status"], resposta["tipo_erro"]) == ("erro", "integracao_indisponivel")
    assert resposta["mensagem"] == confirmacoes.MENSAGEM_PREVIA_NAO_GUARDADA
    assert confirmacoes.pendentes(ana) == []


def test_sem_apagar_do_deposito_a_confirmacao_nao_age_e_a_previa_continua(ana, deposito):
    confirmacao_id = montar_previa(ana, origem="automacao")
    deposito.falha_ao_apagar = True

    resultado = confirmacoes.confirmar(confirmacao_id, ana)

    assert (resultado["status"], resultado["tipo_erro"]) == ("erro", "integracao_indisponivel")
    assert [p["confirmacao_id"] for p in confirmacoes.pendentes(ana)] == [confirmacao_id]
    deposito.falha_ao_apagar = False
    assert confirmacoes.confirmar(confirmacao_id, ana)["status"] == "ok"  # tentar de novo funciona


def test_descartar_sem_apagar_do_deposito_devolve_tudo_para_a_fila(ana, deposito):
    montar_previa(ana, origem="automacao", execucao_id="exec-f")
    montar_previa(ana, origem="automacao", execucao_id="exec-f")
    deposito.falha_ao_apagar = True

    with pytest.raises(confirmacoes.DepositoIndisponivel):
        confirmacoes.descartar_da_execucao({"exec-f"}, ana.id_usuario)

    assert len(confirmacoes.pendentes(ana)) == 2


# ---------------------------------------------------------------- prazo e limites
def test_previa_de_automacao_nao_expira_e_a_do_chat_expira_em_15_minutos(ana, deposito, monkeypatch):
    da_automacao = montar_previa(ana, origem="automacao")
    do_chat = montar_previa(ana, execucao_id="exec-do-chat")
    monkeypatch.setattr(confirmacoes, "agora", lambda: datetime.now(UTC) + timedelta(days=30))

    assert [p["confirmacao_id"] for p in confirmacoes.pendentes(ana)] == [da_automacao]
    assert confirmacoes.situacao_da_decisao(do_chat, ana) == confirmacoes.EXPIRADA


def test_limite_da_automacao_e_separado_do_limite_do_chat(ana, deposito):
    for passo in range(confirmacoes.LIMITE_POR_USUARIO):
        montar_previa(ana, execucao_id=f"chat{passo}")
    montar_previa(ana, origem="automacao")  # o chat lotou o limite dele, a automação ainda cabe

    cheio = catalogo.executar("abrir_chamado", ARGUMENTOS, ana, ("abrir_chamado",), contexto={"execucao_id": "x"})
    assert cheio["mensagem"] == confirmacoes.MENSAGEM_PREVIAS_DA_PESSOA


def test_a_previa_51_da_automacao_e_recusada(ana, deposito):
    for passo in range(confirmacoes.LIMITE_POR_USUARIO_AUTOMACAO):
        montar_previa(ana, origem="automacao", execucao_id=f"auto{passo}")
    resposta = catalogo.executar(
        "abrir_chamado", ARGUMENTOS, ana, ("abrir_chamado",), contexto={"execucao_id": "x", "origem": "automacao"}
    )
    assert (resposta["status"], resposta["mensagem"]) == ("erro", confirmacoes.MENSAGEM_PREVIAS_DA_AUTOMACAO)


def test_sem_deposito_a_previa_de_automacao_fica_em_memoria_e_nao_expira(ana, monkeypatch):
    confirmacao_id = montar_previa(ana, origem="automacao")
    monkeypatch.setattr(confirmacoes, "agora", lambda: datetime.now(UTC) + timedelta(days=2))
    assert [p["confirmacao_id"] for p in confirmacoes.pendentes(ana)] == [confirmacao_id]


# ---------------------------------------------------------------- o formato guardado
@pytest.mark.parametrize(
    "valor",
    [
        None,
        True,
        7,
        1.5,
        "texto",
        Decimal("12.50"),
        date(2026, 12, 8),
        datetime(2026, 12, 8, 9, 30, tzinfo=UTC),
        ("a", 1, Decimal("0.1")),
        [1, (2, 3), {"x": date(2026, 1, 2)}],
        {"valor": Decimal("99.90"), "vencimento": date(2026, 12, 31), "parcelas": (1, 2, 3)},
    ],
)
def test_o_formato_guardado_devolve_o_mesmo_valor_com_o_mesmo_tipo(valor):
    guardado = json.loads(json.dumps(confirmacoes._para_json(valor)))
    devolvido = confirmacoes._de_json(guardado)
    assert devolvido == valor
    assert type(devolvido) is type(valor)


@pytest.mark.parametrize("valor", [{1, 2}, object(), {1: "chave que não é texto"}, {"$decimal": "1"}])
def test_tipo_que_o_deposito_nao_sabe_devolver_nao_se_guarda(valor):
    with pytest.raises(TypeError):
        confirmacoes._para_json(valor)


# ---------------------------------------------------------------- o depósito no banco, cifrado
@pytest.fixture
def chave():
    return Fernet.generate_key()


def linhas_do_banco():
    with SessaoLocal() as sessao:
        return list(sessao.scalars(select(models.ConfirmacaoPendente)))


def test_no_banco_o_pedido_fica_cifrado_e_volta_inteiro(ana, chave):
    confirmacoes.ligar_deposito(confirmacoes_banco.DepositoNoBanco(Cifra(chave)))
    confirmacao_id = montar_previa(ana, origem="automacao", execucao_id="exec-g")

    (linha,) = linhas_do_banco()
    assert (linha.id, linha.id_usuario, linha.execucao_id) == (confirmacao_id, "F0001", "exec-g")
    for claro in ("Maquininha", "M00001", "abrir_chamado", "F0001"):
        assert claro not in linha.dados_cifrados
    em_claro = json.loads(Cifra(chave).decifrar(linha.dados_cifrados))
    assert (em_claro["ferramenta"], em_claro["id_usuario"]) == ("abrir_chamado", "F0001")
    assert "Maquininha" in json.dumps(em_claro)

    assert reiniciar(confirmacoes_banco.DepositoNoBanco(Cifra(chave))) == 1
    assert confirmacoes.confirmar(confirmacao_id, ana)["status"] == "ok"
    assert linhas_do_banco() == []  # decidida: a linha sai


def test_gravar_de_novo_a_mesma_previa_troca_a_linha_e_nao_duplica(banco, chave):
    deposito = confirmacoes_banco.DepositoNoBanco(Cifra(chave))
    dados = {"confirmacao_id": "CONF-AAAAAAAAAA", "id_usuario": "F0001", "contexto": {"execucao_id": "e1"}}
    deposito.salvar(dados)
    deposito.salvar({**dados, "contexto": {"execucao_id": "e2"}})
    (linha,) = linhas_do_banco()
    assert linha.execucao_id == "e2"


def test_com_outra_chave_a_linha_fica_de_fora_sem_erro(ana, chave):
    confirmacoes.ligar_deposito(confirmacoes_banco.DepositoNoBanco(Cifra(chave)))
    montar_previa(ana, origem="automacao")

    assert reiniciar(confirmacoes_banco.DepositoNoBanco(Cifra(Fernet.generate_key()))) == 0

    assert confirmacoes.pendentes(ana) == []
    assert len(linhas_do_banco()) == 1  # a linha continua lá, para quem tiver a chave certa


def test_ligar_ao_processo_com_chave_guarda_no_banco_e_sem_chave_fica_em_memoria(ana, chave, monkeypatch):
    monkeypatch.setattr(configuracao, "chave_credenciais", SecretStr(chave.decode()))
    assert confirmacoes_banco.ligar_ao_processo() == 0
    montar_previa(ana, origem="automacao")
    assert len(linhas_do_banco()) == 1
    confirmacoes.limpar()
    assert confirmacoes_banco.ligar_ao_processo() == 1  # a API subiu de novo com a mesma chave
    assert len(confirmacoes.pendentes(ana)) == 1

    monkeypatch.setattr(configuracao, "chave_credenciais", None)
    assert confirmacoes_banco.ligar_ao_processo() == 0
    confirmacoes.limpar()
    montar_previa(ana, origem="automacao", execucao_id="exec-h")
    assert len(linhas_do_banco()) == 1  # sem chave nada novo foi para o banco
