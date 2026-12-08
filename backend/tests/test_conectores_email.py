"""`enviar_email` com os três tipos de destinatário e as quatro formas de envio (plataforma, SMTP próprio, Gmail, Outlook).

O servidor SMTP, o Google e a Microsoft são os de teste locais (formato das APIs reais). O que se prova é o efeito: o que
chegou a cada servidor, e que a forma escolhida nunca é trocada em silêncio.
"""

import json
from datetime import timedelta
from email import message_from_bytes, policy

import pytest
from ferramentas import (
    catalogo,
    confirmacoes,
    dados_sinteticos,
    email_smtp,
    governanca,
    leitura_de_terceiros,
    lojista,
)
from ferramentas.base import ErroFerramenta
from ferramentas.comunicacao.enviar_email.func import AVISO_ENDERECO_DE_EXEMPLO
from ferramentas.confirmacoes import MENSAGEM_CONFERIR_DESTINATARIO, MENSAGEM_DIGITAR_ENDERECO
from ferramentas.integracoes import contas, credenciais, envio_de_email
from ferramentas.integracoes.email import smtp_proprio

from app import models
from app.db import SessaoLocal
from app.main import app
from app.rotas.conversas import obter_llm
from app.seed import semear_agentes

from . import apoio_smtp
from .apoio_conectores import ANA, SUPERVISOR, cabecalho_de, cartoes, cpf_formatado_de_teste
from .apoio_escritorio import (
    GoogleDeTeste,
    MicrosoftDeTeste,
    ServidorDeEscritorio,
    ambiente_da_microsoft,
    ambiente_do_google,
)
from .apoio_ferramentas import (
    FUNCIONARIO_DO_CARGO,
    limpar_estado,
    mundo_do_mock,
    usuario_do_diretorio,
)
from .apoio_smtp import REMETENTE_DA_SUITE, ServidorSmtp, enviadas
from .test_conversas import ModeloRoteirizado

# Montados na hora: a regressão de LGPD recusa CPF válido e e-mail de domínio real escritos no arquivo.
ANA_GMAIL = "ana@" + "gmail.com"
ANA_ICLOUD = "ana@" + "icloud.com"
CPF_DO_TITULAR = cpf_formatado_de_teste()

ENVIAR = "enviar_email"
AGENTE = (ENVIAR,)
CARTEIRA_DA_ANA, FORA_DA_CARTEIRA = "M00001", "M00005"
EXTERNO = "parceiro@empresa.example"
OUTRA_CONTA = "outra.pessoa@empresa.example"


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
def google_no_ar(monkeypatch):
    dados = GoogleDeTeste()
    with ServidorDeEscritorio(dados) as servidor:
        for nome, valor in ambiente_do_google(servidor).items():
            monkeypatch.setenv(nome, valor)
        yield dados


@pytest.fixture
def microsoft_no_ar(monkeypatch):
    dados = MicrosoftDeTeste()
    with ServidorDeEscritorio(dados) as servidor:
        for nome, valor in ambiente_da_microsoft(servidor).items():
            monkeypatch.setenv(nome, valor)
        yield dados


@pytest.fixture
def smtp_da_pessoa(monkeypatch):
    """O servidor de e-mail que uma pessoa cadastraria em Conectores (local, então só com a permissão de desenvolvimento)."""
    with ServidorSmtp() as servidor:
        monkeypatch.setenv("EMAIL_SMTP_PERMITIR_LOCAL", "1")
        monkeypatch.setattr(smtp_proprio, "PORTAS_LOCAIS", (servidor.porta,))
        yield servidor


def dados_do_smtp(servidor, **mudancas):
    return {
        "host": "127.0.0.1", "porta": servidor.porta, "seguranca": "nenhuma", "usuario": apoio_smtp.USUARIO,
        "senha": apoio_smtp.SENHA, "remetente": "ana@minha-empresa.example", **mudancas,
    }


def preparar(usuario, **argumentos):
    return catalogo.executar(ENVIAR, {"assunto": "Assunto", "corpo": "Texto do e-mail.", **argumentos}, usuario, AGENTE)


def conectar(conta, pessoa, servico):
    """Liga o cartão como a pessoa ligaria: consentimento na tela do serviço e volta com o código."""
    cartao = contas.buscar(conta)
    codigo, estado = servico.consentir(pessoa, contas.autorizar(pessoa, cartao))
    contas.concluir_retorno(cartao.conector, estado, codigo)


def escolher(rota, pessoa=ANA):
    envio_de_email.provedor().guardar(pessoa, rota)


def mime(bruto):
    return message_from_bytes(bruto, policy=policy.default)


def email_do_funcionario(id_funcionario):
    return dados_sinteticos.contato_do_funcionario(id_funcionario)["email"]


# --- os três tipos de destinatário -------------------------------------------------------------------------------


def test_contato_do_lojista_continua_funcionando_e_sai_para_o_cadastro(ana):
    previa = preparar(ana, id_cliente=CARTEIRA_DA_ANA, papel_contato="financeiro")
    assert previa["status"] == "ok" and previa["dados"]["para"]["codigo"] == CARTEIRA_DA_ANA
    assert "destinatario_externo" not in previa["dados"]
    assert confirmacoes.confirmar(previa["dados"]["confirmacao_id"], ana)["status"] == "ok"
    assert len(enviadas()) == 1 and enviadas()[0]["para"] != EXTERNO


def test_colega_recebe_pelo_id_do_funcionario_com_o_endereco_mascarado_na_previa(ana):
    previa = preparar(ana, id_funcionario="F0006")
    texto = json.dumps(previa, ensure_ascii=False)
    assert previa["status"] == "ok" and previa["dados"]["para"]["codigo"] == "F0006"
    assert email_do_funcionario("F0006") not in texto and previa["dados"]["para"]["email"].startswith("p***@")
    assert "destinatario_externo" not in previa["dados"]
    resultado = confirmacoes.confirmar(previa["dados"]["confirmacao_id"], ana)  # colega: não pede conferência
    assert resultado["status"] == "ok" and resultado["dados"]["para"] == {"codigo": "F0006", "papel": "funcionario"}
    assert enviadas()[0]["para"] == email_do_funcionario("F0006")


