"""SMTP próprio: a pessoa informa o servidor de e-mail dela, e o `enviar_email` pode sair por ele.

A conta fica como credencial sem token (`credenciais.Credencial.sem_token`), com os dados do servidor e a senha cifrados
pelo provedor de credenciais do back-end. É só envio: não há IMAP, e nenhuma ferramenta lê a caixa da pessoa.

Antes de salvar, o login é testado sem mandar nada (`email_smtp.verificar_conexao`). Proteções:
- servidor de rede privada, localhost ou link-local é recusado (o back-end não pode ser usado para sondar a rede de
  dentro), conferindo os endereços que o nome resolve, e de novo a cada conexão (`somente_rede_publica`). Só com
  `EMAIL_SMTP_PERMITIR_LOCAL=1` (desenvolvimento) esses servidores valem;
- portas 465, 587 e 2525; a 1025 (Mailpit) só com `EMAIL_SMTP_PERMITIR_LOCAL=1`;
- conexão sempre cifrada (`starttls` ou `ssl`); `nenhuma` só com `EMAIL_SMTP_PERMITIR_LOCAL=1`, e a conferência de
  `email_smtp.configuracao` (só em localhost) continua valendo para o SMTP da plataforma;
- no máximo 5 tentativas de conexão a cada 10 minutos por pessoa (a senha de outra conta não se testa por força bruta).
Mensagens e logs nunca levam host, usuário, senha nem endereço.

A pessoa só informa o e-mail e a senha de app: o servidor, a porta e a segurança vêm do domínio do e-mail
(`PROVEDORES`). Domínio fora da tabela: ela informa os três (a "configuração avançada" da tela).
"""

import os
import re
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import timedelta

from ferramentas import email_smtp
from ferramentas.integracoes import credenciais

NOME = "smtp_proprio"
PORTAS = (465, 587, 2525)
PORTAS_LOCAIS = (1025,)  # Mailpit e afins: só com EMAIL_SMTP_PERMITIR_LOCAL=1
SEGURANCAS = ("starttls", "ssl")
TENTATIVAS_NA_JANELA = 5
JANELA_DE_TENTATIVAS = timedelta(minutes=10)
TAMANHO_DO_USUARIO = 254
TAMANHO_DA_SENHA = 200
SERVIDORES_COM_SENHA_EM_BLOCOS = ("smtp.gmail.com",)  # o Google mostra a senha de app em blocos separados por espaço
MENSAGEM_SERVIDOR_DESCONHECIDO = (
    "Não conheço o servidor deste e-mail. Abra a configuração avançada e informe o servidor, a porta e a segurança."
)
MENSAGEM_SO_OAUTH = (
    "Contas Outlook e Hotmail não aceitam mais senha de app para enviar e-mail. "
    "Use o conector Outlook, na lista de Conectores."
)
PADRAO_HOST = re.compile(r"[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?){1,8}")


@dataclass(frozen=True)
class ProvedorSmtp:
    """Um provedor de e-mail conhecido. Sem `host`, ele não aceita senha no SMTP e `aviso` diz o que a pessoa faz."""

    id: str
    nome: str
    dominios: tuple
    host: str = ""
    porta: int = 0
    seguranca: str = ""
    aviso: str = ""


PROVEDORES = (
    ProvedorSmtp("gmail", "Gmail", ("gmail.com", "googlemail.com"), "smtp.gmail.com", 587, "starttls"),
    ProvedorSmtp(
        "yahoo", "Yahoo", ("yahoo.com", "yahoo.com.br", "ymail.com"), "smtp.mail.yahoo.com", 465, "ssl"
    ),
    ProvedorSmtp("icloud", "iCloud", ("icloud.com", "me.com", "mac.com"), "smtp.mail.me.com", 587, "starttls"),
    # A Microsoft desligou a senha (a de app também) no SMTP das contas pessoais em 16/09/2024: só OAuth.
    ProvedorSmtp(
        "outlook", "Outlook e Hotmail",
        ("outlook.com", "outlook.com.br", "hotmail.com", "hotmail.com.br", "live.com", "msn.com"),
        aviso=MENSAGEM_SO_OAUTH,
    ),
)


