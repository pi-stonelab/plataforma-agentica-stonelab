"""Teto de e-mails por pessoa: o que um assistente enganado ou errado consegue mandar antes de alguém notar.

Cada envio já pede a confirmação de quem pediu. O teto cobre o que a confirmação não cobre: a pessoa que confirma sem
ler, ou um texto de terceiros que leva o assistente a montar prévia atrás de prévia. Valem duas janelas por pessoa:
`POR_JANELA` e-mails em `JANELA_EM_SEGUNDOS` e `POR_DIA` em 24 horas.

Só ficam o código da pessoa e a hora de cada envio, em memória (como `leitura_de_terceiros.py`): nenhum endereço nem
texto. O teto vale por processo e zera quando a plataforma reinicia.
"""

import threading
import time
from collections import deque
from contextlib import contextmanager

from ferramentas.base import EfeitoIncerto, ErroFerramenta

POR_JANELA = 5
JANELA_EM_SEGUNDOS = 10 * 60
POR_DIA = 20
DIA_EM_SEGUNDOS = 24 * 60 * 60
LIMITE_DE_PESSOAS = 10_000
MENSAGEM_NA_JANELA = (
    f"Você já enviou {POR_JANELA} e-mails nos últimos {JANELA_EM_SEGUNDOS // 60} minutos, o máximo por vez. "
    "Espere alguns minutos e peça de novo. Nada foi enviado."
)
MENSAGEM_NO_DIA = f"Você chegou ao máximo de {POR_DIA} e-mails por dia. Tente de novo amanhã. Nada foi enviado."

_ENVIOS = {}  # id_usuario -> instantes (monotônicos) dos envios das últimas 24 horas, do mais antigo ao mais novo
_TRAVA = threading.Lock()


def agora():
    """Relógio dos envios. Os testes trocam esta função para o tempo passar."""
    return time.monotonic()


def _recentes(id_usuario, instante):
    """Os envios da pessoa dentro das 24 horas, já sem os que passaram (a lista é apagada se ficar vazia)."""
    fila = _ENVIOS.get(id_usuario)
    if fila is None:
        return deque()
    while fila and fila[0] <= instante - DIA_EM_SEGUNDOS:
        fila.popleft()
    if not fila:
        del _ENVIOS[id_usuario]
    return fila


def _conferir(fila, instante):
    if len(fila) >= POR_DIA:
        raise ErroFerramenta("parametro_invalido", MENSAGEM_NO_DIA)
    if sum(1 for envio in fila if envio > instante - JANELA_EM_SEGUNDOS) >= POR_JANELA:
        raise ErroFerramenta("parametro_invalido", MENSAGEM_NA_JANELA)


def exigir(id_usuario):
    """Recusa a prévia de quem já está no teto, para a pessoa não revisar um e-mail que não sairia. Não conta nada."""
    instante = agora()
    with _TRAVA:
        _conferir(_recentes(id_usuario, instante), instante)


@contextmanager
def reservar(id_usuario):
    """Conta um envio antes de ele sair (duas confirmações ao mesmo tempo não passam juntas do teto).

    Se o envio falhar com a certeza de que nada saiu, a reserva é devolvida. Se pode ter saído (`EfeitoIncerto`), fica."""
    instante = agora()
    with _TRAVA:
        fila = _recentes(id_usuario, instante)
        _conferir(fila, instante)
        _ENVIOS.pop(id_usuario, None)  # volta ao fim da ordem de inserção: quem enviou há mais tempo sai primeiro
        fila.append(instante)
        _ENVIOS[id_usuario] = fila
        while len(_ENVIOS) > LIMITE_DE_PESSOAS:
            del _ENVIOS[next(iter(_ENVIOS))]
    try:
        yield
    except EfeitoIncerto:
        raise
    except BaseException:
        _devolver(id_usuario, instante)
        raise


def _devolver(id_usuario, instante):
    with _TRAVA:
        fila = _ENVIOS.get(id_usuario)
        if fila is not None and instante in fila:
            fila.remove(instante)
            if not fila:
                del _ENVIOS[id_usuario]


def esquecer_tudo():
    """Só para os testes."""
    with _TRAVA:
        _ENVIOS.clear()
