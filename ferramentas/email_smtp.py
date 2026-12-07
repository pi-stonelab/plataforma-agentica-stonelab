"""Envio de e-mail por SMTP (`smtplib`): o envio do `enviar_email`.

A configuração vem só do ambiente (.env) e é lida na hora de cada uso. Sem `EMAIL_SMTP_HOST`, o envio está
desligado: o `enviar_email` responde que o envio não está configurado e não monta prévia.

Segurança:
- Fora do localhost a conexão é sempre cifrada (STARTTLS ou SSL) e o certificado é conferido. Servidor que
  não oferece STARTTLS não recebe nada: não há volta para texto puro, e a senha nunca vai sem TLS.
- Na conta da plataforma o remetente é fixo (`EMAIL_REMETENTE`). O destinatário vem do cadastro (lojista ou colega), do
  endereço que a pessoa digitou e conferiu, e é sempre um endereço só. O funcionário que
  confirmou aparece no nome ("Ana via Stone") e no "responder para" (Reply-To): quem recebe responde a ele, e o envio
  continua pela conta da plataforma. No SMTP próprio, no Gmail e no Outlook (`integracoes/envio_de_email.py`) a mensagem
  é a mesma, mas o remetente é a conta da pessoa e não há "responder para".
- Erros e logs levam só a etapa e o tipo da falha: nada de host, usuário, senha, endereço ou texto.
- Falha antes de a mensagem seguir vira `EnvioIndisponivel` (nada foi enviado). Falha depois de o texto ir ao
  servidor, sem resposta dele, vira `EfeitoIncerto`: o e-mail pode ter saído.
- Assunto e corpo passam por `assunto_valido` e `corpo_valido` na prévia e no envio: a pessoa nunca confirma um
  texto que o envio recusaria.

Teste manual com um endereço seu (com `MODO_TERMINAL=1`):
    python -m ferramentas.email_smtp --testar <seu endereço>
"""

import argparse
import ipaddress
import logging
import os
import re
import secrets
import smtplib
import socket
import ssl
import unicodedata
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import format_datetime, formataddr

from mock import falhas

from ferramentas.base import EfeitoIncerto, ErroFerramenta

logger = logging.getLogger(__name__)
_resolver = socket.getaddrinfo  # os testes trocam: a suíte não consulta DNS de verdade

SEGURANCAS = ("starttls", "ssl", "nenhuma")
PORTA_PADRAO = {"starttls": 587, "ssl": 465, "nenhuma": 1025}
HOSTS_LOCAIS = ("localhost", "127.0.0.1", "::1")  # só neles vale `nenhuma` (ex.: o Mailpit)
TEMPO_LIMITE = 15  # segundos por operação de rede
RECUSAS = (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError)
# Metade de par substituto ("\ud800", que um JSON do modelo pode trazer) não vira UTF-8: a mensagem não sai.
CATEGORIAS_FORA_DO_CORPO = ("Cs",)
# No assunto, também os controles (inclui \n, \r e \x85) e os separadores de linha e de parágrafo do Unicode
# (\u2028, \u2029): tudo o que o `str.splitlines`, usado pelo EmailMessage para recusar cabeçalho, trata como quebra.
CATEGORIAS_FORA_DO_ASSUNTO = (*CATEGORIAS_FORA_DO_CORPO, "Cc", "Zl", "Zp")

ENDERECO_RE = re.compile(r"[^@\s,;<>()\"']+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")
HOST_RE = re.compile(r"[A-Za-z0-9.-]+|[0-9A-Fa-f:]+")
PORTA_RE = re.compile(r"[0-9]{1,5}")  # só dígitos ASCII: "²" passa no isdigit e quebra no int
NOME_EXIBIDO = "Stone"
TOPOS_RESERVADOS = frozenset({"example", "test", "invalid", "localhost"})
DOMINIOS_DE_EXEMPLO = ("example.com", "example.net", "example.org")
ASSUNTO_DO_TESTE_MANUAL = "Teste de envio da Plataforma Agêntica"
CORPO_DO_TESTE_MANUAL = "Se este e-mail chegou, o envio por SMTP da plataforma está funcionando."


class ConfiguracaoInvalida(ConnectionError):
    """Uma variável `EMAIL_*` está errada. A mensagem diz qual, nunca o valor."""


class EnvioIndisponivel(ConnectionError):
    """O envio falhou antes de a mensagem seguir: nada foi enviado. Guarda a etapa e o tipo da falha."""

    def __init__(self, etapa, tipo):
        super().__init__(f"envio por SMTP indisponível na etapa {etapa}")
        self.etapa = etapa
        self.tipo = tipo