@pytest.mark.parametrize("id_funcionario", ["F9999", "F0014", "colega", "F123"])
def test_colega_inexistente_desligado_ou_fora_do_formato_nao_prepara(ana, id_funcionario):
    resposta = preparar(ana, id_funcionario=id_funcionario)
    assert resposta["status"] == "erro" and resposta["tipo_erro"] in ("nao_encontrado", "parametro_invalido")
    assert confirmacoes.pendentes(ana) == []


def test_endereco_digitado_avisa_marca_como_externo_e_so_sai_com_a_conferencia(ana):
    previa = preparar(ana, endereco=EXTERNO)
    dados = previa["dados"]
    assert dados["destinatario_externo"] is True and dados["endereco_digitado"] == EXTERNO and dados["aviso"]
    assert "enviado_por" not in dados  # a conta da pessoa é do cartão, não do modelo
    cartao = confirmacoes.confirmacao_para_interface(dados["confirmacao_id"], ana)
    assert cartao["destinatario_externo"] is True and cartao["aviso"] == dados["aviso"]
    assert {"rotulo": "Enviado por", "valor": "Conta da plataforma"} in cartao["campos"]

    recusa = confirmacoes.confirmar(dados["confirmacao_id"], ana)
    assert recusa["tipo_erro"] == "parametro_invalido" and recusa["mensagem"] == MENSAGEM_CONFERIR_DESTINATARIO
    assert enviadas() == [] and confirmacoes.pendentes(ana)  # a prévia não foi gasta
    recusa_de_novo = confirmacoes.confirmar(dados["confirmacao_id"], ana, destinatario_conferido=False)
    assert recusa_de_novo["status"] == "erro" and enviadas() == []

    feito = confirmacoes.confirmar(dados["confirmacao_id"], ana, destinatario_conferido=True)
    assert feito["status"] == "ok" and feito["dados"]["para"] == {"papel": "endereco_digitado"}
    assert [e["para"] for e in enviadas()] == [EXTERNO]


def test_conferencia_so_vale_com_o_valor_verdadeiro(ana):
    confirmacao_id = preparar(ana, endereco=EXTERNO)["dados"]["confirmacao_id"]
    for valor in ("true", 1, None, "sim"):
        assert confirmacoes.confirmar(confirmacao_id, ana, destinatario_conferido=valor)["status"] == "erro"
    assert enviadas() == []


def test_a_conferencia_nao_deixa_outra_pessoa_confirmar_a_previa(engine, ana):
    confirmacao_id = preparar(ana, endereco=EXTERNO)["dados"]["confirmacao_id"]
    outra = usuario_do_diretorio(engine, FUNCIONARIO_DO_CARGO["supervisor_atendimento"])
    resposta = confirmacoes.confirmar(confirmacao_id, outra, destinatario_conferido=True)
    assert resposta["status"] == "erro" and enviadas() == []
    assert confirmacoes.confirmar(confirmacao_id, ana, destinatario_conferido=True)["status"] == "ok"


@pytest.mark.parametrize(
    "argumentos",
    [
        {},
        {"id_cliente": CARTEIRA_DA_ANA, "endereco": EXTERNO},
        {"id_funcionario": "F0006", "endereco": EXTERNO},
        {"id_cliente": CARTEIRA_DA_ANA, "id_funcionario": "F0006"},
        {"endereco": EXTERNO, "papel_contato": "financeiro"},
        {"id_funcionario": "F0006", "papel_contato": "financeiro"},
    ],
)
def test_o_destinatario_e_exatamente_um_dos_tres(ana, argumentos):
    resposta = preparar(ana, **argumentos)
    assert resposta["tipo_erro"] == "parametro_invalido" and confirmacoes.pendentes(ana) == []


@pytest.mark.parametrize("endereco", ["sem-arroba", "a@b", "dois@@x.example", "nome com espaco@x.example", "a@x.example\nBcc: b@y.example"])
def test_endereco_digitado_invalido_nao_prepara(ana, endereco):
    assert preparar(ana, endereco=endereco)["tipo_erro"] == "parametro_invalido"


def test_lojista_fora_da_carteira_continua_recusado(ana):
    assert preparar(ana, id_cliente=FORA_DA_CARTEIRA)["tipo_erro"] == "permissao_negada"


@pytest.mark.parametrize("destino", [{"id_funcionario": "F0006"}, {"endereco": EXTERNO}])
def test_texto_para_colega_ou_externo_nao_cita_lojista_de_fora_da_carteira(ana, destino):
    recusa = preparar(ana, **destino, corpo=f"O lojista {FORA_DA_CARTEIRA} está com problema.")
    assert recusa["tipo_erro"] == "permissao_negada" and FORA_DA_CARTEIRA not in recusa["mensagem"]
    assert confirmacoes.pendentes(ana) == []
    assert preparar(ana, **destino, corpo=f"O lojista {CARTEIRA_DA_ANA} está com problema.")["status"] == "ok"


@pytest.mark.parametrize("citado", ["m00005", "M 00005", "M-00005", "M.00005", "m_00005"])
@pytest.mark.parametrize("destino", [{"id_funcionario": "F0006"}, {"endereco": EXTERNO}])
def test_codigo_de_fora_da_carteira_escrito_de_outro_jeito_tambem_e_recusado(ana, destino, citado):
    recusa = preparar(ana, **destino, corpo=f"O lojista {citado} está com problema.")
    assert recusa["tipo_erro"] == "permissao_negada" and confirmacoes.pendentes(ana) == []


def test_email_ao_contato_do_lojista_nao_cita_outro_lojista_de_fora_da_carteira(ana):
    recusa = preparar(ana, id_cliente=CARTEIRA_DA_ANA, corpo=f"Comparando com o {FORA_DA_CARTEIRA}, sua taxa é menor.")
    assert recusa["tipo_erro"] == "permissao_negada" and FORA_DA_CARTEIRA not in recusa["mensagem"]
    assert confirmacoes.pendentes(ana) == []
    assert preparar(ana, id_cliente=CARTEIRA_DA_ANA, corpo=f"Sobre o {CARTEIRA_DA_ANA}: tudo certo.")["status"] == "ok"


