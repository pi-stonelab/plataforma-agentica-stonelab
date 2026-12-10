"""Gestão de acessos: o GestorDeAcessos atribui e remove o perfil de cada pessoa.

A regra é a do `seguranca/` (`Plataforma.atribuir_role` e `remover_role`): só o gestor administra perfis, nunca o
próprio, e cada tentativa vai para a auditoria antes de qualquer mudança. Este módulo acrescenta o que o banco e o
diretório pedem:
- Colaborador e Supervisor usam ferramentas: precisam de cargo no diretório e de área. Quem não tem (auditor, admin,
  a conta G0001) só recebe perfis sem ferramentas. Sem essa trava a pessoa ficaria trancada fora (a porta 1 negaria).
- Remover o acesso grava o perfil vazio (`SEM_PERFIL`): a porta 1 (`montar_acesso`) nega a pessoa no pedido seguinte.
- Fora do perfil Supervisor, as áreas extras são apagadas, para não voltarem sozinhas numa promoção futura.
- O acesso a dados (carteira, nível N1/N2) continua vindo do cargo: trocar o perfil não abre dado de lojista.

Contas novas (`criar_conta`): o gestor cria uma conta com nome, e-mail e perfil. Ela nasce sem cargo no diretório, então
só recebe perfis sem ferramentas (Auditor, AdminGlobal, GestorDeAcessos). A senha é aleatória e ninguém a conhece: a
pessoa entra pelo link de acesso enviado ao e-mail. As contas da demo (seed) não mudam.
"""

import secrets
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime

from ferramentas import dados_sinteticos
from ferramentas.email_smtp import endereco_valido
from seguranca import permissoes as seg
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models
from app.auth import gerar_hash, normalizar_email
from app.permissoes import PERFIS, Acesso, DiretorioIndisponivel, nome_da_area
from app.registro import gravar_evento

SEM_PERFIL = ""
# Ordem em que a tela mostra os perfis.
ORDEM_DOS_PERFIS = ("Colaborador", "Supervisor", "Auditor", "AdminGlobal", "GestorDeAcessos")

MENSAGEM_PROPRIO_PERFIL = "Você não pode alterar o próprio perfil."
MENSAGEM_PERFIL_INVALIDO = "Este perfil não serve para esta pessoa: {motivo}"
MOTIVO_SEM_AREA = "ele precisa de uma área de trabalho, e o cargo dela não tem."
MOTIVO_SEM_CARGO = "ele usa ferramentas, e esta conta não tem cargo no diretório de funcionários."
MOTIVO_DESCONHECIDO = "perfil desconhecido."
MENSAGEM_JA_SEM_ACESSO = "Esta pessoa já está sem acesso."
MENSAGEM_EMAIL_REPETIDO = "Já existe uma conta com este e-mail."
MENSAGEM_EMAIL_INVALIDO = "Digite um e-mail válido."
MENSAGEM_NOME_INVALIDO = "Digite o nome da pessoa (de 2 a 120 caracteres, sem símbolos de controle)."
MENSAGEM_PERFIL_DE_CONTA_NOVA = (
    "Conta nova não tem cargo no diretório de funcionários: só recebe Auditor, Admin global ou Gestor de acessos."
)
PREFIXO_DE_CONTA_NOVA = "C"  # ids das contas criadas pelo gestor (as do seed são F0001... e G0001)
ACAO_CRIAR_CONTA = "CRIAR_CONTA"


class PessoaNaoEncontrada(Exception):
    """Id que não está em `usuarios`. Vira 404."""


class ProprioPerfil(Exception):
    """O gestor tentou mudar o próprio perfil. Vira 403 com a mensagem fixa."""


class PerfilInvalido(Exception):
    """Perfil desconhecido ou que não serve para a pessoa. Vira 422 com o motivo."""


class EmailRepetido(Exception):
    """Já existe conta com o e-mail. Vira 409."""


class JaSemAcesso(Exception):
    """Remover o acesso de quem já está sem. Vira 409."""


class _SemPerfil(seg.Usuario):
    """Só para cadastrar na `Plataforma` do pedido quem está sem perfil. Nunca entra em ROLES: não dá acesso."""

    def pode(self, acao, agente) -> bool:
        return False


@dataclass(frozen=True)
class Situacao:
    """O que o diretório diz da pessoa agora."""

    area_slug: str | None
    ativo: bool


