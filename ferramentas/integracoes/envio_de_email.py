"""Por onde o `enviar_email` envia: a forma de envio escolhida por cada pessoa e a entrega por cada uma.

Formas de envio (D6): `plataforma` (o SMTP do .env, o padrão), `smtp_proprio` (o servidor que a pessoa cadastrou),
`gmail` (Gmail API, com a conta Google dela) e `outlook` (Microsoft Graph, com a conta Microsoft dela). A escolha fica
salva por pessoa num `ProvedorDePreferencia`: em memória aqui (testes e demonstração) ou no banco, trocado por
`usar(...)` no `lifespan` do back-end, o mesmo desenho de `credenciais.usar`.

A forma escolhida que não está pronta (conta não conectada, integração desligada) recusa o envio com a orientação para
a pessoa, e NUNCA troca de forma em silêncio: mandar um e-mail por onde ninguém escolheu é pior que não mandar.

A mensagem é a mesma nas quatro (`email_smtp.montar`): só a entrega muda. O SMTP próprio e o Gmail/Outlook usam o
remetente da conta da pessoa; a plataforma usa o `EMAIL_REMETENTE`.
"""

import os
import threading
from abc import ABC, abstractmethod

from ferramentas import email_smtp
from ferramentas.base import ErroFerramenta
from ferramentas.integracoes import credenciais
from ferramentas.integracoes.email import smtp_proprio
from ferramentas.integracoes.email.conector import CONECTOR as EMAIL
from ferramentas.integracoes.google_workspace.conector import CONECTOR as GOOGLE
from ferramentas.integracoes.google_workspace.conector import GMAIL_ENVIO
from ferramentas.integracoes.microsoft_365.conector import CONECTOR as MICROSOFT
from ferramentas.integracoes.microsoft_365.conector import EMAIL_ENVIO as OUTLOOK_ENVIO

PLATAFORMA = "plataforma"
SMTP_PROPRIO = "smtp_proprio"
GMAIL = "gmail"
OUTLOOK = "outlook"
ROTAS = (PLATAFORMA, SMTP_PROPRIO, GMAIL, OUTLOOK)
ROTA_PADRAO = PLATAFORMA
ROTULOS = {
    PLATAFORMA: "Conta da plataforma",
    SMTP_PROPRIO: "Seu SMTP",
    GMAIL: "Gmail",
    OUTLOOK: "Outlook",
}
# O que fazer quando a forma escolhida não está pronta (vai ao agente, que repassa à pessoa).
ORIENTACOES = {
    SMTP_PROPRIO: "O SMTP próprio desta pessoa não está configurado. Avise o usuário para configurá-lo em Conectores.",
    GMAIL: "O Gmail desta pessoa não está conectado. Avise o usuário para conectá-lo em Conectores.",
    OUTLOOK: "O Outlook desta pessoa não está conectado. Avise o usuário para conectá-lo em Conectores.",
}
MENSAGEM_ESCOLHA = (
    "Esta pessoa escolheu enviar e-mails por {rota}. {orientacao} Ou peça para ela escolher outra forma de envio em"
    " Conectores. Nada foi enviado."
)


class ProvedorDePreferencia(ABC):
    """Onde fica a forma de envio de cada pessoa. A subclasse escreve `ler` e `guardar`."""

    @abstractmethod
    def ler(self, id_usuario):
        """A forma de envio que a pessoa escolheu (uma de `ROTAS`), ou None se nunca escolheu."""

    @abstractmethod
    def guardar(self, id_usuario, rota):
        """Grava (ou troca) a forma de envio da pessoa."""

    @abstractmethod
    def apagar(self, id_usuario):
        """Volta ao padrão (`ROTA_PADRAO`)."""


class PreferenciaEmMemoria(ProvedorDePreferencia):
    """Testes e demonstração: um dicionário no processo."""

    def __init__(self):
        self._trava = threading.Lock()
        self._rotas = {}

    def ler(self, id_usuario):
        with self._trava:
            return self._rotas.get(id_usuario)

    def guardar(self, id_usuario, rota):
        with self._trava:
            self._rotas[id_usuario] = rota

    def apagar(self, id_usuario):
        with self._trava:
            self._rotas.pop(id_usuario, None)


_ATIVO = {"provedor": PreferenciaEmMemoria()}


def usar(provedor):
    """Define onde ficam as preferências do processo (o back-end troca o de memória pelo do banco ao subir)."""
    if not isinstance(provedor, ProvedorDePreferencia):
        raise TypeError("provedor de preferência inválido")
    _ATIVO["provedor"] = provedor