def provedor_do_endereco(endereco):
    """O provedor conhecido do domínio do e-mail, ou None."""
    dominio = endereco.rpartition("@")[2].strip().lower()
    return next((provedor for provedor in PROVEDORES if dominio in provedor.dominios), None)


def provedores_exibiveis():
    """O que a tela precisa para reconhecer o domínio: nunca o servidor nem a porta."""
    return [
        {"id": p.id, "nome": p.nome, "dominios": list(p.dominios), "aviso": p.aviso or None} for p in PROVEDORES
    ]


class RecusaDoSmtp(Exception):
    """O SMTP da pessoa não foi salvo. `mensagem` é para ela e nunca traz host, usuário, senha nem endereço.
    `status`: o que a rota responde (422 dados que não servem, 429 tentativas demais, 502 o servidor não respondeu)."""

    def __init__(self, status, mensagem):
        super().__init__(mensagem)
        self.status = status
        self.mensagem = mensagem


@dataclass(frozen=True)
class DadosDoSmtp:
    """O que a pessoa digitou. A senha fica fora do `repr`: um log do objeto nunca a leva."""

    host: str
    porta: int
    seguranca: str
    usuario: str
    senha: str = field(repr=False)
    remetente: str = ""


def dados_do_formulario(usuario, senha, host=None, porta=None, seguranca=None, remetente=""):
    """Os `DadosDoSmtp` do que a pessoa digitou. Sem host, porta e segurança, o domínio do e-mail escolhe os três.

    Domínio desconhecido ou que não aceita senha no SMTP: `RecusaDoSmtp(422)`. Senha de servidor que a mostra em
    blocos (Gmail): os espaços saem, porque a pessoa cola como viu."""
    if host is None:
        provedor = provedor_do_endereco(usuario)
        if provedor is None:
            _recusar(MENSAGEM_SERVIDOR_DESCONHECIDO)
        if not provedor.host:
            _recusar(provedor.aviso)
        host, porta, seguranca = provedor.host, provedor.porta, provedor.seguranca
    if host.strip().lower() in SERVIDORES_COM_SENHA_EM_BLOCOS:
        senha = "".join(senha.split())
    return DadosDoSmtp(host, porta, seguranca, usuario, senha, remetente)


class TentativasDeConexao:
    """Quantas vezes cada pessoa testou um SMTP na janela. Em memória: o teto vale por processo."""

    def __init__(self):
        self._trava = threading.Lock()
        self._por_pessoa = {}

    def registrar(self, id_usuario):
        """Conta uma tentativa. Passou do limite: `RecusaDoSmtp(429)`, sem contar."""
        agora = credenciais.agora()
        with self._trava:
            for pessoa in list(self._por_pessoa):
                fila = self._por_pessoa[pessoa]
                while fila and fila[0] <= agora - JANELA_DE_TENTATIVAS:
                    fila.popleft()
                if not fila:
                    del self._por_pessoa[pessoa]
            fila = self._por_pessoa.setdefault(id_usuario, deque())
            if len(fila) >= TENTATIVAS_NA_JANELA:
                raise RecusaDoSmtp(
                    429, "Muitas tentativas de conexão em pouco tempo. Espere alguns minutos e tente de novo."
                )
            fila.append(agora)

    def limpar(self):
        with self._trava:
            self._por_pessoa.clear()


TENTATIVAS = TentativasDeConexao()


def permite_local(ambiente=os.environ):
    return ambiente.get("EMAIL_SMTP_PERMITIR_LOCAL", "").strip() == "1"


def _recusar(mensagem):
    raise RecusaDoSmtp(422, mensagem)


