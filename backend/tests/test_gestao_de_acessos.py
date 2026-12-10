"""Gestão de acessos: GET /acessos, PUT /acessos/{id} e DELETE /acessos/{id}.

Só o GestorDeAcessos (G0001 no seed) administra perfis, nunca o próprio. A mudança vale no pedido seguinte da pessoa.
"""

import pytest
from fastapi.testclient import TestClient
from ferramentas import dados_sinteticos
from sqlalchemy import select

from app import gestao_de_acessos as gestao
from app import models
from app.auth import criar_token
from app.db import Base, SessaoLocal, engine
from app.main import app
from app.seed import semear

from . import apoio_agente as apoio

SENHA = "senha-de-teste"
TODOS = ["Colaborador", "Supervisor", "Auditor", "AdminGlobal", "GestorDeAcessos"]
SEM_FERRAMENTAS = ["Auditor", "AdminGlobal", "GestorDeAcessos"]


@pytest.fixture
def cliente():
    apoio.mundo()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessaoLocal() as sessao:
        semear(sessao, SENHA)
    with TestClient(app) as cliente:
        yield cliente


def como(id_usuario):
    return {"Authorization": f"Bearer {criar_token(id_usuario)}"}


GESTOR = "G0001"


def listar(cliente, quem=GESTOR):
    return cliente.get("/acessos", headers=como(quem))


def atribuir(cliente, id_alvo, perfil, quem=GESTOR):
    return cliente.put(f"/acessos/{id_alvo}", json={"perfil": perfil}, headers=como(quem))


def remover(cliente, id_alvo, quem=GESTOR):
    return cliente.delete(f"/acessos/{id_alvo}", headers=como(quem))


def perfil_no_banco(id_usuario):
    with SessaoLocal() as sessao:
        return sessao.get(models.Usuario, id_usuario).perfil


def eventos():
    with SessaoLocal() as sessao:
        return [(e.id_usuario, e.acao, e.alvo, e.permitido) for e in sessao.scalars(select(models.Auditoria))]


def pessoa(lista, id_usuario):
    return next(p for p in lista.json()["pessoas"] if p["id"] == id_usuario)


# ---------------------------------------------------------------- quem pode
@pytest.mark.parametrize("quem", ["F0001", "F0006", "F0012", "F0013"])  # colaborador, supervisor, auditor, admin
def test_so_o_gestor_usa_as_rotas(cliente, quem):
    assert listar(cliente, quem).status_code == 403
    assert atribuir(cliente, "F0002", "Supervisor", quem).status_code == 403
    assert remover(cliente, "F0002", quem).status_code == 403
    assert perfil_no_banco("F0002") == "Colaborador"


def test_sem_token_responde_401(cliente):
    assert cliente.get("/acessos").status_code == 401
    assert cliente.put("/acessos/F0001", json={"perfil": "Supervisor"}).status_code == 401


def test_gestor_nao_altera_o_proprio_perfil(cliente):
    for resposta in (atribuir(cliente, GESTOR, "AdminGlobal"), remover(cliente, GESTOR)):
        assert resposta.status_code == 403
        assert resposta.json() == {"detail": gestao.MENSAGEM_PROPRIO_PERFIL}
    assert perfil_no_banco(GESTOR) == "GestorDeAcessos"


# ---------------------------------------------------------------- listar
def test_lista_traz_todas_as_contas_com_o_formato_do_contrato(cliente):
    resposta = listar(cliente)
    assert resposta.status_code == 200
    pessoas = resposta.json()["pessoas"]
    assert len(pessoas) == 16
    assert [p["nome"] for p in pessoas] == sorted(p["nome"] for p in pessoas)
    ana = pessoa(resposta, "F0001")
    assert set(ana) == {"id", "nome", "email", "perfil", "area", "situacao", "perfis_possiveis", "voce"}
    assert (ana["perfil"], ana["area"], ana["situacao"], ana["voce"]) == (
        "Colaborador", "AtendimentoCliente", "ativo", False,
    )
    assert ana["perfis_possiveis"] == TODOS


def test_so_o_proprio_gestor_aparece_como_voce(cliente):
    assert [p["id"] for p in listar(cliente).json()["pessoas"] if p["voce"]] == [GESTOR]