@dataclass(frozen=True)
class ConfiguracaoSmtp:
    host: str
    porta: int
    seguranca: str
    remetente: str
    usuario: str = ""
    senha: str = field(default="", repr=False)  # fora do repr: um log da configuração não leva a senha
    somente_rede_publica: bool = False  # SMTP que a pessoa digitou: recusa servidor de rede privada (SSRF), a cada conexão


# Só letras: com dígito, um id como MSG-A12345678901 passaria pela máscara de texto livre como se fosse CPF.
LETRAS_DO_ID = "BCDFGHJKLMNPQRSTVWXZ"
TAMANHO_DO_ID = 12


def endereco_valido(texto):
    return isinstance(texto, str) and ENDERECO_RE.fullmatch(texto) is not None


def endereco_de_exemplo(endereco):
    """True se o domínio é reservado para exemplo (RFC 2606): o e-mail não chega a ninguém."""
    dominio = endereco.rpartition("@")[2].lower().rstrip(".")
    if dominio.rpartition(".")[2] in TOPOS_RESERVADOS:
        return True
    return any(dominio == reservado or dominio.endswith("." + reservado) for reservado in DOMINIOS_DE_EXEMPLO)


def _sem_categoria(texto, categorias):
    return not any(unicodedata.category(caractere) in categorias for caractere in texto)


def assunto_valido(assunto):
    """Uma linha só, sem caractere de controle. A mesma regra vale na prévia e no envio."""
    return _sem_categoria(assunto, CATEGORIAS_FORA_DO_ASSUNTO)


def corpo_valido(corpo):
    """Texto que vira UTF-8. A mesma regra vale na prévia e no envio."""
    return _sem_categoria(corpo, CATEGORIAS_FORA_DO_CORPO)


MENSAGEM_DESLIGADO = "O envio de e-mail não está ligado nesta plataforma. Nada foi enviado."
MENSAGEM_DESLIGADO_NO_TERMINAL = "Envio de e-mail desligado: defina EMAIL_SMTP_HOST no .env (veja o .env.example)."
MENSAGEM_LOGIN_RECUSADO = (
    "O servidor SMTP recusou o usuário e a senha. No Gmail, use uma senha de app (não a senha da conta)."
)
MENSAGEM_ASSUNTO_INVALIDO = "O assunto deve ter uma linha só."
MENSAGEM_CORPO_INVALIDO = "O corpo tem um caractere inválido."


def descricao_do_envio():
    """Por onde o e-mail saiu, para o terminal mostrar a quem confirmou."""
    return "enviado por SMTP"


def _invalida(variavel):
    logger.warning("configuracao de e-mail invalida: variavel=%s", variavel)
    return ConfiguracaoInvalida(f"{variavel} inválida no .env.")


def configuracao(ambiente=os.environ):
    """A configuração do SMTP lida do ambiente, ou None se o envio por SMTP está desligado."""
    host = ambiente.get("EMAIL_SMTP_HOST", "").strip()
    if not host:
        return None
    if HOST_RE.fullmatch(host) is None:
        raise _invalida("EMAIL_SMTP_HOST")
    seguranca = ambiente.get("EMAIL_SMTP_SEGURANCA", "").strip().lower() or "starttls"
    if seguranca not in SEGURANCAS or (seguranca == "nenhuma" and host.lower() not in HOSTS_LOCAIS):
        raise _invalida("EMAIL_SMTP_SEGURANCA")
    porta_texto = ambiente.get("EMAIL_SMTP_PORTA", "").strip()
    if not porta_texto:
        porta = PORTA_PADRAO[seguranca]
    elif PORTA_RE.fullmatch(porta_texto):
        porta = int(porta_texto)
    else:
        raise _invalida("EMAIL_SMTP_PORTA")
    if not 0 < porta < 65536:
        raise _invalida("EMAIL_SMTP_PORTA")
    remetente = ambiente.get("EMAIL_REMETENTE", "").strip()
    if not endereco_valido(remetente):
        raise _invalida("EMAIL_REMETENTE")
    usuario = ambiente.get("EMAIL_SMTP_USUARIO", "").strip()
    senha = ambiente.get("EMAIL_SMTP_SENHA", "")
    if bool(usuario) != bool(senha):
        raise _invalida("EMAIL_SMTP_USUARIO e EMAIL_SMTP_SENHA")
    # O login do smtplib manda usuário e senha em ASCII: acento ou "ç" quebraria todo envio.
    if not usuario.isascii():
        raise _invalida("EMAIL_SMTP_USUARIO")
    if not senha.isascii():
        raise _invalida("EMAIL_SMTP_SENHA")
    return ConfiguracaoSmtp(host, porta, seguranca, remetente, usuario, senha)