# ------------------------------------------------------------------------------------------ leitura
def situacao_de(conta: models.Usuario) -> Situacao:
    """Área e situação da pessoa. Com cargo, vêm do diretório (mesmo inativo); sem cargo, da conta."""
    if not conta.id_funcionario:
        return Situacao(conta.area, True)
    try:
        funcionario = dados_sinteticos.buscar_funcionario(conta.id_funcionario)
    except ConnectionError:
        raise DiretorioIndisponivel from None
    if funcionario is None:
        return Situacao(None, False)
    return Situacao(funcionario.get("area"), funcionario.get("situacao") == "ativo")


def motivo_para_recusar(conta: models.Usuario, situacao: Situacao, perfil: str) -> str | None:
    """Por que `perfil` não serve para a pessoa, ou None se serve."""
    classe = PERFIS.get(perfil)
    if classe is None:
        return MOTIVO_DESCONHECIDO
    if classe.usa_ferramentas and not conta.id_funcionario:
        return MOTIVO_SEM_CARGO
    try:
        classe(conta.id, _area(situacao.area_slug), id=conta.id)  # Colaborador e Supervisor sem área: ValueError
    except ValueError:
        return MOTIVO_SEM_AREA
    return None


def perfis_possiveis(conta: models.Usuario, situacao: Situacao) -> list[str]:
    return [perfil for perfil in ORDEM_DOS_PERFIS if motivo_para_recusar(conta, situacao, perfil) is None]


def ficha(conta: models.Usuario, situacao: Situacao, gestor_id: str) -> dict:
    """Uma pessoa como a tela recebe (frontend/CONTRATO_API.md, 6.8)."""
    return {
        "id": conta.id,
        "nome": conta.nome,
        "email": conta.email,
        "perfil": conta.perfil if conta.perfil in PERFIS else None,
        "area": nome_da_area(_area(situacao.area_slug)),
        "situacao": "ativo" if situacao.ativo else "inativo",
        "perfis_possiveis": perfis_possiveis(conta, situacao),
        "voce": conta.id == gestor_id,
    }


def listar(sessao: Session, acesso: Acesso) -> list[dict]:
    _exigir_gestor(acesso)
    contas = sessao.scalars(select(models.Usuario).order_by(models.Usuario.nome, models.Usuario.id)).all()
    return [ficha(conta, situacao_de(conta), acesso.conta.id) for conta in contas]


def perfis_de_conta_nova() -> list[str]:
    """Conta nova não tem cargo: só os perfis que não usam ferramentas."""
    return [perfil for perfil in ORDEM_DOS_PERFIS if not PERFIS[perfil].usa_ferramentas]


# ------------------------------------------------------------------------------------------ conta nova
def criar_conta(sessao: Session, acesso: Acesso, nome: str, email: str, perfil: str) -> dict:
    """Cria uma conta sem cargo. Grava a auditoria antes; sem rastro, sem conta (AcessoNegado vira 403)."""
    _exigir_gestor(acesso)
    nome = " ".join(str(nome).split())
    if not 2 <= len(nome) <= 120 or any(unicodedata.category(c).startswith("C") for c in nome):
        raise PerfilInvalido(MENSAGEM_NOME_INVALIDO)
    email = normalizar_email(str(email))
    if len(email) > 254 or not endereco_valido(email):
        raise PerfilInvalido(MENSAGEM_EMAIL_INVALIDO)
    if perfil not in perfis_de_conta_nova():
        raise PerfilInvalido(MENSAGEM_PERFIL_DE_CONTA_NOVA)
    if sessao.scalar(select(func.count()).select_from(models.Usuario).where(models.Usuario.email == email)):
        raise EmailRepetido(MENSAGEM_EMAIL_REPETIDO)

    id_novo = _id_livre(sessao)
    try:
        gravar_evento(
            seg.Evento(
                quando=datetime.now(UTC), id_usuario=acesso.conta.id,
                acao=f"{ACAO_CRIAR_CONTA}:{perfil}", alvo=id_novo, permitido=True,
            )
        )
    except Exception:  # noqa: BLE001  (falha fechada: sem auditoria, sem conta)
        raise seg.AcessoNegado("criar conta negado: auditoria indisponível") from None
    conta = models.Usuario(
        id=id_novo,
        id_funcionario=None,
        nome=nome,
        email=email,
        senha_hash=gerar_hash(secrets.token_urlsafe(48)[:64]),  # ninguém conhece: entra pelo link de acesso
        perfil=perfil,
        area=None,
        areas_extras=[],
    )
    sessao.add(conta)
    try:
        sessao.commit()
    except IntegrityError:  # outro pedido criou o mesmo e-mail ao mesmo tempo
        sessao.rollback()
        raise EmailRepetido(MENSAGEM_EMAIL_REPETIDO) from None
    return ficha(conta, situacao_de(conta), acesso.conta.id)