def provedor():
    return _ATIVO["provedor"]


def rota_da_pessoa(id_usuario):
    """A forma de envio de `id_usuario`: a que escolheu, ou `ROTA_PADRAO` (também se o valor guardado não existe mais)."""
    escolhida = provedor().ler(id_usuario)
    return escolhida if escolhida in ROTAS else ROTA_PADRAO


def _tem_escopo(conector, id_usuario, escopo):
    credencial = credenciais.provedor().ler(id_usuario, conector.nome)
    return credencial is not None and credencial.cobre({escopo}, conector.mais_amplos)


def pronta(rota, id_usuario, ambiente=os.environ):
    """True se a forma de envio `rota` funciona agora para a pessoa (sem fazer chamada nenhuma)."""
    if rota == PLATAFORMA:
        try:
            return email_smtp.configuracao(ambiente) is not None
        except email_smtp.ConfiguracaoInvalida:
            return False
    if rota == SMTP_PROPRIO:
        return smtp_proprio.configuracao_da_pessoa(id_usuario, ambiente) is not None
    conector, escopo = (GOOGLE, GMAIL_ENVIO) if rota == GMAIL else (MICROSOFT, OUTLOOK_ENVIO)
    return conector.modo(ambiente) == "real" and conector.configurado(ambiente) and _tem_escopo(conector, id_usuario, escopo)


def exigir_pronta(rota, id_usuario, ambiente=os.environ):
    """Recusa com a orientação se `rota` não está pronta. Nunca escolhe outra.

    A conta da plataforma recusa com a mensagem do próprio SMTP (desligado) ou `ConfiguracaoInvalida` (variável errada)."""
    if rota == PLATAFORMA:
        email_smtp.exigir_configuracao(ambiente)
    elif not pronta(rota, id_usuario, ambiente):
        raise ErroFerramenta(
            "integracao_indisponivel", MENSAGEM_ESCOLHA.format(rota=ROTULOS[rota], orientacao=ORIENTACOES[rota])
        )


def conta_exibivel(rota, id_usuario):
    """A conta de onde o e-mail sai, para a prévia: o texto que a pessoa reconhece ("Gmail: ana@exemplo.example")."""
    if rota == PLATAFORMA:
        return ROTULOS[rota]
    nome_da_conta = {SMTP_PROPRIO: smtp_proprio.NOME, GMAIL: GOOGLE.nome, OUTLOOK: MICROSOFT.nome}[rota]
    credencial = credenciais.provedor().ler(id_usuario, nome_da_conta)
    return f"{ROTULOS[rota]}: {credencial.conta}" if credencial and credencial.conta else ROTULOS[rota]


def enviar(rota, id_usuario, para, assunto, corpo, funcionario, ambiente=os.environ):
    """Envia o e-mail por `rota` e devolve o id da mensagem. Levanta `ErroFerramenta` (nada saiu), `ConnectionError`
    (nada saiu) ou `EfeitoIncerto` (pode ter saído)."""
    exigir_pronta(rota, id_usuario, ambiente)
    if rota == PLATAFORMA:
        config = email_smtp.exigir_configuracao(ambiente)  # confere de novo: o .env pode ter mudado desde a prévia
        return EMAIL.chamar("enviar", lambda: email_smtp.enviar(para, assunto, corpo, config, funcionario))
    sem_reply_to = {"nome": (funcionario or {}).get("nome")}  # o e-mail sai da caixa da pessoa: o Reply-To é ela mesma
    if rota == SMTP_PROPRIO:  # fora do disjuntor da plataforma: o servidor de uma pessoa não pausa o das outras
        config = smtp_proprio.configuracao_da_pessoa(id_usuario, ambiente)
        return email_smtp.enviar(para, assunto, corpo, config, sem_reply_to)
    conector = GOOGLE if rota == GMAIL else MICROSOFT
    credencial = credenciais.provedor().ler(id_usuario, conector.nome)
    config = email_smtp.configuracao_de_conta(_remetente_da_conta(credencial))
    mensagem, id_mensagem = email_smtp.montar(para, assunto, corpo, config, sem_reply_to)
    conector.enviar_email(id_usuario, mensagem.as_bytes(), ambiente)
    return id_mensagem


def _remetente_da_conta(credencial):
    conta = credencial.conta if credencial else None
    if not email_smtp.endereco_valido(conta):
        raise ErroFerramenta(
            "integracao_indisponivel",
            "Não sei qual é o endereço desta conta de e-mail. Avise o usuário para reconectá-la em Conectores.",
        )
    return conta