def exigir_configuracao(ambiente=os.environ):
    """A configuração do SMTP; sem `EMAIL_SMTP_HOST`, `ErroFerramenta` de integração indisponível."""
    config = configuracao(ambiente)
    if config is None:
        raise ErroFerramenta("integracao_indisponivel", MENSAGEM_DESLIGADO)
    return config


def montar(para, assunto, corpo, config, funcionario=None):
    """Valida e monta o e-mail de texto puro: devolve `(mensagem, id)` (id como `MSG-KBTQXWRMFZHD`).

    É a mesma mensagem para todas as formas de envio (SMTP da plataforma, SMTP próprio, Gmail e Outlook): só `enviar`
    a entrega por SMTP, e Gmail e Outlook mandam `mensagem.as_bytes()` pela API. `config` dá o remetente
    (`configuracao_de_conta` monta uma sem servidor). `para` é o endereço do destinatário. `funcionario`
    ({"nome", "email"}, de quem confirmou) vira o nome exibido e o Reply-To; sem ele, ou com e-mail inválido, a
    mensagem sai só com o remetente."""
    falhas.verificar("email")
    if not endereco_valido(para):
        raise ErroFerramenta("nao_encontrado", "O contato do lojista não tem um e-mail válido.")
    if not assunto_valido(assunto):
        raise ErroFerramenta("parametro_invalido", MENSAGEM_ASSUNTO_INVALIDO)
    if not corpo_valido(corpo):
        raise ErroFerramenta("parametro_invalido", MENSAGEM_CORPO_INVALIDO)
    id_mensagem = "MSG-" + "".join(secrets.choice(LETRAS_DO_ID) for _ in range(TAMANHO_DO_ID))
    return _montar_mensagem(config, para, assunto, corpo, id_mensagem, funcionario or {}), id_mensagem


def configuracao_de_conta(remetente):
    """A configuração de uma conta que envia por API (Gmail, Outlook): só o remetente."""
    return ConfiguracaoSmtp("", 0, "ssl", remetente)


def enviar(para, assunto, corpo, config, funcionario=None):
    """Envia um e-mail de texto puro por SMTP e devolve o id dele (como `MSG-KBTQXWRMFZHD`). Ver `montar`.

    Levanta `EnvioIndisponivel` (nada saiu) ou `EfeitoIncerto` (pode ter saído)."""
    mensagem, id_mensagem = montar(para, assunto, corpo, config, funcionario)
    servidor = _abrir(config)
    try:
        _entregar(servidor, mensagem)
    finally:
        _fechar(servidor)
    return id_mensagem


def explicar_falha(erro):
    """A falha de `EnvioIndisponivel` em português, para o terminal de quem configura (nunca para o agente)."""
    if erro.tipo == "SMTPAuthenticationError":
        return MENSAGEM_LOGIN_RECUSADO
    return f"Não enviou: falha na etapa {erro.etapa} ({erro.tipo})."


def verificar_conexao(config):
    """Conecta, cifra e faz o login, sem mandar nada (o `testar` da integração). Falha: `EnvioIndisponivel`."""
    falhas.verificar("email")
    _fechar(_abrir(config))


def _de(config, funcionario):
    """O From: o remetente da plataforma, com o primeiro nome de quem confirmou ("Ana via Stone")."""
    nomes = str(funcionario.get("nome") or "").split()  # split também tira quebras de linha
    exibido = f"{nomes[0]} via {NOME_EXIBIDO}" if nomes else NOME_EXIBIDO
    return formataddr((exibido, config.remetente))


def _montar_mensagem(config, para, assunto, corpo, id_mensagem, funcionario):
    dominio = config.remetente.rpartition("@")[2]
    mensagem = EmailMessage()
    try:  # o EmailMessage recusa quebra de linha em cabeçalho (injeção de cabeçalho)
        mensagem["From"] = _de(config, funcionario)
        mensagem["To"] = para
        mensagem["Subject"] = assunto
        if endereco_valido(funcionario.get("email")):
            mensagem["Reply-To"] = funcionario["email"]
    except ValueError:
        raise ErroFerramenta("parametro_invalido", "Assunto ou destinatário inválido.") from None
    mensagem["Date"] = format_datetime(datetime.now(UTC))
    mensagem["Message-ID"] = f"<{id_mensagem.lower()}@{dominio}>"
    mensagem.set_content(corpo)
    return mensagem


