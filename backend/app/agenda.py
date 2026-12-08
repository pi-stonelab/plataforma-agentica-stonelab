"""A agenda de uma automação: quando é a próxima execução e como a agenda se lê em português. Funções puras.

A hora vale em Brasília (fuso fixo, sem horário de verão desde 2019, como em `app.datas`); a próxima execução sai em UTC,
que é como o banco guarda. Dias úteis são de segunda a sexta, sem conferir feriado.
"""

import re
from datetime import UTC, datetime, time, timedelta

from app.datas import BRASILIA

DIARIA = "diaria"
DIAS_UTEIS = "dias_uteis"
SEMANAL = "semanal"
FREQUENCIAS = (DIARIA, DIAS_UTEIS, SEMANAL)

NOMES_DOS_DIAS = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")  # weekday(): 0 = segunda
DIAS_DO_FIM_DE_SEMANA = (5, 6)
PADRAO_DA_HORA = re.compile(r"([01]\d|2[0-3]):[0-5]\d")

MENSAGEM_FREQUENCIA = "Escolha a frequência: todo dia, dias úteis ou semanal."
MENSAGEM_DIAS = "Escolha ao menos um dia da semana (de segunda a domingo)."
MENSAGEM_HORA = "Informe a hora como HH:MM, por exemplo 09:00."


def validar(frequencia, dias_semana, hora):
    """Devolve `(frequencia, dias_semana, hora)` normalizados, ou levanta ValueError com a mensagem para a pessoa.

    `dias_semana` sai ordenado e sem repetição, e vazio fora da semanal (os outros tipos não usam dia)."""
    if frequencia not in FREQUENCIAS:
        raise ValueError(MENSAGEM_FREQUENCIA)
    if not isinstance(hora, str) or not PADRAO_DA_HORA.fullmatch(hora):
        raise ValueError(MENSAGEM_HORA)
    if frequencia != SEMANAL:
        return frequencia, [], hora
    dias = dias_semana if isinstance(dias_semana, list) else []
    if not dias or any(type(dia) is not int or not 0 <= dia <= 6 for dia in dias):
        raise ValueError(MENSAGEM_DIAS)
    return frequencia, sorted(set(dias)), hora


def proxima_execucao(frequencia, dias_semana, hora, depois_de):
    """O primeiro instante (UTC) estritamente depois de `depois_de` em que a agenda dispara."""
    frequencia, dias, hora = validar(frequencia, dias_semana, hora)
    if depois_de.tzinfo is None:
        depois_de = depois_de.replace(tzinfo=UTC)
    referencia = depois_de.astimezone(BRASILIA)
    permitidos = {DIARIA: range(7), DIAS_UTEIS: range(5), SEMANAL: dias}[frequencia]
    horas, minutos = (int(parte) for parte in hora.split(":"))
    for adiante in range(8):  # em 8 dias qualquer agenda válida dispara
        dia = (referencia + timedelta(days=adiante)).date()
        candidato = datetime.combine(dia, time(horas, minutos), tzinfo=BRASILIA)
        if dia.weekday() in permitidos and candidato > referencia:
            return candidato.astimezone(UTC)
    raise ValueError(MENSAGEM_FREQUENCIA)  # inalcançável com a agenda validada


def texto_da_agenda(frequencia, dias_semana, hora):
    """"Todo dia às 09:00", "Dias úteis às 08:30", "Toda segunda e quinta às 09:00"."""
    frequencia, dias, hora = validar(frequencia, dias_semana, hora)
    if frequencia == DIARIA:
        return f"Todo dia às {hora}"
    if frequencia == DIAS_UTEIS:
        return f"Dias úteis às {hora}"
    nomes = [NOMES_DOS_DIAS[dia] for dia in dias]
    quem = " e ".join([", ".join(nomes[:-1]), nomes[-1]] if len(nomes) > 1 else nomes)
    todo = "Todo" if all(dia in DIAS_DO_FIM_DE_SEMANA for dia in dias) else "Toda"
    return f"{todo} {quem} às {hora}"

