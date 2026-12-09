"""Quem leu conteúdo de terceiros há pouco: a prévia de uma escrita avisa quando foi montada depois disso.

Injeção de prompt por terceiro: um e-mail, uma mensagem ou uma planilha traz uma ordem escondida e o agente monta um
envio com ela. A defesa principal é que nenhuma escrita sai sem a confirmação de quem pediu. Este módulo reforça o
olhar de quem confirma: se o assistente leu texto de fora antes de montar a prévia, o cartão diz isso.

A janela é por pessoa e não por execução: o assistente pode agir num turno sobre o que leu no anterior. Só ficam o
código da pessoa e a hora da última leitura, em memória, como os pedidos de `confirmacoes.py`; nenhum conteúdo.
"""

import threading
import time

JANELA_EM_SEGUNDOS = 30 * 60
LIMITE_DE_PESSOAS = 10_000
AVISO_DE_LEITURA_DE_TERCEIROS = (
    "Antes de montar isto, o assistente leu conteúdo de terceiros (e-mail, mensagem ou documento). "
    "Confira se o texto e o destino são o que você pediu."
)

_ULTIMA_LEITURA = {}  # id_usuario -> instante (monotônico) da última leitura de conteúdo de terceiros
_TRAVA = threading.Lock()


def agora():
    """Relógio da janela. Os testes trocam esta função para o tempo passar."""
    return time.monotonic()


def registrar_leitura(id_usuario):
    """Anota que o assistente de `id_usuario` acabou de ler conteúdo de terceiros."""
    if not id_usuario:
        return
    instante = agora()
    with _TRAVA:
        _ULTIMA_LEITURA.pop(id_usuario, None)  # volta ao fim da ordem de inserção: o mais antigo sai primeiro
        _ULTIMA_LEITURA[id_usuario] = instante
        limite = instante - JANELA_EM_SEGUNDOS
        while _ULTIMA_LEITURA and (
            len(_ULTIMA_LEITURA) > LIMITE_DE_PESSOAS or next(iter(_ULTIMA_LEITURA.values())) <= limite
        ):
            del _ULTIMA_LEITURA[next(iter(_ULTIMA_LEITURA))]


def leu_ha_pouco(id_usuario):
    with _TRAVA:
        instante = _ULTIMA_LEITURA.get(id_usuario)
    return instante is not None and agora() - instante < JANELA_EM_SEGUNDOS


def leu_desde(id_usuario, instante):
    """`id_usuario` leu conteúdo de terceiros depois de `instante` (um valor de `agora()`)? É o que uma execução
    sem ninguém olhando precisa saber: o que ela leu, não o que a pessoa leu antes em outra conversa."""
    with _TRAVA:
        ultima = _ULTIMA_LEITURA.get(id_usuario)
    return ultima is not None and ultima >= instante


def esquecer_tudo():
    """Só para os testes."""
    with _TRAVA:
        _ULTIMA_LEITURA.clear()