def test_tentativa_de_smtp_conta_antes_de_consultar_o_dns_do_servidor(api, monkeypatch):
    consultas = []
    monkeypatch.setattr(email_smtp, "_resolver", lambda *a, **k: consultas.append(1) or [(2, 1, 6, "", ("10.0.0.5", 587))])
    corpo = {"host": "smtp.interno.example", "porta": 587, "seguranca": "starttls", "usuario": "ana@minha-empresa.example", "senha": "s"}
    respostas = [api.post("/conectores/smtp", json=corpo, headers=cabecalho_de(api, ANA)).status_code for _ in range(8)]
    assert respostas[-1] == 429 and len(consultas) < 8  # no teto, o nome digitado nem chega ao DNS


def test_carteira_que_muda_depois_da_previa_barra_o_envio_a_endereco_digitado(ana, monkeypatch):
    confirmacao_id = preparar(ana, endereco=EXTERNO, corpo=f"Sobre o {CARTEIRA_DA_ANA}.")["dados"]["confirmacao_id"]

    def sem_acesso(usuario, codigo):
        raise ErroFerramenta("permissao_negada", "Acesso não permitido.")

    monkeypatch.setattr(lojista, "exigir_acesso", sem_acesso)
    resposta = confirmacoes.confirmar(confirmacao_id, ana, destinatario_conferido=True)
    assert resposta["status"] == "erro" and enviadas() == []


def test_texto_para_endereco_digitado_sai_com_cpf_cartao_e_email_mascarados(ana):
    corpo = "CPF 123.456.789-09, cartão 4111 1111 1111 1111, fale com fulano@cliente.example."
    previa = preparar(ana, endereco=EXTERNO, corpo=corpo)
    for texto in (json.dumps(previa, ensure_ascii=False),):
        assert "123.456.789-09" not in texto and "4111 1111 1111 1111" not in texto and "fulano@cliente.example" not in texto
    confirmacoes.confirmar(previa["dados"]["confirmacao_id"], ana, endereco_digitado=EXTERNO)  # tem dado sensível
    enviado = enviadas()[0]["corpo"]
    assert "123.456.789-09" not in enviado and "4111 1111 1111 1111" not in enviado and "fulano@cliente.example" not in enviado


def test_endereco_digitado_recebe_o_e_mail_de_verdade_sem_marca_de_teste(ana):
    confirmacoes.confirmar(preparar(ana, endereco=EXTERNO, assunto="Assunto real")["dados"]["confirmacao_id"], ana, destinatario_conferido=True)
    (enviado,) = enviadas()
    assert enviado["para"] == EXTERNO and enviado["assunto"] == "Assunto real"


def test_registro_nunca_leva_o_endereco_digitado_nem_o_texto(ana):
    confirmacao_id = preparar(ana, endereco=EXTERNO, corpo="Texto que não vai para o registro.")["dados"]["confirmacao_id"]
    confirmacoes.confirmar(confirmacao_id, ana, destinatario_conferido=True)
    texto = json.dumps(governanca.REGISTROS)
    assert EXTERNO not in texto and "Texto que não vai" not in texto


# --- Gmail e Outlook ---------------------------------------------------------------------------------------------


def test_gmail_envia_pela_conta_da_pessoa_sem_reply_to_e_a_previa_mostra_de_onde_sai(ana, google_no_ar):
    conectar("gmail", ANA, google_no_ar)
    escolher("gmail")
    previa = preparar(ana, id_funcionario="F0006", assunto="Pelo Gmail")
    cartao = confirmacoes.confirmacao_para_interface(previa["dados"]["confirmacao_id"], ana)
    assert {"rotulo": "Enviado por", "valor": "Gmail: f0001@conta.example"} in cartao["campos"]
    resultado = confirmacoes.confirmar(previa["dados"]["confirmacao_id"], ana)
    assert resultado["status"] == "ok" and resultado["mensagem"] == "E-mail enviado por Gmail." and resultado["dados"]["rota"] == "gmail"
    assert enviadas() == []  # nada saiu pela plataforma
    [bruto] = google_no_ar.enviadas[ANA]
    mensagem = mime(bruto)
    assert mensagem["To"] == email_do_funcionario("F0006") and mensagem["Subject"] == "Pelo Gmail"
    assert "f0001@conta.example" in mensagem["From"] and mensagem["Reply-To"] is None
    assert REMETENTE_DA_SUITE not in mensagem["From"]


def test_outlook_envia_pela_conta_microsoft_da_pessoa(ana, microsoft_no_ar):
    conectar("outlook", ANA, microsoft_no_ar)
    escolher("outlook")
    confirmacao_id = preparar(ana, endereco=EXTERNO, assunto="Pelo Outlook")["dados"]["confirmacao_id"]
    resultado = confirmacoes.confirmar(confirmacao_id, ana, destinatario_conferido=True)
    assert resultado["status"] == "ok" and resultado["dados"]["rota"] == "outlook" and enviadas() == []
    [bruto] = microsoft_no_ar.enviadas[ANA]
    mensagem = mime(bruto)
    assert mensagem["To"] == EXTERNO and mensagem["Subject"] == "Pelo Outlook" and mensagem["Reply-To"] is None


def test_outlook_sem_caixa_de_email_nao_diz_que_enviou(ana, microsoft_no_ar):
    conectar("outlook", ANA, microsoft_no_ar)
    escolher("outlook")
    confirmacao_id = preparar(ana, endereco=EXTERNO, assunto="Sem caixa")["dados"]["confirmacao_id"]
    corpo = json.dumps({"error": {"code": "MailboxNotEnabledForRESTAPI", "message": "Sem caixa."}}).encode()
    microsoft_no_ar.proximas.append((404, {"Content-Type": "application/json"}, corpo))
    resultado = confirmacoes.confirmar(confirmacao_id, ana, destinatario_conferido=True)
    assert resultado["status"] == "erro" and resultado["tipo_erro"] == "integracao_indisponivel"
    assert "caixa de e-mail do Outlook" in resultado["mensagem"] and "mensagem enviada" not in resultado["mensagem"].lower()
    assert microsoft_no_ar.enviadas == {} and enviadas() == []


