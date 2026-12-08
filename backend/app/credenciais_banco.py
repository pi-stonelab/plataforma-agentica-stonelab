"""As contas externas de cada pessoa no banco, com os segredos cifrados (Fernet).

Três provedores trocam os de memória de `ferramentas/integracoes/` ao subir a API (`ligar_ao_processo`):

- `ProvedorNoBanco` (credenciais): tabela `credenciais_externas`, uma linha por pessoa e serviço. Token de acesso, token
  de renovação, a conta exibida e os dados da integração (cloudid, chat, SMTP) ficam num bloco só, cifrado;
- `PedidosNoBanco` (autorizações em andamento): tabela `pedidos_oauth`, com o `state` guardado só como resumo SHA-256
  e o verificador do PKCE cifrado. Dura 10 minutos; retirar é uma operação só, então o `state` serve uma vez;
- `PreferenciasNoBanco` (forma de envio de e-mail de cada pessoa): tabela `preferencias_de_envio`.

A chave é a `CHAVE_CREDENCIAIS` do .env. Sem ela nada disso liga: as contas ficam em memória e as rotas de conectar
respondem 503 (`ativo()`). Chave que não é uma chave Fernet: a API não sobe, sem dizer o valor.
Perder a chave torna as contas ilegíveis (a pessoa liga de novo); trocá-la exige reconectar todo mundo.
"""

import hashlib
import json
import logging
import secrets
from datetime import UTC

from cryptography.fernet import Fernet, InvalidToken
from ferramentas.integracoes import credenciais, envio_de_email, oauth
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app import models
from app.config import configuracao
from app.db import SessaoLocal

logger = logging.getLogger(__name__)

MENSAGEM_CHAVE_INVALIDA = (
    "CHAVE_CREDENCIAIS inválida. Gere uma com: "
    'python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
)
MENSAGEM_SEM_CHAVE = (
    "A plataforma ainda não está pronta para guardar contas externas: falta definir a CHAVE_CREDENCIAIS no .env."
)
_ESTADO = {"ativo": False}


class Cifra:
    """Cifra e decifra texto com a chave do .env. Nunca mostra a chave nem o que cifra."""

    def __init__(self, chave):
        try:
            self._fernet = Fernet(chave)
        except (ValueError, TypeError):
            raise RuntimeError(MENSAGEM_CHAVE_INVALIDA) from None

    def cifrar(self, texto):
        return self._fernet.encrypt(texto.encode()).decode()

    def decifrar(self, texto):
        """O texto original; bloco que esta chave não abre: `InvalidToken`."""
        return self._fernet.decrypt(texto.encode()).decode()


def _utc(momento):
    """O banco devolve horário sem fuso no SQLite; tudo aqui é UTC."""
    if momento is None:
        return None
    return momento if momento.tzinfo else momento.replace(tzinfo=UTC)


def _resumo(estado):
    return hashlib.sha256(estado.encode()).hexdigest()


class ProvedorNoBanco(credenciais.ProvedorDeCredencial):
    def __init__(self, cifra):
        super().__init__()
        self._cifra = cifra

    def ler(self, id_usuario, servico):
        with SessaoLocal() as sessao:
            linha = sessao.scalar(_da_pessoa(id_usuario, servico))
            if linha is None:
                return None
            try:
                segredos = json.loads(self._cifra.decifrar(linha.segredos))
            except (InvalidToken, ValueError):  # chave trocada ou bloco corrompido: a conta se liga de novo
                logger.warning("credencial ilegivel: servico=%s", servico)
                return None
            return credenciais.Credencial(
                segredos["access_token"],
                _utc(linha.expira_em) or credenciais.SEM_VALIDADE,
                frozenset(linha.escopos),
                segredos.get("refresh_token"),
                segredos.get("conta"),
                segredos.get("extras") or {},
                _utc(linha.criada_em),
            )

    def guardar(self, id_usuario, servico, credencial):
        segredos = self._cifra.cifrar(
            json.dumps(
                {
                    "access_token": credencial.access_token,
                    "refresh_token": credencial.refresh_token,
                    "conta": credencial.conta,
                    "extras": credencial.extras,
                }
            )
        )
        validade = None if credencial.expira_em >= credenciais.SEM_VALIDADE else credencial.expira_em
        for _ in range(2):  # a segunda volta cobre duas gravações da mesma conta ao mesmo tempo
            with SessaoLocal() as sessao:
                linha = sessao.scalar(_da_pessoa(id_usuario, servico))
                if linha is None:
                    linha = models.CredencialExterna(id_usuario=id_usuario, servico=servico)
                    sessao.add(linha)
                linha.escopos = sorted(credencial.escopos)
                linha.expira_em = validade
                linha.segredos = segredos
                try:
                    sessao.commit()
                    return
                except IntegrityError:
                    sessao.rollback()
        raise RuntimeError("não foi possível guardar a credencial")

    def apagar(self, id_usuario, servico):
        with SessaoLocal() as sessao:
            sessao.execute(
                delete(models.CredencialExterna).where(
                    models.CredencialExterna.id_usuario == id_usuario, models.CredencialExterna.servico == servico
                )
            )
            sessao.commit()


def _da_pessoa(id_usuario, servico):
    return select(models.CredencialExterna).where(
        models.CredencialExterna.id_usuario == id_usuario, models.CredencialExterna.servico == servico
    )


