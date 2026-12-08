"""Do texto livre à sugestão de automação: agenda por regras, agente por palavras em comum e, com o modelo real, o nome e a
instrução reescritos. Nada aqui grava: a pessoa confere a sugestão ("Entendi assim: ...") e confirma em `POST /automacoes`.

A agenda sai sempre de regras (determinístico e auditável). O que a frase não diz vira dedução, e duas deduções ou mais
deixam a confiança baixa.
"""

import json
import logging
import re
import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from seguranca import permissoes as seg

from app import agenda
from app.agentes_do_pedido import AgentesDoPedido
from app.automacoes import (
    AutomacaoInvalida,
    texto_sem_dado_pessoal,
    validar_instrucao,
    validar_nome,
)
from app.registro import gravar_uso

logger = logging.getLogger(__name__)

LIMITE_DA_FRASE = 500
HORA_PADRAO = "09:00"
FREQUENCIA_PADRAO = agenda.DIAS_UTEIS
DIA_PADRAO = 0  # segunda
PALAVRAS_DO_NOME = 6
RESUMO_NO_ENTENDIMENTO = 160
TEMPO_DO_MODELO = 60.0
CONVERSA_DA_INTERPRETACAO = "interpretar"  # `uso_modelo.conversa_id` da chamada que reescreve a frase
CONFIANCA_ALTA = "alta"
CONFIANCA_BAIXA = "baixa"
DEDUCOES_PARA_CONFIANCA_BAIXA = 2

MENSAGEM_FRASE_VAZIA = "Escreva o que você quer automatizar."
MENSAGEM_FRASE_LONGA = f"A frase pode ter até {LIMITE_DA_FRASE} caracteres."
DEDUCAO_HORA = f"Você não disse o horário: usei {HORA_PADRAO}."
DEDUCAO_FREQUENCIA = "Você não disse a frequência: usei dias úteis."
DEDUCAO_MENSAL = "Ainda não há agenda mensal: usei dias úteis."
DEDUCAO_DIA = f"Você não disse o dia da semana: usei {agenda.NOMES_DOS_DIAS[DIA_PADRAO]}."
DEDUCAO_SEM_AGENTE = "Não achei um agente que combine com o pedido: usei o agente geral."
DEDUCAO_EMPATE = "Mais de um agente combina com o pedido: usei o agente geral."
DEDUCAO_SEM_AGENTE_DISPONIVEL = "Você não tem agente para executar: escolha um no formulário."

SISTEMA_DO_MODELO = (
    "Você ajuda a configurar uma automação em uma plataforma de agentes. Receba o pedido da pessoa e responda só com um "
    'objeto JSON de duas chaves. "nome": até seis palavras, sem horário nem frequência. "instrucao": o pedido reescrito '
    "como uma ordem clara ao agente, sem horário nem frequência, sem dados pessoais e mantendo códigos de lojista como "
    "M00001. Não escreva mais nada."
)