def test_gmail_so_tem_o_escopo_de_envio_e_nao_le_a_caixa(ana, google_no_ar):
    conectar("gmail", ANA, google_no_ar)
    assert credenciais.provedor().ler(ANA, "google_workspace").escopos == {
        "https://www.googleapis.com/auth/gmail.send", "openid", "email"
    }


def test_gmail_envia_ao_colega_de_verdade(ana, google_no_ar):
    conectar("gmail", ANA, google_no_ar)
    escolher("gmail")
    confirmacoes.confirmar(preparar(ana, id_funcionario="F0006")["dados"]["confirmacao_id"], ana)
    assert mime(google_no_ar.enviadas[ANA][0])["To"] == dados_sinteticos.contato_do_funcionario("F0006")["email"]


def test_forma_escolhida_sem_conta_nao_troca_em_silencio_nem_monta_a_previa(ana):
    for rota, nome in (("gmail", "Gmail"), ("outlook", "Outlook"), ("smtp_proprio", "SMTP próprio")):
        escolher(rota)
        resposta = preparar(ana, id_funcionario="F0006")
        assert resposta["tipo_erro"] == "integracao_indisponivel" and "Conectores" in resposta["mensagem"], nome
        assert resposta["mensagem"].endswith("Nada foi enviado.")
    assert enviadas() == [] and confirmacoes.pendentes(ana) == []


def test_conta_desconectada_entre_a_previa_e_a_confirmacao_nao_envia_por_outro_lado(ana, google_no_ar):
    conectar("gmail", ANA, google_no_ar)
    escolher("gmail")
    confirmacao_id = preparar(ana, id_funcionario="F0006")["dados"]["confirmacao_id"]
    assert contas.desconectar(ANA, contas.buscar("gmail"))
    resultado = confirmacoes.confirmar(confirmacao_id, ana)
    assert resultado["status"] == "erro" and resultado["tipo_erro"] == "integracao_indisponivel"
    assert "Conectores" in resultado["mensagem"] and enviadas() == [] and google_no_ar.enviadas == {}


def test_a_forma_vale_a_do_momento_da_previa_mesmo_se_a_preferencia_mudar_depois(ana, google_no_ar):
    confirmacao_id = preparar(ana, id_funcionario="F0006")["dados"]["confirmacao_id"]  # plataforma
    conectar("gmail", ANA, google_no_ar)
    escolher("gmail")
    resultado = confirmacoes.confirmar(confirmacao_id, ana)
    assert resultado["dados"]["rota"] == "plataforma" and len(enviadas()) == 1 and google_no_ar.enviadas == {}


def test_cada_pessoa_tem_a_propria_preferencia(engine, ana, google_no_ar):
    conectar("gmail", ANA, google_no_ar)
    escolher("gmail")
    supervisor = usuario_do_diretorio(engine, FUNCIONARIO_DO_CARGO["supervisor_atendimento"])
    assert envio_de_email.rota_da_pessoa(SUPERVISOR) == "plataforma"
    confirmacoes.confirmar(preparar(supervisor, id_funcionario="F0001")["dados"]["confirmacao_id"], supervisor)
    assert len(enviadas()) == 1 and google_no_ar.enviadas == {}


def test_queda_do_gmail_no_envio_diz_que_pode_ter_saido(ana, google_no_ar):
    conectar("gmail", ANA, google_no_ar)
    escolher("gmail")
    confirmacao_id = preparar(ana, id_funcionario="F0006")["dados"]["confirmacao_id"]
    google_no_ar.proximas.append((None, {}, b""))  # o Google recebe o pedido e derruba a conexão
    resultado = confirmacoes.confirmar(confirmacao_id, ana)
    assert resultado["tipo_erro"] == "integracao_indisponivel" and "pode" in resultado["mensagem"]
    assert confirmacoes.pendentes(ana) == []  # não volta para a fila: reenviar poderia duplicar


def test_token_do_gmail_recusado_manda_reconectar_sem_vazar_o_token(ana, google_no_ar):
    conectar("gmail", ANA, google_no_ar)
    escolher("gmail")
    confirmacao_id = preparar(ana, id_funcionario="F0006")["dados"]["confirmacao_id"]
    token = credenciais.provedor().ler(ANA, "google_workspace").access_token
    google_no_ar.tokens.clear()
    google_no_ar.renovacoes.clear()  # o Google revogou a conta
    resultado = confirmacoes.confirmar(confirmacao_id, ana)
    assert resultado["status"] == "erro" and "Conectores" in resultado["mensagem"]
    assert token not in json.dumps(resultado) and credenciais.provedor().ler(ANA, "google_workspace") is None


# --- SMTP próprio: cadastro pela API ----------------------------------------------------------------------------


def cadastrar(api, servidor, pessoa=ANA, **mudancas):
    return api.post("/conectores/smtp", json=dados_do_smtp(servidor, **mudancas), headers=cabecalho_de(api, pessoa))


def test_smtp_proprio_testa_o_login_guarda_cifrado_e_nunca_devolve_a_senha(api, smtp_da_pessoa):
    resposta = cadastrar(api, smtp_da_pessoa)
    assert resposta.status_code == 200
    assert resposta.json() == {"nome": "smtp_proprio", "estado": "conectado", "conta": "ana@minha-empresa.example"}
    assert "AUTH" in smtp_da_pessoa.comandos and "DATA" not in smtp_da_pessoa.comandos  # testou o login, não enviou nada
    cartao = cartoes(api, ANA)["smtp_proprio"]
    assert cartao["estado"] == "conectado" and cartao["conta"] == "ana@minha-empresa.example"
    assert cartao["acoes"] == ["configurar", "desconectar"]
    assert apoio_smtp.SENHA not in json.dumps(cartoes(api, ANA))
    with SessaoLocal() as sessao:
        guardado = [linha.segredos for linha in sessao.query(models.CredencialExterna).all()]
    assert guardado and all(apoio_smtp.SENHA not in bloco and "127.0.0.1" not in bloco for bloco in guardado)