def servidor_de_rede_publica(host, porta):
    """True se TODOS os endereços que `host` resolve são públicos (nada de localhost, rede privada, link-local, CGNAT).
    Nome que não resolve: False. A conferência é a cada conexão: o DNS pode mudar depois de a conta ser salva."""
    try:
        enderecos = {item[4][0] for item in _resolver(host, porta, type=socket.SOCK_STREAM)}
    except (OSError, UnicodeError):
        return False
    try:
        return bool(enderecos) and all(_ip_publico(endereco) for endereco in enderecos)
    except ValueError:
        return False


def _ip_publico(endereco):
    ip = ipaddress.ip_address(endereco.partition("%")[0])  # o escopo do IPv6 ("fe80::1%eth0") não faz parte do endereço
    return (getattr(ip, "ipv4_mapped", None) or ip).is_global


def _abrir(config):
    """Conecta, cifra e faz o login. Qualquer falha aqui: nada foi enviado."""
    if config.somente_rede_publica and not servidor_de_rede_publica(config.host, config.porta):
        raise _indisponivel("destino", ConnectionRefusedError())  # só o tipo vai ao log: nunca o host
    contexto = ssl.create_default_context()  # confere o certificado e o nome do servidor
    try:
        if config.seguranca == "ssl":
            servidor = smtplib.SMTP_SSL(config.host, config.porta, timeout=TEMPO_LIMITE, context=contexto)
        else:
            servidor = smtplib.SMTP(config.host, config.porta, timeout=TEMPO_LIMITE)
        try:
            if config.seguranca == "starttls":
                servidor.starttls(context=contexto)  # sem STARTTLS no servidor: erro, e nada mais segue
            if config.usuario:
                servidor.login(config.usuario, config.senha)
        except BaseException:
            _fechar(servidor)
            raise
    except (OSError, smtplib.SMTPException) as erro:
        raise _indisponivel("conexao", erro) from None
    return servidor


def _entregar(servidor, mensagem):
    """Manda a mensagem. Recusa do servidor ou falta de suporte: nada saiu. Queda sem resposta: pode ter saído."""
    try:
        servidor.send_message(mensagem)
    except RECUSAS as erro:
        raise _indisponivel("recusa", erro) from None
    except smtplib.SMTPNotSupportedError as erro:  # endereço com acento e servidor sem SMTPUTF8: antes do MAIL
        raise _indisponivel("suporte", erro) from None
    except (OSError, smtplib.SMTPException) as erro:
        logger.warning("envio por smtp incerto: tipo=%s", type(erro).__name__)
        raise EfeitoIncerto() from None


def _fechar(servidor):
    with suppress(OSError, smtplib.SMTPException):
        servidor.quit()
    with suppress(OSError):
        servidor.close()


def _indisponivel(etapa, erro):
    tipo = type(erro).__name__
    logger.warning("envio por smtp falhou: etapa=%s tipo=%s", etapa, tipo)
    return EnvioIndisponivel(etapa, tipo)


def principal(argumentos=None, ambiente=os.environ, escrever=print):
    """`python -m ferramentas.email_smtp --testar <endereço>`: um e-mail de teste, sem agente nem dado."""
    analisador = argparse.ArgumentParser(description="Teste do envio de e-mail por SMTP.")
    analisador.add_argument("--testar", metavar="ENDERECO", required=True, help="para onde mandar o teste")
    destino = analisador.parse_args(argumentos).testar.strip()
    if ambiente.get("MODO_TERMINAL") != "1":  # O12: ferramenta de desenvolvimento, só local
        raise SystemExit("Modo terminal desligado. Defina MODO_TERMINAL=1 para usar.")
    if not endereco_valido(destino):
        raise SystemExit("Endereço de teste inválido.")
    try:
        config = configuracao(ambiente)
        if config is None:
            raise SystemExit(MENSAGEM_DESLIGADO_NO_TERMINAL)
        id_mensagem = enviar(destino, ASSUNTO_DO_TESTE_MANUAL, CORPO_DO_TESTE_MANUAL, config)
    except ConfiguracaoInvalida as erro:
        raise SystemExit(str(erro)) from None
    except ErroFerramenta as erro:
        raise SystemExit(erro.mensagem) from None
    except EnvioIndisponivel as erro:
        raise SystemExit(explicar_falha(erro)) from None
    except EfeitoIncerto:
        raise SystemExit("O servidor não confirmou: o e-mail pode ter saído. Confira a caixa de entrada.") from None
    except ConnectionError:
        raise SystemExit("Envio desligado pelo mock (MOCK_FALHAS tem email).") from None
    escrever(f"Enviado ({id_mensagem}). Confira a caixa de entrada e o spam.")


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    principal()