NOMES_DOS_DIAS_SEM_ACENTO = ("segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo")
# "segunda via", "quarta parte" e semelhantes não são o dia da semana.
DIA = r"(segunda|terca|quarta|quinta|sexta|sabado|domingo)s?(?:[- ]feiras?)?(?!\s+(?:via|vez|parte|chance|tentativa|etapa|fase|opcao|linha|coluna))"
PADRAO_INTERVALO = re.compile(rf"\b(?:de\s+)?{DIA}\s+(?:a|ate)\s+{DIA}\b")
PADRAO_LISTA_DE_DIAS = re.compile(
    rf"\b(?:(?:toda|todas|todo|todos)\s+(?:as\s+|os\s+)?|(?:as|nas|na|aos|nos)\s+)?{DIA}(?:\s*(?:,|e)\s*{DIA})*\b"
)
PADRAO_DIA = re.compile(DIA)
PADRAO_DIAS_UTEIS = re.compile(r"\b(?:todos?\s+(?:os\s+)?)?dias?\s+uteis\b")
PADRAO_DIARIA = re.compile(r"\b(?:todo\s+dia|todos\s+os\s+dias|cada\s+dia|diariamente|diaria|diario)\b")
PADRAO_SEMANAL = re.compile(r"\b(?:semanalmente|semanal|toda\s+semana|todas\s+as\s+semanas)\b")
PADRAO_MENSAL = re.compile(r"\b(?:mensalmente|mensal|todo\s+mes|todos\s+os\s+meses)\b")
PERIODO = r"(?:\s+d[aeo]s?\s+(?P<periodo>manha|tarde|noite|madrugada)\b)?"
ANTES_DA_HORA = r"\b(?:(?:as|das)\s+)?"
PADROES_DA_HORA = (
    re.compile(rf"{ANTES_DA_HORA}(?P<horas>[01]?\d|2[0-3]):(?P<minutos>[0-5]\d){PERIODO}"),
    re.compile(rf"{ANTES_DA_HORA}(?P<horas>[01]?\d|2[0-3])\s*h(?:oras?)?(?:\s*(?P<minutos>[0-5]\d))?\b{PERIODO}"),
    re.compile(
        rf"\bas\s+(?P<horas>[01]?\d|2[0-3])(?=\s*(?:d[aeo]\s+(?:manha|tarde|noite|madrugada)\b|[,.;!?]|$)){PERIODO}"
    ),
)
PADRAO_MEIO_DIA = re.compile(r"\bmeio[- ]dia\b")
PADRAO_MEIA_NOITE = re.compile(r"\bmeia[- ]noite\b")
PALAVRAS_DE_PRAZO = frozenset({"prazo", "ate", "ultimas", "ultimos", "proximas", "proximos", "cada", "dentro"})
LIGACOES_DO_PRAZO = frozenset({"de", "em", "nas", "nos"})  # "prazo de 48h", "em 2h"
PALAVRAS_FRACAS_DO_FIM = frozenset({"para", "de", "da", "do", "das", "dos", "em", "o", "a", "os", "as", "com", "e", "que", "no", "na"})
PALAVRAS_QUE_NAO_DISTINGUEM = frozenset(
    (
        "para", "como", "esse", "essa", "este", "esta", "isso", "pelo", "pela", "com", "sem", "uma", "uns", "que",
        "dos", "das", "nos", "nas", "mais", "menos", "quando", "onde", "ainda", "voce", "seus", "suas", "agente",
        "avise", "fazer", "faca", "todo", "toda", "todos", "todas", "dias", "uteis", "semana", "horas", "manha",
        "tarde", "noite", "madrugada", "diariamente", "semanalmente",
    )
) | frozenset(NOMES_DOS_DIAS_SEM_ACENTO)
TAMANHO_DO_RADICAL = 5


@dataclass(frozen=True)
class Candidato:
    """Um agente que a pessoa pode executar, com o que serve para casar com a frase."""

    id: str
    nome: str
    objetivo: str


def candidatos_executaveis(agentes: AgentesDoPedido) -> tuple[list[Candidato], str | None]:
    """Os agentes ativos que a pessoa executa e o id do agente geral: de onde sai o agente de uma automação."""
    candidatos = [
        Candidato(linha.id, linha.nome, linha.objetivo or "")
        for linha in agentes.linhas
        if linha.ativo and agentes.pode(seg.Acao.EXECUTAR, linha.id)
    ]
    id_do_geral = next((linha.id for linha in agentes.linhas if linha.dono_id == seg.DONO_PLATAFORMA), None)
    return candidatos, id_do_geral


def agente_para_o_texto(texto: str, candidatos: list[Candidato], id_do_geral: str | None) -> Candidato | None:
    """O agente que mais combina com o texto, pelas regras de `interpretar`; o geral no empate ou sem palavra em comum.
    `None` sem candidato."""
    normal = _sem_acento(unicodedata.normalize("NFC", texto)).lower()
    return _escolher_agente(normal, candidatos, id_do_geral)[0]