def test_senha_errada_nao_salva_nada_e_a_resposta_nao_repete_o_que_foi_digitado(api, smtp_da_pessoa):
    resposta = cadastrar(api, smtp_da_pessoa, senha="senha-errada-do-smtp")
    assert resposta.status_code == 422 and resposta.json()["detail"] == email_smtp.MENSAGEM_LOGIN_RECUSADO
    assert "senha-errada-do-smtp" not in resposta.text and credenciais.provedor().ler(ANA, "smtp_proprio") is None
    assert cartoes(api, ANA)["smtp_proprio"]["estado"] == "disponivel"


def test_servidor_que_nao_responde_e_502(api, smtp_da_pessoa, monkeypatch):
    monkeypatch.setattr(smtp_proprio, "PORTAS_LOCAIS", (apoio_smtp.porta_fechada(),))
    resposta = api.post(
        "/conectores/smtp", json=dados_do_smtp(smtp_da_pessoa, porta=smtp_proprio.PORTAS_LOCAIS[0]), headers=cabecalho_de(api, ANA)
    )
    assert resposta.status_code == 502 and "127.0.0.1" not in resposta.text


@pytest.mark.parametrize(
    ("mudancas", "trecho"),
    [({"porta": 25}, "Porta"), ({"porta": 8080}, "Porta"), ({"seguranca": "tls13"}, "Segurança"), ({"host": "a b"}, "Endereço"),
     ({"usuario": ""}, "usuário"), ({"remetente": "sem-arroba"}, "remetente")],
)
def test_dados_que_nao_servem_voltam_422_sem_tentar_conectar(api, smtp_da_pessoa, mudancas, trecho):
    resposta = cadastrar(api, smtp_da_pessoa, **mudancas)
    assert resposta.status_code == 422 and trecho in resposta.json()["detail"]
    assert "AUTH" not in smtp_da_pessoa.comandos


@pytest.mark.parametrize("corpo", [{}, {"host": "smtp.exemplo.example"}, {"porta": True}, {"outro": 1}])
def test_corpo_fora_do_formato_e_422_e_nao_ecoa_a_senha(api, corpo):
    resposta = api.post("/conectores/smtp", json={**corpo, "senha": "senha-que-nao-pode-voltar"}, headers=cabecalho_de(api, ANA))
    assert resposta.status_code == 422 and "senha-que-nao-pode-voltar" not in resposta.text


# --- SMTP próprio: o domínio do e-mail escolhe o servidor -------------------------------------------------------


@pytest.mark.parametrize(
    ("dominio", "servidor"),
    [
        ("gmail.com", ("smtp.gmail.com", 587, "starttls")),
        ("GoogleMail.com", ("smtp.gmail.com", 587, "starttls")),
        ("yahoo.com.br", ("smtp.mail.yahoo.com", 465, "ssl")),
        ("icloud.com", ("smtp.mail.me.com", 587, "starttls")),
    ],
)
def test_sem_servidor_informado_o_dominio_do_email_escolhe_servidor_porta_e_seguranca(dominio, servidor):
    email = f"ana@{dominio}"
    dados = smtp_proprio.dados_do_formulario(email, "senha-de-app")
    assert (dados.host, dados.porta, dados.seguranca) == servidor
    assert smtp_proprio.configuracao_dos_dados(dados, conferir_rede=False).remetente == email  # passa na validação


def test_servidor_informado_vale_mais_que_o_dominio():
    dados = smtp_proprio.dados_do_formulario(ANA_GMAIL, "s", host="smtp.minha-empresa.example", porta=2525, seguranca="ssl")
    assert (dados.host, dados.porta, dados.seguranca) == ("smtp.minha-empresa.example", 2525, "ssl")


def test_dominio_fora_da_tabela_pede_a_configuracao_avancada():
    with pytest.raises(smtp_proprio.RecusaDoSmtp) as recusa:
        smtp_proprio.dados_do_formulario("ana@minha-empresa.example", "senha-que-nao-pode-voltar")
    assert recusa.value.status == 422 and "configuração avançada" in recusa.value.mensagem
    assert "senha-que-nao-pode-voltar" not in recusa.value.mensagem


@pytest.mark.parametrize("dominio", ["outlook.com", "hotmail.com", "live.com", "hotmail.com.br"])
def test_outlook_e_hotmail_nao_aceitam_senha_no_smtp_e_a_resposta_manda_para_o_conector(dominio):
    with pytest.raises(smtp_proprio.RecusaDoSmtp) as recusa:
        smtp_proprio.dados_do_formulario(f"ana@{dominio}", "s")
    assert recusa.value.status == 422 and recusa.value.mensagem == smtp_proprio.MENSAGEM_SO_OAUTH


def test_senha_do_gmail_colada_em_blocos_perde_os_espacos_e_a_de_outro_servidor_fica_como_veio():
    assert smtp_proprio.dados_do_formulario(ANA_GMAIL, "abcd efgh ijkl mnop").senha == "abcdefghijklmnop"
    assert smtp_proprio.dados_do_formulario(ANA_GMAIL, " abcd\tefgh ijkl mnop ").senha == "abcdefghijklmnop"
    assert smtp_proprio.dados_do_formulario(ANA_ICLOUD, "abcd-efgh-ijkl-mnop").senha == "abcd-efgh-ijkl-mnop"
    assert smtp_proprio.dados_do_formulario("ana@x.example", "a b", host="smtp.x.example", porta=587, seguranca="starttls").senha == "a b"