def test_quem_nao_tem_area_ou_cargo_so_recebe_perfis_sem_ferramentas(cliente):
    lista = listar(cliente)
    assert pessoa(lista, "F0012")["perfis_possiveis"] == SEM_FERRAMENTAS  # auditor: cargo sem área
    assert pessoa(lista, "F0013")["perfis_possiveis"] == SEM_FERRAMENTAS  # admin: cargo sem área
    assert pessoa(lista, GESTOR)["perfis_possiveis"] == SEM_FERRAMENTAS  # sem cargo no diretório


def test_inativo_aparece_como_inativo(cliente):
    assert pessoa(listar(cliente), "F0014")["situacao"] == "inativo"


def test_diretorio_fora_do_ar_responde_503(cliente, monkeypatch):
    original = dados_sinteticos.buscar_funcionario
    token = como(GESTOR)  # o G0001 não tem cargo: a porta 1 dele não consulta o diretório

    def fora_do_ar(id_funcionario):
        raise ConnectionError("integração indisponível")

    monkeypatch.setattr(dados_sinteticos, "buscar_funcionario", fora_do_ar)
    assert cliente.get("/acessos", headers=token).status_code == 503
    monkeypatch.setattr(dados_sinteticos, "buscar_funcionario", original)


# ---------------------------------------------------------------- atribuir
def test_atribuir_muda_o_perfil_e_vale_no_pedido_seguinte(cliente):
    token_da_ana = como("F0001")  # emitido antes da mudança
    assert cliente.get("/me", headers=token_da_ana).json()["perfil"] == "Colaborador"
    resposta = atribuir(cliente, "F0001", "Supervisor")
    assert resposta.status_code == 200
    assert resposta.json()["perfil"] == "Supervisor"
    assert perfil_no_banco("F0001") == "Supervisor"
    assert cliente.get("/me", headers=token_da_ana).json()["perfil"] == "Supervisor"


def test_atribuir_grava_a_auditoria_sem_nome(cliente):
    atribuir(cliente, "F0001", "Supervisor")
    assert (GESTOR, "ATRIBUIR_ROLE:Supervisor", "F0001", True) in eventos()
    assert all("Ana" not in alvo for _, _, alvo, _ in eventos())


def test_mesmo_perfil_nao_muda_nada_nem_grava(cliente):
    resposta = atribuir(cliente, "F0001", "Colaborador")
    assert resposta.status_code == 200
    assert eventos() == []


@pytest.mark.parametrize("id_alvo", ["F0012", "F0013", GESTOR])
def test_perfil_com_ferramentas_e_recusado_para_quem_nao_tem_area_ou_cargo(cliente, id_alvo):
    antes = perfil_no_banco(id_alvo)
    for perfil in ("Colaborador", "Supervisor"):
        resposta = atribuir(cliente, id_alvo, perfil, quem="F0001" if id_alvo == GESTOR else GESTOR)
        assert resposta.status_code in (403, 422)
    assert perfil_no_banco(id_alvo) == antes


def test_perfil_com_ferramentas_e_recusado_com_o_motivo(cliente):
    resposta = atribuir(cliente, "F0012", "Colaborador")
    assert resposta.status_code == 422
    assert "área" in resposta.json()["detail"]


def test_perfil_desconhecido_e_recusado(cliente):
    assert atribuir(cliente, "F0001", "Root").status_code == 422
    assert atribuir(cliente, "F0001", "").status_code == 422
    assert perfil_no_banco("F0001") == "Colaborador"


def test_pessoa_inexistente_responde_404(cliente):
    assert atribuir(cliente, "F9999", "Supervisor").status_code == 404
    assert remover(cliente, "F9999").status_code == 404


def test_sair_de_supervisor_apaga_as_areas_extras(cliente):
    with SessaoLocal() as sessao:
        sessao.get(models.Usuario, "F0006").areas_extras = ["financeiro"]
        sessao.commit()
    atribuir(cliente, "F0006", "Colaborador")
    atribuir(cliente, "F0006", "Supervisor")
    with SessaoLocal() as sessao:
        assert sessao.get(models.Usuario, "F0006").areas_extras == []


def test_novo_gestor_administra_e_o_antigo_pode_tirar_o_dele(cliente):
    assert atribuir(cliente, "F0001", "GestorDeAcessos").status_code == 200
    assert listar(cliente, "F0001").status_code == 200
    assert atribuir(cliente, "F0001", "Colaborador").status_code == 200
    assert listar(cliente, "F0001").status_code == 403


