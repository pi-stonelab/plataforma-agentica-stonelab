"""Login por link (magic link): a pessoa digita o e-mail, recebe um link e entra sem senha.

Regras de segurança:
- O token é aleatório (`secrets.token_urlsafe`, 256 bits) e o banco guarda só o resumo SHA-256 dele.
- Vale `LINK_DE_ACESSO_MINUTOS` (15) e uma vez só. Usar um link apaga também os outros links da mesma pessoa.
- O uso é atômico (DELETE ... RETURNING): dois pedidos com o mesmo link, só um entra.
- Pedir o link tem a mesma resposta para e-mail cadastrado ou não, e o trabalho (banco e envio) roda depois da
  resposta (`BackgroundTasks`): nem o texto nem o tempo de resposta revelam quais e-mails existem.
- Funcionário desligado ou afastado não recebe link, e quem for desligado depois de pedir não entra com ele.
- Cada pessoa tem no máximo `LIMITE_POR_PESSOA` links valendo ao mesmo tempo; passou disso, o pedido é ignorado em
  silêncio (responder diferente revelaria que o e-mail existe).
- O endereço do link vem da configuração (`LINK_DE_ACESSO_URL`), nunca do cabeçalho Host do pedido.
- O token vai depois do "#" no link: o navegador não manda essa parte ao servidor, então ela não aparece em log de
  servidor nem no cabeçalho Referer. A interface troca o token e o apaga da barra de endereço.
- Logs e auditoria levam só o id da conta: nada de e-mail nem de token.
- `LINK_DE_ACESSO_NO_TERMINAL=1` (só na máquina de quem desenvolve ou da demonstração) mostra no terminal o link de
  endereço reservado para exemplo (`.example`, `.test`), que não recebe e-mail. Endereço real continua recebendo por e-mail.
"""

import hashlib
import logging
import os
import re
import secrets
from datetime import UTC, datetime, timedelta

from dotenv import dotenv_values
from ferramentas import email_smtp
from ferramentas.base import EfeitoIncerto, ErroFerramenta
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import models
from app.auth import normalizar_email
from app.config import configuracao
from app.db import SessaoLocal
from app.permissoes import Acesso, AcessoRecusado, DiretorioIndisponivel, montar_acesso

logger = logging.getLogger(__name__)

LIMITE_POR_PESSOA = 3  # links valendo ao mesmo tempo, por pessoa
LIMITE_GERAL = 200  # links valendo ao mesmo tempo, na plataforma inteira
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{32,64}")  # o token_urlsafe(32) tem 43 caracteres

ACAO_PEDIDO = "login.pedir_link"
ACAO_ENTRADA = "login.entrar_com_link"
ALVO = "link_de_acesso"

ASSUNTO = "Seu link de acesso ao Stonelab"
CORPO = """Olá, {nome}.

Use o link abaixo para entrar no Stonelab. Ele vale por {minutos} minutos e só funciona uma vez.

{link}

Se você não pediu este acesso, ignore este e-mail. Sem abrir o link, ninguém entra na sua conta."""


def agora() -> datetime:
    """O relógio do módulo (os testes trocam)."""
    return datetime.now(UTC)