def _id_livre(sessao: Session) -> str:
    while True:
        candidato = PREFIXO_DE_CONTA_NOVA + secrets.token_hex(5).upper()
        if sessao.get(models.Usuario, candidato) is None:
            return candidato


# ------------------------------------------------------------------------------------------ mudanças
def atribuir(sessao: Session, acesso: Acesso, id_alvo: str, perfil: str) -> dict:
    """Dá `perfil` à pessoa (também devolve o acesso a quem estava sem). Mesmo perfil: nada muda, nada é gravado."""
    _exigir_gestor(acesso)
    conta, situacao = _alvo(sessao, acesso, id_alvo)
    motivo = motivo_para_recusar(conta, situacao, perfil)
    if motivo is not None:
        raise PerfilInvalido(MENSAGEM_PERFIL_INVALIDO.format(motivo=motivo))
    if conta.perfil == perfil:
        return ficha(conta, situacao, acesso.conta.id)

    plataforma, alvo = _plataforma(acesso, conta, situacao)
    # Confere a regra e grava a auditoria antes da mudança: sem rastro, sem mudança (AcessoNegado vira 403).
    plataforma.atribuir_role(acesso.pessoa, alvo, PERFIS[perfil], _area(situacao.area_slug))
    conta.perfil = perfil
    if perfil != "Supervisor":
        conta.areas_extras = []
    sessao.commit()
    return ficha(conta, situacao, acesso.conta.id)


def remover(sessao: Session, acesso: Acesso, id_alvo: str) -> dict:
    """Tira o perfil: a pessoa perde o acesso no pedido seguinte e não entra mais até receber um perfil."""
    _exigir_gestor(acesso)
    conta, situacao = _alvo(sessao, acesso, id_alvo)
    if conta.perfil not in PERFIS:
        raise JaSemAcesso(MENSAGEM_JA_SEM_ACESSO)

    plataforma, alvo = _plataforma(acesso, conta, situacao)
    plataforma.remover_role(acesso.pessoa, alvo)
    conta.perfil = SEM_PERFIL
    conta.areas_extras = []
    sessao.commit()
    return ficha(conta, situacao, acesso.conta.id)


# ------------------------------------------------------------------------------------------ apoio
def _exigir_gestor(acesso: Acesso) -> None:
    if not isinstance(acesso.pessoa, seg.GestorDeAcessos):
        raise seg.AcessoNegado("gestão de acessos negada: só o gestor de acessos")


def _alvo(sessao: Session, acesso: Acesso, id_alvo: str) -> tuple[models.Usuario, Situacao]:
    conta = sessao.get(models.Usuario, id_alvo) if isinstance(id_alvo, str) else None
    if conta is None:
        raise PessoaNaoEncontrada
    if conta.id == acesso.conta.id:
        raise ProprioPerfil(MENSAGEM_PROPRIO_PERFIL)
    return conta, situacao_de(conta)


def _area(slug: str | None) -> seg.Area | None:
    if not slug:
        return None
    try:
        return seg.area_do_slug(slug)
    except ValueError:
        return None


def _plataforma(acesso: Acesso, conta: models.Usuario, situacao: Situacao) -> tuple[seg.Plataforma, seg.Usuario]:
    """Uma `Plataforma` nova para este pedido, com o gestor e a pessoa como estão agora no banco."""
    plataforma = seg.Plataforma(ao_registrar=gravar_evento)
    plataforma.cadastrar(acesso.pessoa)
    area = _area(situacao.area_slug)
    classe = PERFIS.get(conta.perfil)
    try:
        alvo = classe(conta.id, area, id=conta.id) if classe else _SemPerfil(conta.id, area, id=conta.id)
    except ValueError:  # perfil gravado que não combina mais com o cargo: a pessoa já não entra
        alvo = _SemPerfil(conta.id, area, id=conta.id)
    plataforma.cadastrar(alvo)
    return plataforma, alvo