def test_cadastro_pela_api_so_com_email_e_senha_chega_ao_servidor_do_dominio(api, smtp_da_pessoa, monkeypatch):
    provedor = smtp_proprio.ProvedorSmtp("teste", "Teste", ("minha-empresa.example",), "127.0.0.1", smtp_da_pessoa.porta, "nenhuma")
    monkeypatch.setattr(smtp_proprio, "PROVEDORES", (provedor,))
    sem_dominio = {"usuario": apoio_smtp.USUARIO, "senha": apoio_smtp.SENHA}
    resposta = api.post("/conectores/smtp", json=sem_dominio, headers=cabecalho_de(api, ANA))
    assert resposta.status_code == 422 and "configuração avançada" in resposta.json()["detail"]
    assert smtp_da_pessoa.comandos == []  # sem domínio conhecido, nem tentou conectar
    com_dominio = {"usuario": "ana@minha-empresa.example", "senha": apoio_smtp.SENHA}
    resposta = api.post("/conectores/smtp", json=com_dominio, headers=cabecalho_de(api, ANA))
    # o servidor de teste só aceita o login "plataforma": a recusa prova que a conexão foi ao servidor do provedor
    assert resposta.status_code == 422 and resposta.json()["detail"] == email_smtp.MENSAGEM_LOGIN_RECUSADO
    assert "AUTH" in smtp_da_pessoa.comandos


def test_a_lista_de_conectores_traz_os_provedores_sem_servidor_nem_porta(api):
    corpo = api.get("/conectores", headers=cabecalho_de(api, ANA)).json()
    provedores = {p["id"]: p for p in corpo["provedores_smtp"]}
    assert {"gmail", "yahoo", "icloud", "outlook"} <= set(provedores)
    assert "gmail.com" in provedores["gmail"]["dominios"] and provedores["gmail"]["aviso"] is None
    assert provedores["outlook"]["aviso"] == smtp_proprio.MENSAGEM_SO_OAUTH
    assert all(set(p) == {"id", "nome", "dominios", "aviso"} for p in provedores.values())
    assert "smtp.gmail.com" not in json.dumps(corpo)


@pytest.mark.parametrize("corpo", [{"usuario": ANA_GMAIL, "senha": "s", "porta": 587}, {"usuario": ANA_GMAIL, "senha": "s", "host": "smtp.gmail.com"}])
def test_servidor_pela_metade_e_422(api, corpo):
    resposta = api.post("/conectores/smtp", json=corpo, headers=cabecalho_de(api, ANA))
    assert resposta.status_code == 422 and resposta.json()["detail"] == "Dados do SMTP inválidos. Informe usuario e senha (e host, porta e seguranca, se o servidor não for reconhecido)."


def test_porta_1025_e_servidor_local_so_com_a_permissao_de_desenvolvimento(api, smtp_da_pessoa, monkeypatch):
    monkeypatch.delenv("EMAIL_SMTP_PERMITIR_LOCAL")
    for dados in (dados_do_smtp(smtp_da_pessoa), dados_do_smtp(smtp_da_pessoa, porta=1025), dados_do_smtp(smtp_da_pessoa, host="localhost")):
        resposta = api.post("/conectores/smtp", json=dados, headers=cabecalho_de(api, ANA))
        assert resposta.status_code == 422, dados
    assert smtp_da_pessoa.comandos == []  # nem chegou a conectar


@pytest.mark.parametrize("endereco", ["10.0.0.5", "127.0.0.1", "169.254.169.254", "192.168.1.10", "100.64.0.1", "::1"])
def test_nome_que_resolve_para_rede_privada_e_bloqueado(api, monkeypatch, endereco):
    monkeypatch.setattr(email_smtp, "_resolver", lambda *a, **k: [(2, 1, 6, "", (endereco, 587))])
    resposta = api.post(
        "/conectores/smtp",
        json={"host": "smtp.interno.example", "porta": 587, "seguranca": "starttls", "usuario": "ana@minha-empresa.example", "senha": "s"},
        headers=cabecalho_de(api, ANA),
    )
    assert resposta.status_code == 422 and "públicos" in resposta.json()["detail"]
    assert endereco not in resposta.text and "smtp.interno.example" not in resposta.text


def test_nome_que_tem_um_endereco_privado_entre_os_publicos_tambem_e_bloqueado(api, monkeypatch):
    monkeypatch.setattr(
        email_smtp, "_resolver", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 587)), (2, 1, 6, "", ("10.0.0.5", 587))]
    )
    resposta = api.post(
        "/conectores/smtp",
        json={"host": "smtp.misto.example", "porta": 587, "seguranca": "starttls", "usuario": "ana@minha-empresa.example", "senha": "s"},
        headers=cabecalho_de(api, ANA),
    )
    assert resposta.status_code == 422


def test_no_maximo_cinco_tentativas_a_cada_dez_minutos_por_pessoa(api, smtp_da_pessoa, monkeypatch):
    for _ in range(smtp_proprio.TENTATIVAS_NA_JANELA):
        assert cadastrar(api, smtp_da_pessoa, senha="errada").status_code == 422
    assert cadastrar(api, smtp_da_pessoa, senha="errada").status_code == 429
    assert cadastrar(api, smtp_da_pessoa).status_code == 429  # nem a senha certa passa enquanto o teto vale
    assert cadastrar(api, smtp_da_pessoa, pessoa=SUPERVISOR).status_code == 200  # o teto é de cada pessoa
    agora = credenciais.agora()
    monkeypatch.setattr(credenciais, "agora", lambda: agora + timedelta(minutes=11))
    assert cadastrar(api, smtp_da_pessoa).status_code == 200


def test_enviar_email_pelo_smtp_proprio_sai_pelo_servidor_da_pessoa_com_o_remetente_dela(api, smtp_da_pessoa, ana):
    assert cadastrar(api, smtp_da_pessoa).status_code == 200
    escolher("smtp_proprio")
    previa = preparar(ana, endereco=EXTERNO)
    cartao = confirmacoes.confirmacao_para_interface(previa["dados"]["confirmacao_id"], ana)
    assert {"rotulo": "Enviado por", "valor": "Seu SMTP: ana@minha-empresa.example"} in cartao["campos"]
    resultado = confirmacoes.confirmar(previa["dados"]["confirmacao_id"], ana, destinatario_conferido=True)
    assert resultado["status"] == "ok" and resultado["dados"]["rota"] == "smtp_proprio"
    assert enviadas() == []  # a plataforma não enviou nada
    [mensagem] = smtp_da_pessoa.mensagens
    assert mensagem["To"] == EXTERNO and "ana@minha-empresa.example" in mensagem["From"] and mensagem["Reply-To"] is None