def validar_frase(frase: str) -> str:
    return texto_sem_dado_pessoal(frase, LIMITE_DA_FRASE, MENSAGEM_FRASE_VAZIA, MENSAGEM_FRASE_LONGA)


def interpretar(
    frase: str,
    candidatos: list[Candidato],
    id_do_geral: str | None,
    reescrever: Callable[[str], tuple[str, str] | None] | None = None,
) -> dict:
    """A sugestão para a frase (já validada por `validar_frase`), no formato da §7 do plano de automações.

    `reescrever(frase_limpa)` devolve `(nome, instrucao)` ou None; sem ela (modo mock) ou se ela falhar, o nome vem das
    primeiras palavras e a instrução é a frase sem a parte da agenda."""
    base = unicodedata.normalize("NFC", frase)
    normal = _sem_acento(base).lower()
    deducoes: list[str] = []
    trechos: list[tuple[int, int]] = []

    frequencia, dias, hora = _agenda_da_frase(normal, deducoes, trechos)
    agente, deducao_do_agente = _escolher_agente(normal, candidatos, id_do_geral)
    if deducao_do_agente:
        deducoes.append(deducao_do_agente)

    limpa = _sem_os_trechos(base, trechos, normal)
    sugestao_do_texto = reescrever(limpa) if reescrever is not None else None
    nome, instrucao = sugestao_do_texto or (nome_da(limpa), limpa)

    texto_da_agenda = agenda.texto_da_agenda(frequencia, dias, hora)
    resumo = instrucao if len(instrucao) <= RESUMO_NO_ENTENDIMENTO else instrucao[:RESUMO_NO_ENTENDIMENTO].rstrip() + "…"
    quem = f"o {agente.nome}" if agente else "o agente"
    return {
        "sugestao": {
            "nome": nome,
            "agente_id": agente.id if agente else None,
            "instrucao": instrucao,
            "frequencia": frequencia,
            "dias_semana": dias,
            "hora": hora,
        },
        "entendimento": f"Entendi assim: {texto_da_agenda[0].lower()}{texto_da_agenda[1:]}, {quem} vai fazer o seguinte: {resumo}",
        "deducoes": deducoes,
        "confianca": CONFIANCA_BAIXA if len(deducoes) >= DEDUCOES_PARA_CONFIANCA_BAIXA else CONFIANCA_ALTA,
    }


def interpretar_agenda(quando: str) -> tuple[str, list[int], str, list[str]]:
    """Só a agenda de um texto, para quem já separou o "quando" do resto (a ferramenta `criar_automacao`).

    Devolve `(frequencia, dias_semana, hora, deducoes)`, pelas mesmas regras de `interpretar`. Sem modelo."""
    normal = _sem_acento(unicodedata.normalize("NFC", quando)).lower()
    deducoes: list[str] = []
    frequencia, dias, hora = _agenda_da_frase(normal, deducoes, [])
    return frequencia, dias, hora, deducoes


def reescrever_com_modelo(llm, usuario_id: str) -> Callable[[str], tuple[str, str] | None]:
    """A função que o `interpretar` usa com o modelo real: uma chamada com prazo de 60 s, o uso gravado em `uso_modelo`.
    Qualquer falha (modelo fora, resposta sem JSON, texto com dado pessoal) devolve None e a sugestão sai das regras."""

    def reescrever(frase_limpa: str) -> tuple[str, str] | None:
        try:
            resposta = llm.gerar(f"Pedido: {frase_limpa}", sistema=SISTEMA_DO_MODELO, tempo_limite=TEMPO_DO_MODELO)
            gravar_uso(
                resposta,
                usuario_id=usuario_id,
                conversa_id=CONVERSA_DA_INTERPRETACAO,
                execucao_id=uuid.uuid4().hex,
            )
            return _nome_e_instrucao(resposta.texto)
        except Exception as erro:  # noqa: BLE001
            logger.warning("interpretação sem o modelo: tipo=%s", type(erro).__name__)
            return None

    return reescrever