class PedidosNoBanco(oauth.ProvedorDePedidos):
    def __init__(self, cifra):
        self._cifra = cifra

    def guardar(self, pedido):
        estado = secrets.token_urlsafe(32)
        with SessaoLocal() as sessao:
            self._apagar_vencidos(sessao)
            self._abrir_espaco(sessao, pedido.id_usuario)
            sessao.add(
                models.PedidoOAuth(
                    estado_resumo=_resumo(estado),
                    id_usuario=pedido.id_usuario,
                    servico=pedido.nome,
                    escopos=sorted(pedido.escopos),
                    verificador=self._cifra.cifrar(pedido.code_verifier) if pedido.code_verifier else "",
                    conta=pedido.conta,
                    criado_em=credenciais.agora(),
                    expira_em=pedido.expira_em,
                )
            )
            sessao.commit()
        return estado

    def retirar(self, estado, nome, id_usuario=None):
        if not isinstance(estado, str) or not estado:
            return None
        condicoes = [
            models.PedidoOAuth.estado_resumo == _resumo(estado),
            models.PedidoOAuth.servico == nome,
            models.PedidoOAuth.expira_em > credenciais.agora(),
        ]
        if id_usuario is not None:
            condicoes.append(models.PedidoOAuth.id_usuario == id_usuario)
        with SessaoLocal() as sessao:
            self._apagar_vencidos(sessao)
            # Um DELETE só devolve a linha para quem o executou: duas tentativas com o mesmo state, uma vence.
            linha = sessao.execute(
                delete(models.PedidoOAuth)
                .where(*condicoes)
                .returning(
                    models.PedidoOAuth.id_usuario,
                    models.PedidoOAuth.escopos,
                    models.PedidoOAuth.verificador,
                    models.PedidoOAuth.conta,
                    models.PedidoOAuth.expira_em,
                )
            ).first()
            sessao.commit()
        if linha is None:
            return None
        verificador = ""
        if linha.verificador:
            try:
                verificador = self._cifra.decifrar(linha.verificador)
            except InvalidToken:
                return None
        return oauth.PedidoPendente(
            linha.id_usuario, nome, frozenset(linha.escopos), verificador, _utc(linha.expira_em), linha.conta
        )

    def limpar(self):
        with SessaoLocal() as sessao:
            sessao.execute(delete(models.PedidoOAuth))
            sessao.commit()

    @staticmethod
    def _apagar_vencidos(sessao):
        sessao.execute(delete(models.PedidoOAuth).where(models.PedidoOAuth.expira_em <= credenciais.agora()))

    @staticmethod
    def _abrir_espaco(sessao, id_usuario):
        """Cada pessoa tem no máximo `LIMITE_POR_PESSOA` pedidos, e a plataforma `LIMITE_GERAL`: o mais antigo cai."""
        for filtro, limite in (
            (models.PedidoOAuth.id_usuario == id_usuario, oauth.LIMITE_POR_PESSOA),
            (None, oauth.LIMITE_GERAL),
        ):
            consulta = select(models.PedidoOAuth.estado_resumo)
            if filtro is not None:
                consulta = consulta.where(filtro)
            antigos = sessao.scalars(consulta.order_by(models.PedidoOAuth.criado_em.desc()).offset(limite - 1)).all()
            if antigos:
                sessao.execute(delete(models.PedidoOAuth).where(models.PedidoOAuth.estado_resumo.in_(antigos)))


class PreferenciasNoBanco(envio_de_email.ProvedorDePreferencia):
    def ler(self, id_usuario):
        with SessaoLocal() as sessao:
            linha = sessao.get(models.PreferenciaDeEnvio, id_usuario)
            return linha.rota if linha else None

    def guardar(self, id_usuario, rota):
        with SessaoLocal() as sessao:
            linha = sessao.get(models.PreferenciaDeEnvio, id_usuario)
            if linha is None:
                sessao.add(models.PreferenciaDeEnvio(id_usuario=id_usuario, rota=rota))
            else:
                linha.rota = rota
            sessao.commit()

    def apagar(self, id_usuario):
        with SessaoLocal() as sessao:
            sessao.execute(delete(models.PreferenciaDeEnvio).where(models.PreferenciaDeEnvio.id_usuario == id_usuario))
            sessao.commit()


def ativo():
    """True se as contas externas estão sendo guardadas no banco (há `CHAVE_CREDENCIAIS`)."""
    return _ESTADO["ativo"]


def ligar_ao_processo():
    """Troca os provedores de memória pelos do banco, se há chave. Sem chave: memória, e `ativo()` é False."""
    chave = configuracao.chave_credenciais.get_secret_value().strip() if configuracao.chave_credenciais else ""
    if not chave:
        _ESTADO["ativo"] = False
        if isinstance(credenciais.provedor(), ProvedorNoBanco):
            credenciais.usar(credenciais.ProvedorEmMemoria())
            oauth.usar_pedidos(oauth.PedidosEmMemoria())
            envio_de_email.usar(envio_de_email.PreferenciaEmMemoria())
        logger.warning("CHAVE_CREDENCIAIS nao definida: contas externas so em memoria e rotas de conectar desligadas")
        return
    cifra = Cifra(chave.encode())
    credenciais.usar(ProvedorNoBanco(cifra))
    oauth.usar_pedidos(PedidosNoBanco(cifra))
    envio_de_email.usar(PreferenciasNoBanco())
    _ESTADO["ativo"] = True