def test_smtp_proprio_desconectado_recusa_o_envio_e_nao_cai_para_a_plataforma(api, smtp_da_pessoa, ana):
    cadastrar(api, smtp_da_pessoa)
    escolher("smtp_proprio")
    assert api.delete("/conectores/smtp_proprio", headers=cabecalho_de(api, ANA)).status_code == 200
    resposta = preparar(ana, id_funcionario="F0006")
    assert resposta["tipo_erro"] == "integracao_indisponivel" and "Conectores" in resposta["mensagem"]
    assert enviadas() == [] and smtp_da_pessoa.mensagens == []


def test_smtp_proprio_exige_login_perfil_e_chave(api):
    corpo = {"host": "smtp.exemplo.example", "porta": 587, "seguranca": "starttls", "usuario": "ana@minha-empresa.example", "senha": "s"}
    assert api.post("/conectores/smtp", json=corpo).status_code == 401
    for pessoa in ("F0012", "F0013", "G0001"):
        assert api.post("/conectores/smtp", json=corpo, headers=cabecalho_de(api, pessoa)).status_code == 403


def test_smtp_proprio_sem_chave_e_503(api_sem_chave):
    corpo = {"host": "smtp.exemplo.example", "porta": 587, "seguranca": "starttls", "usuario": "ana@minha-empresa.example", "senha": "s"}
    assert api_sem_chave.post("/conectores/smtp", json=corpo, headers=cabecalho_de(api_sem_chave, ANA)).status_code == 503


# --- a rota de confirmação da conversa -------------------------------------------------------------------------


@pytest.fixture
def modelo():
    modelo = ModeloRoteirizado()
    app.dependency_overrides[obter_llm] = lambda: modelo
    yield modelo
    app.dependency_overrides.pop(obter_llm, None)


def roteiro_de_email(endereco, corpo="Texto do e-mail."):
    argumentos = json.dumps({"endereco": endereco, "assunto": "Assunto", "corpo": corpo})
    return (
        "PENSAMENTO: ver áreas.\nLER: ",
        "PENSAMENTO: comunicação.\nLER: comunicacao",
        "PENSAMENTO: ler a ficha.\nLER: comunicacao/enviar_email",
        f"PENSAMENTO: preparar.\nUSAR: enviar_email | {argumentos}",
        "PENSAMENTO: avisar.\nFINAL: A prévia do e-mail está esperando a sua confirmação.",
    )


def preparar_pela_conversa(api, modelo, corpo="Texto do e-mail."):
    with SessaoLocal() as sessao:
        semear_agentes(sessao)
    cabecalho = cabecalho_de(api, ANA)
    conversa_id = api.post("/conversas", json={"agente_id": "ag-geral"}, headers=cabecalho).json()["id"]
    modelo.roteiro(*roteiro_de_email(EXTERNO, corpo))
    corpo = api.post(f"/conversas/{conversa_id}/mensagens", json={"texto": "Escreva para o parceiro"}, headers=cabecalho).json()
    assert corpo["tipo"] == "confirmacao", corpo
    return cabecalho, f"/conversas/{conversa_id}/confirmacoes/{corpo['confirmacao']['id']}", corpo["confirmacao"]


def test_cartao_da_conversa_leva_o_aviso_e_a_marca_de_destinatario_externo(api, modelo):
    _, _, cartao = preparar_pela_conversa(api, modelo)
    assert cartao["destinatario_externo"] is True and cartao["aviso"]
    assert {"rotulo": "Para (endereço digitado)", "valor": EXTERNO} in cartao["campos"]


def test_confirmar_endereco_digitado_sem_conferir_e_422_e_a_previa_continua(api, modelo):
    cabecalho, caminho, _ = preparar_pela_conversa(api, modelo)
    for corpo in ({"aprovar": True}, {"aprovar": True, "destinatario_conferido": False}):
        resposta = api.post(caminho, json=corpo, headers=cabecalho)
        assert resposta.status_code == 422 and resposta.json()["detail"] == MENSAGEM_CONFERIR_DESTINATARIO
    assert enviadas() == []
    feito = api.post(caminho, json={"aprovar": True, "destinatario_conferido": True}, headers=cabecalho)
    assert feito.status_code == 200, feito.text
    assert [e["para"] for e in enviadas()] == [EXTERNO]


def test_cancelar_nao_pede_conferencia(api, modelo):
    cabecalho, caminho, _ = preparar_pela_conversa(api, modelo)
    assert api.post(caminho, json={"aprovar": False}, headers=cabecalho).status_code == 200
    assert enviadas() == []


# --- aviso do que sai e endereço a digitar (K29) -------------------------------------------------------------------

TEXTO_COM_CPF = f"Segue o CPF do titular: {CPF_DO_TITULAR}."
ENDERECO_REAL = "parceiro@" + "empresa.com.br"


def cartao_de(usuario, previa):
    return confirmacoes.confirmacao_para_interface(previa["dados"]["confirmacao_id"], usuario)


def test_texto_sem_dado_sensivel_continua_com_a_caixa_de_conferir(ana):
    previa = preparar(ana, endereco=ENDERECO_REAL)
    assert previa["status"] == "ok" and cartao_de(ana, previa)["exige_endereco_digitado"] is False
    assert "O que sai no texto" not in previa["dados"]["aviso"]
    recusa = confirmacoes.confirmar(previa["dados"]["confirmacao_id"], ana, endereco_digitado=ENDERECO_REAL)
    assert recusa["tipo_erro"] == "parametro_invalido" and recusa["mensagem"] == MENSAGEM_CONFERIR_DESTINATARIO
    feito = confirmacoes.confirmar(previa["dados"]["confirmacao_id"], ana, destinatario_conferido=True)
    assert feito["status"] == "ok" and [e["para"] for e in enviadas()] == [ENDERECO_REAL]