def _nome_e_instrucao(texto: str) -> tuple[str, str] | None:
    achado = re.search(r"\{.*\}", texto, flags=re.DOTALL)
    if achado is None:
        return None
    try:
        dados = json.loads(achado.group())
        return validar_nome(dados["nome"]), validar_instrucao(dados["instrucao"])
    except (ValueError, KeyError, TypeError, AttributeError, AutomacaoInvalida):
        return None


# ---------------------------------------------------------------- agenda por regras
def _agenda_da_frase(normal: str, deducoes: list[str], trechos: list[tuple[int, int]]) -> tuple[str, list[int], str]:
    frequencia, dias = _frequencia_e_dias(normal, deducoes, trechos)
    hora = _hora_da_frase(normal, trechos)
    if hora is None:
        deducoes.append(DEDUCAO_HORA)
        hora = HORA_PADRAO
    return frequencia, dias, hora


def _frequencia_e_dias(normal: str, deducoes: list[str], trechos: list[tuple[int, int]]) -> tuple[str, list[int]]:
    intervalo = PADRAO_INTERVALO.search(normal)
    if intervalo:
        trechos.append(intervalo.span())
        inicio, fim = (NOMES_DOS_DIAS_SEM_ACENTO.index(dia) for dia in intervalo.groups())
        dias = [(inicio + passo) % 7 for passo in range((fim - inicio) % 7 + 1)]
        return _uteis_ou_semanal(dias)
    uteis = PADRAO_DIAS_UTEIS.search(normal)
    if uteis:
        trechos.append(uteis.span())
        diaria = PADRAO_DIARIA.search(normal)  # "todo dia, nos dias úteis": o "todo dia" também sai da frase
        if diaria:
            trechos.append(diaria.span())
        return agenda.DIAS_UTEIS, []
    dias = set()
    for lista in PADRAO_LISTA_DE_DIAS.finditer(normal):
        trechos.append(lista.span())
        dias.update(NOMES_DOS_DIAS_SEM_ACENTO.index(dia) for dia in PADRAO_DIA.findall(lista.group()))
    if dias:
        return _uteis_ou_semanal(sorted(dias))
    diaria = PADRAO_DIARIA.search(normal)
    if diaria:
        trechos.append(diaria.span())
        return agenda.DIARIA, []
    semanal = PADRAO_SEMANAL.search(normal)
    if semanal:
        trechos.append(semanal.span())
        deducoes.append(DEDUCAO_DIA)
        return agenda.SEMANAL, [DIA_PADRAO]
    mensal = PADRAO_MENSAL.search(normal)
    if mensal:
        trechos.append(mensal.span())
        deducoes.append(DEDUCAO_MENSAL)
    else:
        deducoes.append(DEDUCAO_FREQUENCIA)
    return FREQUENCIA_PADRAO, []


def _uteis_ou_semanal(dias: list[int]) -> tuple[str, list[int]]:
    if dias == [0, 1, 2, 3, 4]:
        return agenda.DIAS_UTEIS, []
    return agenda.SEMANAL, sorted(set(dias))


def _hora_da_frase(normal: str, trechos: list[tuple[int, int]]) -> str | None:
    for padrao in PADROES_DA_HORA:
        for achado in padrao.finditer(normal):
            if _parece_prazo(normal, achado):
                continue
            trechos.append(achado.span())
            dados = achado.groupdict()
            return _hora(int(dados["horas"]), int(dados.get("minutos") or 0), dados["periodo"])
    for padrao, horas in ((PADRAO_MEIO_DIA, 12), (PADRAO_MEIA_NOITE, 0)):
        achado = padrao.search(normal)
        if achado:
            trechos.append(achado.span())
            return _hora(horas, 0, None)
    return None