def test_auditoria_fora_do_ar_nao_muda_o_perfil(cliente, monkeypatch):
    def falha(_evento):
        raise RuntimeError("banco da auditoria fora")

    monkeypatch.setattr(gestao, "gravar_evento", falha)
    assert atribuir(cliente, "F0001", "Supervisor").status_code == 403
    assert remover(cliente, "F0001").status_code == 403
    assert perfil_no_banco("F0001") == "Colaborador"


# ---------------------------------------------------------------- remover
def test_remover_tira_o_acesso_na_hora(cliente):
    token_da_ana = como("F0001")
    resposta = remover(cliente, "F0001")
    assert resposta.status_code == 200
    assert resposta.json()["perfil"] is None
    assert perfil_no_banco("F0001") == gestao.SEM_PERFIL
    assert cliente.get("/me", headers=token_da_ana).status_code == 401
    with SessaoLocal() as sessao:
        email = sessao.get(models.Usuario, "F0001").email
    assert cliente.post("/auth/login", json={"email": email, "senha": SENHA}).status_code == 401
    assert (GESTOR, "REMOVER_ROLE", "F0001", True) in eventos()


def test_remover_de_quem_ja_esta_sem_acesso_responde_409(cliente):
    remover(cliente, "F0001")
    resposta = remover(cliente, "F0001")
    assert resposta.status_code == 409
    assert resposta.json() == {"detail": gestao.MENSAGEM_JA_SEM_ACESSO}


def test_devolver_o_acesso_com_um_perfil(cliente):
    remover(cliente, "F0001")
    assert pessoa(listar(cliente), "F0001")["perfil"] is None
    assert atribuir(cliente, "F0001", "Colaborador").status_code == 200
    assert cliente.get("/me", headers=como("F0001")).status_code == 200


def test_quem_foi_removido_nao_aparece_como_outro_perfil(cliente):
    remover(cliente, "F0006")
    assert pessoa(listar(cliente), "F0006")["perfil"] is None


# ---------------------------------------------------------------- conta nova
def criar(cliente, quem=GESTOR, **dados):
    corpo = {"nome": "Paula Nova", "email": "paula.nova@stonesim.example", "perfil": "Auditor", **dados}
    return cliente.post("/acessos", json=corpo, headers=como(quem))


def test_lista_diz_quais_perfis_uma_conta_nova_pode_ter(cliente):
    assert listar(cliente).json()["perfis_para_conta_nova"] == SEM_FERRAMENTAS


def test_gestor_cria_conta_e_ela_aparece_na_lista(cliente):
    resposta = criar(cliente, email="  Paula.Nova@StoneSim.example ")
    assert resposta.status_code == 201
    nova = resposta.json()
    assert nova["id"].startswith(gestao.PREFIXO_DE_CONTA_NOVA)
    assert (nova["nome"], nova["email"], nova["perfil"], nova["area"], nova["voce"]) == (
        "Paula Nova", "paula.nova@stonesim.example", "Auditor", None, False,
    )
    assert pessoa(listar(cliente), nova["id"]) == nova
    assert cliente.get("/me", headers=como(nova["id"])).json()["perfil"] == "Auditor"


def test_conta_nova_fica_na_auditoria_antes_de_existir(cliente):
    nova = criar(cliente).json()
    assert (GESTOR, "CRIAR_CONTA:Auditor", nova["id"], True) in eventos()


def test_conta_nova_nao_tem_senha_conhecida(cliente):
    criar(cliente)
    for senha in (SENHA, "", "Auditor"):
        resposta = cliente.post("/auth/login", json={"email": "paula.nova@stonesim.example", "senha": senha or "x"})
        assert resposta.status_code == 401


@pytest.mark.parametrize("quem", ["F0001", "F0006", "F0012", "F0013"])
def test_so_o_gestor_cria_conta(cliente, quem):
    assert criar(cliente, quem).status_code == 403
    assert len(listar(cliente).json()["pessoas"]) == 16


