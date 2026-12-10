"""A agenda de uma automação: quando é a próxima execução e como a agenda se lê em português. Funções puras.

A hora vale em Brasília (fuso fixo, sem horário de verão desde 2019, como em `app.datas`); a próxima execução sai em UTC,
que é como o banco guarda. Dias úteis são de segunda a sexta, sem conferir feriado.

A agenda `uma_vez` roda uma só vez, no dia (`data`) e na hora marcados, e depois a automação se encerra.
"""

import re
from datetime import UTC, date, datetime, time, timedelta

from app.datas import BRASILIA

DIARIA = "diaria"
DIAS_UTEIS = "dias_uteis"
SEMANAL = "semanal"
UMA_VEZ = "uma_vez"
FREQUENCIAS = (DIARIA, DIAS_UTEIS, SEMANAL, UMA_VEZ)
ANTECEDENCIA_MINIMA = timedelta(minutes=1)  # a execução única marcada para menos que isso à frente é recusada

NOMES_DOS_DIAS = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")  # weekday(): 0 = segunda
DIAS_DO_FIM_DE_SEMANA = (5, 6)
PADRAO_DA_HORA = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
PADRAO_DA_DATA = re.compile(r"\d{4}-\d{2}-\d{2}")

MENSAGEM_FREQUENCIA = "Escolha a frequência: todo dia, dias úteis, semanal ou uma vez."
MENSAGEM_DIAS = "Escolha ao menos um dia da semana (de segunda a domingo)."
MENSAGEM_HORA = "Informe a hora como HH:MM, por exemplo 09:00."
MENSAGEM_DATA = "Informe o dia como AAAA-MM-DD, por exemplo 2026-12-15."
_MINUTOS_DE_ANTECEDENCIA = int(ANTECEDENCIA_MINIMA.total_seconds() // 60)
MENSAGEM_HORARIO_PASSADO = (
    f"Esse horário já passou ou está a menos de {_MINUTOS_DE_ANTECEDENCIA} {'minuto' if _MINUTOS_DE_ANTECEDENCIA == 1 else 'minutos'}. "
    "Escolha um horário mais à frente."
)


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


def validar_data(frequencia, data) -> date | None:
    """O dia de uma agenda `uma_vez` (texto AAAA-MM-DD ou `date`), ou None nas outras, que não usam dia certo.

    Levanta ValueError com a mensagem para a pessoa se faltar ou não for uma data de verdade."""
    if frequencia != UMA_VEZ:
        return None
    if isinstance(data, date) and not isinstance(data, datetime):
        return data
    if not isinstance(data, str) or not PADRAO_DA_DATA.fullmatch(data):
        raise ValueError(MENSAGEM_DATA)
    try:
        return date.fromisoformat(data)
    except ValueError:
        raise ValueError(MENSAGEM_DATA) from None


def instante_da_data(data: date, hora: str) -> datetime:
    """O instante (UTC) de `data` às `hora` em Brasília."""
    horas, minutos = (int(parte) for parte in hora.split(":"))
    return datetime.combine(data, time(horas, minutos), tzinfo=BRASILIA).astimezone(UTC)


def exigir_adiante(instante: datetime, agora: datetime) -> None:
    """ValueError se o instante já passou ou está a menos de `ANTECEDENCIA_MINIMA` de `agora`."""
    if instante < agora + ANTECEDENCIA_MINIMA:
        raise ValueError(MENSAGEM_HORARIO_PASSADO)


def hoje_em_brasilia(agora: datetime | None = None) -> date:
    return (agora or datetime.now(UTC)).astimezone(BRASILIA).date()


def proxima_execucao(frequencia, dias_semana, hora, depois_de, data=None):
    """O primeiro instante (UTC) estritamente depois de `depois_de` em que a agenda dispara.

    Na agenda `uma_vez` é o próprio instante marcado, mesmo que já tenha passado: quem cria ou edita confere com
    `exigir_adiante`, e o agendador só o reserva uma vez."""
    frequencia, dias, hora = validar(frequencia, dias_semana, hora)
    if frequencia == UMA_VEZ:
        return instante_da_data(validar_data(frequencia, data), hora)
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


def texto_da_agenda(frequencia, dias_semana, hora, data=None, hoje=None):
    """"Todo dia às 09:00", "Dias úteis às 08:30", "Toda segunda e quinta às 09:00", "Amanhã, 09/12 às 09:00".

    Na agenda `uma_vez`, `hoje` (se vier) troca o dia por "Hoje" ou "Amanhã"; sem ele, "Uma vez, em 09/12/2026 às 09:00"."""
    frequencia, dias, hora = validar(frequencia, dias_semana, hora)
    if frequencia == UMA_VEZ:
        dia = validar_data(frequencia, data)
        if hoje is not None and dia in (hoje, hoje + timedelta(days=1)):
            return f"{'Hoje' if dia == hoje else 'Amanhã'}, {dia:%d/%m} às {hora}"
        return f"Uma vez, em {dia:%d/%m/%Y} às {hora}"
    if frequencia == DIARIA:
        return f"Todo dia às {hora}"
    if frequencia == DIAS_UTEIS:
        return f"Dias úteis às {hora}"
    nomes = [NOMES_DOS_DIAS[dia] for dia in dias]
    quem = " e ".join([", ".join(nomes[:-1]), nomes[-1]] if len(nomes) > 1 else nomes)
    todo = "Todo" if all(dia in DIAS_DO_FIM_DE_SEMANA for dia in dias) else "Toda"
    return f"{todo} {quem} às {hora}"