def _parece_prazo(normal: str, achado: re.Match) -> bool:
    """"Prazo de 48h" e "nas últimas 24h" não marcam o horário da automação. "Perto do prazo às 8h" marca: com o "às" na
    frente, só o "até às 8h" é prazo."""
    antes = normal[: achado.start()].split()
    if not antes:
        return False
    if achado.group().startswith(("as ", "das ")):
        return antes[-1] == "ate"
    return antes[-1] in PALAVRAS_DE_PRAZO or (
        len(antes) > 1 and antes[-1] in LIGACOES_DO_PRAZO and antes[-2] in PALAVRAS_DE_PRAZO
    )


def _hora(horas: int, minutos: int, periodo: str | None) -> str:
    if periodo in ("tarde", "noite") and horas < 12:
        horas += 12
    return f"{horas:02d}:{minutos:02d}"


# ---------------------------------------------------------------- agente por palavras em comum
def _escolher_agente(normal: str, candidatos: list[Candidato], id_do_geral: str | None) -> tuple[Candidato | None, str | None]:
    if not candidatos:
        return None, DEDUCAO_SEM_AGENTE_DISPONIVEL
    palavras = _radicais(normal)
    pontos = [(len(palavras & _radicais(_sem_acento(f"{c.nome} {c.objetivo}").lower())), c) for c in candidatos]
    melhor = max(ponto for ponto, _ in pontos)
    vencedores = [candidato for ponto, candidato in pontos if ponto == melhor]
    if melhor > 0 and len(vencedores) == 1:
        return vencedores[0], None
    geral = next((c for c in candidatos if c.id == id_do_geral), None)
    if geral is None:  # sem agente geral à vista: o primeiro da lista, que a pessoa confere no formulário
        geral = candidatos[0]
    return geral, DEDUCAO_EMPATE if melhor > 0 else DEDUCAO_SEM_AGENTE


def _radicais(normal: str) -> frozenset[str]:
    palavras = re.findall(r"[a-z0-9]{4,}", normal)
    return frozenset(palavra[:TAMANHO_DO_RADICAL] for palavra in palavras if palavra not in PALAVRAS_QUE_NAO_DISTINGUEM)


# ---------------------------------------------------------------- nome e instrução sem o modelo
def _sem_acento(texto: str) -> str:
    return "".join(letra for letra in unicodedata.normalize("NFD", texto) if unicodedata.category(letra) != "Mn")


def _sem_os_trechos(base: str, trechos: list[tuple[int, int]], normal: str) -> str:
    """A frase sem a parte da agenda, com os espaços arrumados. Os trechos foram achados no texto sem acento, que tem o
    mesmo tamanho do original (letra com acento vira uma letra só)."""
    if len(normal) != len(base):
        trechos = []
    pedacos, posicao = [], 0
    for inicio, fim in sorted(trechos):
        if inicio < posicao:
            continue
        pedacos.append(base[posicao:inicio])
        posicao = fim
    pedacos.append(base[posicao:])
    limpa = re.sub(r"\s+([,;.:!?])", r"\1", re.sub(r"\s+", " ", " ".join(pedacos))).strip(" ,;.:-")
    if len(limpa) < 3:  # a frase era só a agenda: sobra o texto inteiro, que a pessoa corrige
        limpa = re.sub(r"\s+", " ", base).strip()
    return limpa[:1].upper() + limpa[1:]


def nome_da(limpa: str) -> str:
    palavras = limpa.split()[:PALAVRAS_DO_NOME]
    while len(palavras) > 1 and palavras[-1].strip(",;.:-").lower() in PALAVRAS_FRACAS_DO_FIM:
        palavras.pop()
    return " ".join(palavras).strip(" ,;.:-")