def resumo(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def montar_link(token: str) -> str:
    """O link do e-mail: `LINK_DE_ACESSO_URL` + `#/login?token=...`. Endereço fora do padrão: ValueError."""
    base = configuracao.link_de_acesso_url.strip()
    if not base.startswith(("https://", "http://")) or "#" in base:
        raise ValueError("LINK_DE_ACESSO_URL inválida no .env.")
    return f"{base}#/login?token={token}"


# ------------------------------------------------------------------------------------------ pedir o link
def pedir(email: str) -> None:
    """Cria o link e envia por e-mail, se o e-mail for de uma conta ativa. Roda depois da resposta da rota.

    Nunca levanta: um erro aqui não muda nada para quem pediu (a resposta já foi)."""
    try:
        destino = _criar_link(email)
    except Exception as erro:  # noqa: BLE001  (tarefa em segundo plano: registra o tipo e segue)
        # Só o tipo: a mensagem de um erro do banco traz os parâmetros da consulta (o e-mail).
        logger.error("link de acesso não criado: tipo=%s", type(erro).__name__)
        return
    if destino is not None:
        _entregar(*destino)


def _criar_link(email: str) -> tuple[str, str, str] | None:
    """Grava o link e devolve `(nome, email, token)` para o envio, ou None se não há o que enviar."""
    momento = agora()
    with SessaoLocal() as sessao:
        conta = sessao.scalar(select(models.Usuario).where(models.Usuario.email == normalizar_email(email)))
        if conta is None:
            return None
        try:
            montar_acesso(sessao, conta.id)  # desligado, afastado ou perfil inválido não recebem link
        except AcessoRecusado:
            _auditar(sessao, conta.id, ACAO_PEDIDO, permitido=False, momento=momento)
            sessao.commit()
            return None
        except DiretorioIndisponivel:
            logger.warning("link de acesso não criado: diretório indisponível")
            return None

        sessao.execute(delete(models.LinkDeAcesso).where(models.LinkDeAcesso.expira_em <= momento))
        da_pessoa = sessao.scalar(
            select(func.count()).select_from(models.LinkDeAcesso).where(models.LinkDeAcesso.id_usuario == conta.id)
        )
        no_total = sessao.scalar(select(func.count()).select_from(models.LinkDeAcesso))
        if da_pessoa >= LIMITE_POR_PESSOA or no_total >= LIMITE_GERAL:
            logger.warning("link de acesso não criado: limite de links atingido (conta=%s)", conta.id)
            _auditar(sessao, conta.id, ACAO_PEDIDO, permitido=False, momento=momento)
            sessao.commit()
            return None

        token = secrets.token_urlsafe(32)
        sessao.add(
            models.LinkDeAcesso(
                resumo=resumo(token),
                id_usuario=conta.id,
                criado_em=momento,
                expira_em=momento + timedelta(minutes=configuracao.link_de_acesso_minutos),
            )
        )
        _auditar(sessao, conta.id, ACAO_PEDIDO, permitido=True, momento=momento)
        sessao.commit()
        return conta.nome, conta.email, token


def _entregar(nome: str, email: str, token: str) -> None:
    try:
        link = montar_link(token)
    except ValueError as erro:
        logger.error("link de acesso não enviado: %s", erro)
        return

    if configuracao.link_de_acesso_no_terminal and email_smtp.endereco_de_exemplo(email):
        # Só em desenvolvimento e na demonstração (ver config.py), e só para endereço de exemplo, que não recebe e-mail.
        # print, e não logger: aparece no terminal do uvicorn sem configurar log.
        print(f"\n[link de acesso] {email}\n{link}\n", flush=True)
        return

    try:
        config = email_smtp.configuracao(ambiente_de_email())
    except email_smtp.ConfiguracaoInvalida as erro:
        logger.error("link de acesso não enviado: %s", erro)
        return
    if config is None:
        logger.warning(
            "link de acesso não enviado: envio de e-mail desligado (EMAIL_SMTP_HOST vazio). "
            "Em desenvolvimento, use LINK_DE_ACESSO_NO_TERMINAL=1."
        )
        return

    primeiro_nome = (nome.split() or ["tudo bem"])[0]
    corpo = CORPO.format(nome=primeiro_nome, minutos=configuracao.link_de_acesso_minutos, link=link)
    try:
        email_smtp.enviar(email, ASSUNTO, corpo, config)
    except (email_smtp.EnvioIndisponivel, EfeitoIncerto, ErroFerramenta) as erro:
        logger.warning("link de acesso não enviado: tipo=%s", type(erro).__name__)


CHAVES_DE_EMAIL = (
    "EMAIL_SMTP_HOST", "EMAIL_SMTP_PORTA", "EMAIL_SMTP_SEGURANCA", "EMAIL_SMTP_USUARIO", "EMAIL_SMTP_SENHA",
    "EMAIL_REMETENTE",
)


def ambiente_de_email() -> dict[str, str]:
    """A configuração do SMTP: do .env (raiz ou backend/) e, por cima, do ambiente do processo.

    No Docker o `env_file` já põe o .env no ambiente; rodando o uvicorn direto, não. Ler o .env aqui faz o link sair
    por e-mail nos dois jeitos. Uma variável do ambiente, mesmo vazia, vence o .env (os testes contam com isso)."""
    ambiente: dict[str, str] = {}
    for caminho in (".env", "../.env"):  # os mesmos do config.py, na mesma ordem (o último vence, como lá)
        ambiente.update({k: v or "" for k, v in dotenv_values(caminho).items() if k in CHAVES_DE_EMAIL})
    ambiente.update({k: os.environ[k] for k in CHAVES_DE_EMAIL if k in os.environ})
    return ambiente


# ------------------------------------------------------------------------------------------ entrar com o link
def entrar(sessao: Session, token: str) -> Acesso:
    """Troca o token do link pelo acesso da pessoa. Vencido, usado, inventado ou conta inativa: AcessoRecusado.

    Diretório fora do ar: DiretorioIndisponivel, e o link continua valendo (a pessoa tenta de novo em instantes)."""
    if not isinstance(token, str) or TOKEN_RE.fullmatch(token) is None:
        raise AcessoRecusado
    momento = agora()
    linha = sessao.execute(
        delete(models.LinkDeAcesso)
        .where(models.LinkDeAcesso.resumo == resumo(token), models.LinkDeAcesso.expira_em > momento)
        .returning(models.LinkDeAcesso.id_usuario)
    ).first()
    if linha is None:
        sessao.rollback()
        raise AcessoRecusado

    id_usuario = linha.id_usuario
    try:
        acesso = montar_acesso(sessao, id_usuario)  # desligado depois de pedir o link não entra
    except DiretorioIndisponivel:
        sessao.rollback()  # devolve o link: a falha não foi da pessoa
        raise
    except AcessoRecusado:
        _auditar(sessao, id_usuario, ACAO_ENTRADA, permitido=False, momento=momento)
        sessao.commit()  # o link já foi gasto
        raise

    # Os outros links da pessoa deixam de valer: um e-mail antigo esquecido na caixa não entra mais.
    sessao.execute(delete(models.LinkDeAcesso).where(models.LinkDeAcesso.id_usuario == id_usuario))
    _auditar(sessao, id_usuario, ACAO_ENTRADA, permitido=True, momento=momento)
    sessao.commit()
    return acesso


def _auditar(sessao: Session, id_usuario: str, acao: str, *, permitido: bool, momento: datetime) -> None:
    sessao.add(models.Auditoria(quando=momento, id_usuario=id_usuario, acao=acao, alvo=ALVO, permitido=permitido))