def configuracao_dos_dados(dados, ambiente=os.environ, conferir_rede=True):
    """A `ConfiguracaoSmtp` dos dados digitados, já validada. Dado que não serve: `RecusaDoSmtp(422)`.

    `conferir_rede`: resolve o nome do servidor e recusa o que não é público. Ao salvar sempre; o envio já confere de
    novo a cada conexão (`somente_rede_publica`)."""
    local = permite_local(ambiente)
    host = dados.host.strip()
    if not isinstance(dados.porta, int) or isinstance(dados.porta, bool):
        _recusar("Informe a porta do servidor (465, 587 ou 2525).")
    if dados.porta not in PORTAS and not (local and dados.porta in PORTAS_LOCAIS):
        _recusar("Porta não permitida. Use 465, 587 ou 2525.")
    if dados.seguranca not in SEGURANCAS and not (local and dados.seguranca == "nenhuma"):
        _recusar("Segurança inválida. Use starttls (porta 587 ou 2525) ou ssl (porta 465).")
    if not PADRAO_HOST.fullmatch(host) and not (local and email_smtp.HOST_RE.fullmatch(host)):
        _recusar("Endereço do servidor inválido. Use o nome, como smtp.exemplo.com.")
    usuario, senha = dados.usuario.strip(), dados.senha
    if not usuario or not senha or len(usuario) > TAMANHO_DO_USUARIO or len(senha) > TAMANHO_DA_SENHA:
        _recusar("Informe o usuário e a senha do servidor.")
    if not (usuario.isascii() and senha.isascii() and usuario.isprintable() and senha.isprintable()):
        _recusar("Usuário e senha só podem ter letras e símbolos sem acento.")
    remetente = dados.remetente.strip() or usuario
    if not email_smtp.endereco_valido(remetente):
        _recusar("Informe o endereço de e-mail que aparece como remetente.")
    if conferir_rede and not local and not email_smtp.servidor_de_rede_publica(host, dados.porta):
        _recusar("Não consegui usar este servidor. Confira o endereço: só servidores públicos de e-mail são aceitos.")
    return email_smtp.ConfiguracaoSmtp(
        host, dados.porta, dados.seguranca, remetente, usuario, senha,
        somente_rede_publica=not local,
    )


def salvar(id_usuario, dados, ambiente=os.environ, antes_de_guardar=None):
    """Valida, testa o login (sem enviar nada) e só então guarda o SMTP da pessoa. Devolve a conta exibível.

    Falha em qualquer etapa: `RecusaDoSmtp`, e nada é guardado. `antes_de_guardar()` roda logo antes de guardar (a
    auditoria): se levantar, nada é guardado. A tentativa conta antes da consulta ao DNS do servidor digitado."""
    TENTATIVAS.registrar(id_usuario)
    configuracao = configuracao_dos_dados(dados, ambiente)
    try:
        email_smtp.verificar_conexao(configuracao)
    except email_smtp.EnvioIndisponivel as erro:
        if erro.tipo == "SMTPAuthenticationError":
            raise RecusaDoSmtp(422, email_smtp.MENSAGEM_LOGIN_RECUSADO) from None
        raise RecusaDoSmtp(502, "Não consegui conectar ao servidor. Confira o endereço, a porta e a segurança.") from None
    except ConnectionError:  # o QA derrubou o envio de e-mail (`mock.falhas`)
        raise RecusaDoSmtp(502, "O envio de e-mail está fora do ar. Tente de novo em instantes.") from None
    if antes_de_guardar is not None:
        antes_de_guardar()
    credenciais.provedor().guardar(
        id_usuario,
        NOME,
        credenciais.Credencial.sem_token(
            conta=configuracao.remetente,
            extras={
                "host": configuracao.host, "porta": configuracao.porta, "seguranca": configuracao.seguranca,
                "usuario": configuracao.usuario, "senha": configuracao.senha, "remetente": configuracao.remetente,
            },
        ),
    )
    return configuracao.remetente


def configuracao_da_pessoa(id_usuario, ambiente=os.environ):
    """A `ConfiguracaoSmtp` do SMTP que a pessoa guardou, ou None (sem conta, ou dado guardado que não vale mais)."""
    credencial = credenciais.provedor().ler(id_usuario, NOME)
    extras = credencial.extras if credencial else {}
    try:
        dados = DadosDoSmtp(
            extras["host"], extras["porta"], extras["seguranca"], extras["usuario"], extras["senha"],
            extras["remetente"],
        )
        return configuracao_dos_dados(dados, ambiente, conferir_rede=False)
    except (KeyError, TypeError, AttributeError, RecusaDoSmtp):
        return None