@pytest.mark.parametrize("perfil", ["Colaborador", "Supervisor"])
def test_conta_nova_nao_recebe_perfil_com_ferramentas(cliente, perfil):
    resposta = criar(cliente, perfil=perfil)
    assert resposta.status_code == 422
    assert resposta.json() == {"detail": gestao.MENSAGEM_PERFIL_DE_CONTA_NOVA}


def test_email_repetido_responde_409_mesmo_com_maiusculas(cliente):
    criar(cliente)
    assert criar(cliente, email="PAULA.NOVA@stonesim.example").status_code == 409
    with SessaoLocal() as sessao:
        email_da_ana = sessao.get(models.Usuario, "F0001").email
    resposta = criar(cliente, email=email_da_ana)
    assert resposta.status_code == 409
    assert resposta.json() == {"detail": gestao.MENSAGEM_EMAIL_REPETIDO}


@pytest.mark.parametrize("email", ["sem-arroba", "a@b", "a b@c.example", "x@y.example\nBcc: z@w.example", "a" * 250 + "@b.example"])
def test_email_invalido_responde_422(cliente, email):
    assert criar(cliente, email=email).status_code == 422


@pytest.mark.parametrize("nome", ["", " ", "A", "Ana\u0000Lima", "x" * 121])
def test_nome_invalido_responde_422(cliente, nome):
    assert criar(cliente, nome=nome).status_code == 422


def test_conta_nova_de_gestor_administra(cliente):
    nova = criar(cliente, perfil="GestorDeAcessos").json()
    assert listar(cliente, nova["id"]).status_code == 200
    assert atribuir(cliente, GESTOR, "Auditor", quem=nova["id"]).status_code == 200


def test_auditoria_fora_do_ar_nao_cria_conta(cliente, monkeypatch):
    def falha(_evento):
        raise RuntimeError("banco da auditoria fora")

    monkeypatch.setattr(gestao, "gravar_evento", falha)
    assert criar(cliente).status_code == 403
    assert len(listar(cliente).json()["pessoas"]) == 16


def test_seed_de_novo_nao_mexe_na_conta_nova_nem_nas_da_demo(cliente):
    nova = criar(cliente).json()
    atribuir(cliente, "F0001", "Supervisor")
    with SessaoLocal() as sessao:
        assert semear(sessao, SENHA) == []
    assert pessoa(listar(cliente), nova["id"])["perfil"] == "Auditor"
    assert perfil_no_banco("F0001") == "Supervisor"
    assert len(listar(cliente).json()["pessoas"]) == 17


# ---------------------------------------------------------------- primeiro gestor com e-mail do .env
def test_gestor_inicial_usa_o_email_do_env(monkeypatch):
    from app.config import configuracao

    apoio.mundo()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(configuracao, "gestor_inicial_email", " Gestora@Stonelab.test ")
    with SessaoLocal() as sessao:
        semear(sessao, SENHA)
        assert sessao.get(models.Usuario, GESTOR).email == "gestora@stonelab.test"


def test_banco_ja_semeado_passa_a_usar_o_email_do_env(cliente, monkeypatch):
    from app import seed
    from app.config import configuracao

    monkeypatch.setattr(configuracao, "gestor_inicial_email", "gestora@stonelab.test")
    with SessaoLocal() as sessao:
        assert "atualizado" in seed.atualizar_email_do_gestor(sessao)
        assert sessao.get(models.Usuario, GESTOR).email == "gestora@stonelab.test"
        assert seed.atualizar_email_do_gestor(sessao) is None  # de novo: nada a fazer


def test_email_do_env_ja_usado_por_outra_conta_nao_e_aplicado(cliente, monkeypatch):
    from app import seed
    from app.config import configuracao

    with SessaoLocal() as sessao:
        email_da_ana = sessao.get(models.Usuario, "F0001").email
        monkeypatch.setattr(configuracao, "gestor_inicial_email", email_da_ana)
        assert "não aplicado" in seed.atualizar_email_do_gestor(sessao)
        assert sessao.get(models.Usuario, GESTOR).email != email_da_ana


def test_email_invalido_no_env_para_o_seed(monkeypatch):
    from app import seed
    from app.config import configuracao

    monkeypatch.setattr(configuracao, "gestor_inicial_email", "sem-arroba")
    with pytest.raises(ValueError, match="GESTOR_INICIAL_EMAIL"):
        seed.email_do_gestor_inicial()