def test_dado_pessoal_no_texto_pede_o_endereco_digitado_no_lugar_da_caixa(ana):
    previa = preparar(ana, endereco=ENDERECO_REAL, corpo=TEXTO_COM_CPF)
    dados = previa["dados"]
    assert "dado pessoal que foi mascarado: CPF (1)" in dados["aviso"] and "digite o endereço" in dados["aviso"]
    assert cartao_de(ana, previa)["exige_endereco_digitado"] is True and CPF_DO_TITULAR not in json.dumps(previa)
    confirmacao_id = dados["confirmacao_id"]

    # a caixa sozinha não basta, e o endereço errado ou vazio também não: a prévia continua valendo
    for tentativa in (
        {"destinatario_conferido": True},
        {"destinatario_conferido": True, "endereco_digitado": "outro@" + "empresa.com.br"},
        {"endereco_digitado": ""},
        {"endereco_digitado": 123},
    ):
        recusa = confirmacoes.confirmar(confirmacao_id, ana, **tentativa)
        assert recusa["tipo_erro"] == "parametro_invalido" and recusa["mensagem"] == MENSAGEM_DIGITAR_ENDERECO
    assert enviadas() == [] and confirmacoes.pendentes(ana)

    feito = confirmacoes.confirmar(confirmacao_id, ana, endereco_digitado=f"  {ENDERECO_REAL.upper()} ")
    assert feito["status"] == "ok"
    assert [e["para"] for e in enviadas()] == [ENDERECO_REAL]
    assert CPF_DO_TITULAR not in enviadas()[0]["corpo"] and "***.982.247-**" in enviadas()[0]["corpo"]


def test_lojista_citado_no_texto_pede_o_endereco_digitado_e_o_aviso_diz_qual(ana):
    previa = preparar(ana, endereco=ENDERECO_REAL, corpo=f"A liquidação do {CARTEIRA_DA_ANA} falhou.")
    assert f"cita o lojista {CARTEIRA_DA_ANA}" in previa["dados"]["aviso"]
    assert cartao_de(ana, previa)["exige_endereco_digitado"] is True


def test_texto_de_terceiros_lido_ha_pouco_pede_o_endereco_digitado(ana):
    leitura_de_terceiros.registrar_leitura(ana.id_usuario)
    previa = preparar(ana, endereco=ENDERECO_REAL)
    assert cartao_de(ana, previa)["exige_endereco_digitado"] is True
    assert leitura_de_terceiros.AVISO_DE_LEITURA_DE_TERCEIROS in previa["dados"]["aviso"]
    assert confirmacoes.confirmar(previa["dados"]["confirmacao_id"], ana, destinatario_conferido=True)["status"] == "erro"


def test_colega_e_lojista_nao_pedem_o_endereco_digitado(ana):
    colega = preparar(ana, id_funcionario="F0006", corpo=TEXTO_COM_CPF)
    assert "dado pessoal que foi mascarado: CPF (1)" in colega["dados"]["aviso"]
    assert cartao_de(ana, colega)["exige_endereco_digitado"] is False
    assert confirmacoes.confirmar(colega["dados"]["confirmacao_id"], ana)["status"] == "ok"

    do_lojista = preparar(ana, id_cliente=CARTEIRA_DA_ANA, corpo=TEXTO_COM_CPF)
    assert "O que sai no texto" not in (do_lojista["dados"].get("aviso") or "")  # o lojista recebe o que é dele
    assert cartao_de(ana, do_lojista)["exige_endereco_digitado"] is False


def test_aviso_conta_cada_tipo_de_dado_mascarado_e_diz_se_ha_valor_em_reais(ana):
    corpo = f"CPF {CPF_DO_TITULAR}, cartão 4111 1111 1111 1111, telefone (21) 99999-8888 e a liquidação de R$ 1.200,00."
    aviso = preparar(ana, id_funcionario="F0006", corpo=corpo)["dados"]["aviso"]
    assert "CPF (1)" in aviso and "cartão (1)" in aviso and "telefone (1)" in aviso
    assert "cita valores em reais" in aviso


def test_endereco_de_exemplo_avisa_mas_deixa_enviar(ana):
    previa = preparar(ana, endereco=EXTERNO)
    assert AVISO_ENDERECO_DE_EXEMPLO in previa["dados"]["aviso"]
    assert confirmacoes.confirmar(previa["dados"]["confirmacao_id"], ana, destinatario_conferido=True)["status"] == "ok"
    assert AVISO_ENDERECO_DE_EXEMPLO not in preparar(ana, endereco=ENDERECO_REAL)["dados"]["aviso"]


def test_contato_de_exemplo_do_lojista_tambem_avisa(ana):
    previa = preparar(ana, id_cliente=CARTEIRA_DA_ANA, papel_contato="financeiro")
    assert email_smtp.endereco_de_exemplo(dados_sinteticos.contato_para_email(CARTEIRA_DA_ANA, ("financeiro",))["email"])
    assert AVISO_ENDERECO_DE_EXEMPLO in previa["dados"]["aviso"]
    assert confirmacoes.confirmar(previa["dados"]["confirmacao_id"], ana)["status"] == "ok"


def test_rota_pede_o_endereco_digitado_quando_ha_dado_sensivel(api, modelo):
    cabecalho, caminho, cartao = preparar_pela_conversa(api, modelo, corpo=TEXTO_COM_CPF)
    assert cartao["exige_endereco_digitado"] is True
    for corpo in (
        {"aprovar": True},
        {"aprovar": True, "destinatario_conferido": True},
        {"aprovar": True, "endereco_digitado": "outro@empresa.example"},
    ):
        resposta = api.post(caminho, json=corpo, headers=cabecalho)
        assert resposta.status_code == 422 and resposta.json()["detail"] == MENSAGEM_DIGITAR_ENDERECO
    assert enviadas() == []
    assert api.post(caminho, json={"aprovar": True, "endereco_digitado": "x" * 300}, headers=cabecalho).status_code == 422
    feito = api.post(caminho, json={"aprovar": True, "endereco_digitado": EXTERNO}, headers=cabecalho)
    assert feito.status_code == 200, feito.text
    assert [e["para"] for e in enviadas()] == [EXTERNO]


def test_rota_sem_dado_sensivel_mantem_a_caixa(api, modelo):
    _, _, cartao = preparar_pela_conversa(api, modelo)
    assert cartao["exige_endereco_digitado"] is False
