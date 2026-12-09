"""As prévias de automação no banco, cifradas, para esperar a pessoa mesmo depois de um reinício da API.

Só a prévia de automação vai para cá (`ferramentas/confirmacoes.py`); a do chat vale 15 minutos e fica em memória.
O pedido inteiro é cifrado com a mesma chave Fernet das contas externas (`CHAVE_CREDENCIAIS`): o conteúdo da ação é
dado de lojista. Sem a chave o depósito não liga e a prévia fica só em memória, como a do chat.
A linha sai do banco quando a prévia é confirmada, cancelada, descartada ou expira.
"""

import json
import logging

from cryptography.fernet import InvalidToken
from ferramentas import confirmacoes
from sqlalchemy import delete, select

from app import models
from app.config import configuracao
from app.credenciais_banco import Cifra
from app.db import SessaoLocal

logger = logging.getLogger(__name__)


class DepositoNoBanco:
    """O depósito que `confirmacoes.ligar_deposito` espera: `salvar`, `apagar` e `carregar`."""

    def __init__(self, cifra: Cifra):
        self._cifra = cifra

    def salvar(self, dados: dict) -> None:
        cifrado = self._cifra.cifrar(json.dumps(dados, ensure_ascii=False))
        with SessaoLocal() as sessao:
            linha = sessao.get(models.ConfirmacaoPendente, dados["confirmacao_id"])
            if linha is None:
                linha = models.ConfirmacaoPendente(id=dados["confirmacao_id"])
                sessao.add(linha)
            linha.id_usuario = dados["id_usuario"]
            linha.execucao_id = dados["contexto"].get("execucao_id")
            linha.dados_cifrados = cifrado
            sessao.commit()

    def apagar(self, confirmacao_id: str) -> None:
        with SessaoLocal() as sessao:
            sessao.execute(delete(models.ConfirmacaoPendente).where(models.ConfirmacaoPendente.id == confirmacao_id))
            sessao.commit()

    def carregar(self) -> list[dict]:
        with SessaoLocal() as sessao:
            linhas = list(sessao.scalars(select(models.ConfirmacaoPendente).order_by(models.ConfirmacaoPendente.criada_em)))
        guardadas = []
        for linha in linhas:
            try:
                guardadas.append(json.loads(self._cifra.decifrar(linha.dados_cifrados)))
            except (InvalidToken, ValueError):
                # Chave trocada ou linha estragada: fica no banco e fora da fila. Nem o id vai ao log.
                logger.warning("prévia guardada ilegível: ignorada")
        return guardadas


def ligar_ao_processo() -> int:
    """Liga o depósito das prévias de automação se há chave e devolve quantas voltaram à fila. Sem chave: 0, em memória."""
    chave = configuracao.chave_credenciais.get_secret_value().strip() if configuracao.chave_credenciais else ""
    if not chave:
        confirmacoes.ligar_deposito(None)
        logger.warning("CHAVE_CREDENCIAIS nao definida: previas de automacao so em memoria (somem se a API reiniciar)")
        return 0
    return confirmacoes.ligar_deposito(DepositoNoBanco(Cifra(chave.encode())))
