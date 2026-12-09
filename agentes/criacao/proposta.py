"""A proposta de um agente a partir da descrição da pessoa: nome, objetivo, roteiro e ferramentas.

Este módulo não chama o modelo nem o banco. `pedido_ao_modelo` monta o pedido e `ler_resposta` confere a resposta;
sem modelo (demonstração ou falha), `por_regras` escolhe as ferramentas pelas palavras que a descrição tem em comum
com o catálogo. Quem chama decide o caminho e confere de novo o texto (dado pessoal) e as ferramentas liberadas.

As `fichas` são as do catálogo para a pessoa (`ferramentas.catalogo.listar_fichas`): só as que ela usa agora entram.
"""

import json
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from ferramentas.automacoes_da_plataforma import FERRAMENTA_CRIAR_AUTOMACAO

FERRAMENTA_QUE_FALTA = "solicitar_ferramenta_ausente"
# Estas duas a plataforma dá a todo agente: não entram na escolha de ninguém.
DA_PLATAFORMA = frozenset({FERRAMENTA_CRIAR_AUTOMACAO, FERRAMENTA_QUE_FALTA})

LIMITE_DA_DESCRICAO = 2000
LIMITE_DO_NOME = 80
LIMITE_DO_OBJETIVO = 300
LIMITE_DAS_INSTRUCOES = 2000
LIMITE_DO_AJUSTE = 500
LIMITE_DA_RESPOSTA = 400  # o que a plataforma diz depois de um ajuste
MENSAGENS_GUARDADAS = 20  # a conversa de ajustes de um rascunho
MENSAGENS_ENVIADAS_AO_MODELO = 6  # as mais recentes entram no pedido, para "não, o outro" fazer sentido
MAXIMO_DE_FERRAMENTAS = 6
MAXIMO_DE_PERGUNTAS = 2
MAXIMO_DE_REMOVIDAS = 3

RADICAL = 5  # as primeiras letras: "faturas" e "fatura" combinam
MINIMO_DE_PONTOS = 2.5
PROPORCAO_DO_MELHOR = 0.45
TEXTO_DAS_PALAVRAS_VAZIAS = (
    "para pela pelo pelos pelas como sobre entre ainda todo toda todos todas quero preciso precisa queria "
    "gostaria agente cada vez quando onde qual quais essa esse isso desse dessa aqui depois antes porque "
    "muito mais menos tambem fazer feito mesmo seja sejam esta estao sendo foram ficar tenho temos tinha "
    "dele dela deles delas pedidos pedido saber ligar ultimas ultimos recentes monte montar ajudar ajuda "
    "consultar consulta listar lista resumir resumo calcular calcula registrar registra enviar envia "
    "buscar busca mostrar mostra preparar prepara conferir confere criar cria devolve procura diz dizer"
)
PALAVRAS_VAZIAS = frozenset(TEXTO_DAS_PALAVRAS_VAZIAS.split())
RADICAIS_VAZIOS = frozenset(palavra[:RADICAL] for palavra in PALAVRAS_VAZIAS)
NOMES_DAS_AREAS = {
    "atendimento": "Assistente de Atendimento",
    "financeiro": "Assistente Financeiro",
    "dados_e_indicadores": "Assistente de Indicadores",
    "consultas_publicas": "Assistente de Consultas",
    "comunicacao": "Assistente de Comunicação",
    "documentos_e_agenda": "Assistente de Documentos",
    "chamados_internos": "Assistente de Chamados Internos",
}
PASSO_NUMERADO = re.compile(r"^\s*(\d+)\.\s*(.*)$")
# O nome acaba na aspa, na pontuação ou onde começa outro pedido ("... Balcão e tire a consulta de chamados").
PADRAO_RENOMEAR = re.compile(
    r"(?:chame|chamar|renomeie|renomear|nome)\s*(?:o agente\s*)?(?:de|para|como|:)\s*[\"“']?"
    r"([^\"”'\n.,]{3,60}?)(?=\s+e\s+(?:tire|retire|remova|adicione|inclua|coloque|use|mude|deixe)\b|[\"”'.,\n]|$)",
    re.IGNORECASE,
)
PADRAO_TIRAR = re.compile(r"\b(?:remov\w+|tir(?:e|ar)|exclu\w+|retir\w+|nao precisa\w*)\b")
PADRAO_PUXAR = re.compile(r"\b(?:adicion\w+|inclu\w+|acrescent\w+|coloc\w+|use|usar|tambem)\b")
# Reclamação sem direção ("ficou ruim", "não gostei"): não dá para saber o que mudar, então a plataforma pergunta.
PADRAO_RECLAMACAO = re.compile(r"\b(?:ruim|pessim\w*|horriv\w*|odiei|tosc\w*|merda|nao gostei|nada a ver|nao ficou bom)\b")
PERGUNTA_DO_AJUSTE_VAGO = "O que você quer melhorar? Posso deixar o roteiro mais curto, mudar o jeito de falar ou trocar as ferramentas."
INSTRUCAO_DA_RESPOSTA = (
    'Inclua no JSON o campo "resposta": uma ou duas frases simples para a pessoa, dizendo o que mudou. '
    'Se o pedido for só uma reclamação, ou vago demais para saber o que mudar (como "ficou ruim"), devolva a proposta '
    'igual e use "resposta" para perguntar o que melhorar, com até 3 caminhos curtos (roteiro mais curto, outro jeito '
    "de falar, outras ferramentas). Não repita palavrão."
)

MENSAGEM_COM_FERRAMENTAS = "Montei uma proposta a partir da sua descrição. Revise o roteiro, ajuste o que quiser e teste antes de criar."
MENSAGEM_SEM_FERRAMENTAS = (
    "Não achei no catálogo uma ferramenta que combine com a descrição. Escolha as ferramentas que o agente "
    "deve usar ou deixe que ele peça a que faltar."
)
MENSAGEM_COM_REMOVIDAS = " Algumas ferramentas que combinam não estão liberadas para você; veja o aviso abaixo."
MENSAGEM_COM_PERGUNTAS = " Responda às perguntas para eu acertar a proposta."

SISTEMA_DA_PROPOSTA = """Você ajuda funcionários da Stone a montar um agente de IA a partir de uma descrição em linguagem comum. Responda SOMENTE com um objeto JSON, sem texto antes nem depois, neste formato:
{"nome": "...", "objetivo": "...", "instrucoes": "1. ...\\n2. ...", "ferramentas": ["nome_da_ferramenta"], "por_que": {"nome_da_ferramenta": "..."}, "perguntas": []}

Regras:
- "nome": até 5 palavras, em português. "objetivo": uma frase.
- "instrucoes": o roteiro de trabalho do agente, de 3 a 7 passos numerados, em linguagem comum, no imperativo, escritos para o próprio agente. Diga quando perguntar o que faltar (como o código do lojista) e como responder. Nunca escreva CPF, e-mail, telefone nem número de conta.
- "ferramentas": escolha só entre as da lista abaixo, as que o agente precisa de verdade (de 1 a 6). Nunca invente um nome.
- "por_que": uma frase curta para cada ferramenta escolhida.
- "perguntas": só se faltar algo que muda a escolha, no máximo 2, cada uma {"id": "...", "texto": "...", "multipla": false, "opcoes": [{"valor": "...", "rotulo": "..."}]}. Se a descrição basta, deixe a lista vazia."""


@dataclass(frozen=True)
class Proposta:
    nome: str
    objetivo: str
    instrucoes: str
    ferramentas: tuple[str, ...]
    por_que: dict[str, str]
    removidas: tuple[str, ...] = ()  # combinam com a descrição, mas a pessoa não pode usar agora
    perguntas: tuple[dict, ...] = ()
    mensagem: str | None = None
    resposta: str = ""  # a frase do modelo depois de um ajuste: o que mudou, ou o que ele quer saber


@dataclass(frozen=True)
class Pontuacao:
    ficha: dict
    pontos: float
    palavras: tuple[str, ...]  # as palavras do texto que combinaram com a ferramenta


def pode_entrar(ficha: dict) -> bool:
    """A pessoa usa a ferramenta agora (liberada, ativa, integração ligada) e ela não é da plataforma."""
    return bool(ficha["liberada"]) and ficha["nome"] not in DA_PLATAFORMA


# ---------------------------------------------------------------- pelo modelo
def pedido_ao_modelo(
    descricao: str,
    fichas: list[dict],
    respostas: tuple[str, ...] = (),
    ficha_atual: dict | None = None,
    ajuste: str | None = None,
    conversa: tuple[tuple[str, str], ...] = (),
) -> tuple[str, str]:
    """`(prompt_de_sistema, prompt)`. Com `ficha_atual` e `ajuste`, o modelo devolve a proposta inteira já ajustada."""
    catalogo = "\n".join(f"- {ficha['nome']}: {ficha['descricao']}" for ficha in fichas if pode_entrar(ficha))
    partes = [f"Ferramentas disponíveis:\n{catalogo}", f"Descrição da pessoa:\n{descricao}"]
    if respostas:
        partes.append("Respostas da pessoa às suas perguntas:\n" + "\n".join(f"- {resposta}" for resposta in respostas))
    if ficha_atual is not None:
        if conversa:
            linhas = (f"- {'Pessoa' if autor == 'pessoa' else 'Você'}: {texto}" for autor, texto in conversa)
            partes.append("Conversa até aqui sobre esta proposta:\n" + "\n".join(linhas))
        partes.append("Proposta atual (JSON):\n" + json.dumps(ficha_atual, ensure_ascii=False))
        partes.append(
            f"Ajuste pedido pela pessoa:\n{ajuste}\nDevolva a proposta inteira, já com o ajuste. "
            f"Mude só o que o ajuste pede. {INSTRUCAO_DA_RESPOSTA}"
        )
    return SISTEMA_DA_PROPOSTA, "\n\n".join(partes)


def ler_resposta(texto: str, fichas: list[dict]) -> Proposta | None:
    """A proposta que o modelo devolveu, ou None se a resposta não serve (sem JSON, campo faltando ou grande demais).

    Ferramenta que não existe ou que a pessoa não usa agora é descartada, nunca aceita."""
    achado = re.search(r"\{.*\}", texto or "", flags=re.DOTALL)
    if achado is None:
        return None
    try:
        dados = json.loads(achado.group())
    except ValueError:
        return None
    if not isinstance(dados, dict):
        return None
    nome = _linha(dados.get("nome"), LIMITE_DO_NOME)
    objetivo = _linha(dados.get("objetivo"), LIMITE_DO_OBJETIVO)
    instrucoes = _roteiro(dados.get("instrucoes"))
    if not (nome and objetivo and instrucoes):
        return None
    liberadas = {ficha["nome"] for ficha in fichas if pode_entrar(ficha)}
    pedidas = dados.get("ferramentas") if isinstance(dados.get("ferramentas"), list) else []
    ferramentas = tuple(dict.fromkeys(n for n in pedidas if isinstance(n, str) and n in liberadas))
    ferramentas = ferramentas[:MAXIMO_DE_FERRAMENTAS]
    motivos = dados.get("por_que") if isinstance(dados.get("por_que"), dict) else {}
    por_que = {n: _linha(motivos.get(n), 200) for n in ferramentas if _linha(motivos.get(n), 200)}
    perguntas = _perguntas(dados.get("perguntas"))
    return Proposta(
        nome, objetivo, instrucoes, ferramentas, por_que, perguntas=perguntas,
        mensagem=mensagem_da_proposta(bool(ferramentas), False, bool(perguntas)),
        resposta=_linha(dados.get("resposta"), LIMITE_DA_RESPOSTA),
    )


def _perguntas(bruto: object) -> tuple[dict, ...]:
    perguntas = []
    for numero, pergunta in enumerate(bruto if isinstance(bruto, list) else [], start=1):
        if not isinstance(pergunta, dict) or len(perguntas) == MAXIMO_DE_PERGUNTAS:
            continue
        texto = _linha(pergunta.get("texto"), 200)
        opcoes = [
            {"valor": _linha(o.get("valor"), 40), "rotulo": _linha(o.get("rotulo"), 80)}
            for o in (pergunta.get("opcoes") if isinstance(pergunta.get("opcoes"), list) else [])
            if isinstance(o, dict)
        ]
        opcoes = [o for o in opcoes if o["valor"] and o["rotulo"]][:6]
        identificador = re.sub(r"[^a-z0-9_]", "", _linha(pergunta.get("id"), 30).lower()) or f"p{numero}"
        if texto and len(opcoes) >= 2:
            perguntas.append(
                {
                    "id": identificador,
                    "texto": texto,
                    "multipla": pergunta.get("multipla") is True,
                    "opcoes": opcoes,
                    "sugestao": None,
                }
            )
    return tuple(perguntas)


# ---------------------------------------------------------------- por regras
def por_regras(descricao: str, fichas: list[dict], nome_padrao: str) -> Proposta:
    """A proposta sem o modelo: as ferramentas que mais combinam com as palavras da descrição, e um roteiro simples."""
    relevantes = _relevantes(descricao, fichas)
    escolhidas = [p for p in relevantes if pode_entrar(p.ficha)][:MAXIMO_DE_FERRAMENTAS]
    removidas = tuple(p.ficha["nome"] for p in relevantes if not pode_entrar(p.ficha))[:MAXIMO_DE_REMOVIDAS]
    fichas_escolhidas = [p.ficha for p in escolhidas]
    por_que = {
        p.ficha["nome"]: f"Combina com o que você escreveu: {', '.join(p.palavras[:3])}." for p in escolhidas
    }
    return Proposta(
        nome=_nome(fichas_escolhidas, nome_padrao),
        objetivo=_objetivo(descricao),
        instrucoes=_roteiro_das(fichas_escolhidas),
        ferramentas=tuple(ficha["nome"] for ficha in fichas_escolhidas),
        por_que=por_que,
        removidas=removidas,
        mensagem=mensagem_da_proposta(bool(escolhidas), bool(removidas), False),
    )


def bloqueadas_que_combinam(descricao: str, fichas: list[dict]) -> tuple[str, ...]:
    """Ferramentas que combinam com a descrição mas a pessoa não pode usar agora (para o aviso da ficha)."""
    nomes = (p.ficha["nome"] for p in _relevantes(descricao, fichas) if not pode_entrar(p.ficha))
    return tuple(nomes)[:MAXIMO_DE_REMOVIDAS]


def pontuar(texto: str, fichas: list[dict]) -> list[Pontuacao]:
    """Cada ferramenta com os pontos que ganha por palavra em comum com o texto, da maior para a menor.

    Palavra rara no catálogo vale mais que palavra comum ("multa" mais que "lojista"), e a que aparece no nome
    da ferramenta vale o dobro."""
    das_fichas = {f["nome"]: _radicais(f["descricao"]) | _radicais(_nome_legivel(f["nome"])) for f in fichas}
    dos_nomes = {f["nome"]: _radicais(_nome_legivel(f["nome"])) for f in fichas}
    ocorrencias = Counter(radical for radicais in das_fichas.values() for radical in radicais)
    total = len(fichas)
    do_texto = _palavras_por_radical(texto)
    pontuadas = []
    for ficha in fichas:
        comuns = do_texto.keys() & das_fichas[ficha["nome"]]
        pontos = sum(
            math.log((total + 1) / (ocorrencias[radical] + 1)) * (2 if radical in dos_nomes[ficha["nome"]] else 1)
            for radical in comuns
        )
        pontuadas.append(Pontuacao(ficha, pontos, tuple(sorted(do_texto[radical] for radical in comuns))))
    return sorted(pontuadas, key=lambda p: (-p.pontos, p.ficha["nome"]))


def _relevantes(texto: str, fichas: list[dict]) -> list[Pontuacao]:
    pontuadas = [
        p for p in pontuar(texto, fichas) if p.pontos >= MINIMO_DE_PONTOS and p.ficha["nome"] not in DA_PLATAFORMA
    ]
    melhor = pontuadas[0].pontos if pontuadas else 0
    return [p for p in pontuadas if p.pontos >= PROPORCAO_DO_MELHOR * melhor]


def _nome(fichas: list[dict], nome_padrao: str) -> str:
    """O nome da área da maioria das ferramentas escolhidas; sem ferramenta, o da área da pessoa."""
    areas = Counter(ficha["area"] for ficha in fichas)
    area = areas.most_common(1)[0][0] if areas else None
    return NOMES_DAS_AREAS.get(area, nome_padrao)


def _objetivo(descricao: str) -> str:
    frase = re.split(r"(?<=[.!?])\s", " ".join(descricao.split()), maxsplit=1)[0].rstrip(".")
    if len(frase) > 200:
        frase = frase[:200].rsplit(" ", 1)[0] + "…"
    return frase[:1].upper() + frase[1:]


def _roteiro_das(fichas: list[dict]) -> str:
    passos = ["Entenda o pedido e, se faltar um dado (como o código do lojista), pergunte antes de agir."]
    passos += [f"Use {f['nome']}: {_minuscula(f['descricao'].rstrip('.'))}." for f in fichas]
    if any(f["acesso"] == "escrita" for f in fichas):
        passos.append("Para alterar algo, prepare a ação e espere a confirmação da pessoa: nada acontece antes dela.")
    passos.append("Responda de forma curta e clara, diga a data a que cada dado se refere e não invente nada.")
    return "\n".join(f"{numero}. {passo}" for numero, passo in enumerate(passos, start=1))


def mensagem_da_proposta(com_ferramentas: bool, com_removidas: bool, com_perguntas: bool) -> str:
    texto = MENSAGEM_COM_FERRAMENTAS if com_ferramentas else MENSAGEM_SEM_FERRAMENTAS
    return texto + (MENSAGEM_COM_REMOVIDAS if com_removidas else "") + (MENSAGEM_COM_PERGUNTAS if com_perguntas else "")


# ---------------------------------------------------------------- ajuste por regras
def ajustar_por_regras(ficha: dict, texto: str, fichas: list[dict]) -> tuple[dict, list[str]]:
    """A ficha guardada com o ajuste em linguagem simples aplicado, e uma frase por mudança feita.

    Entende "chame de X", "adicione/remova <ferramenta ou assunto>". O que não for isso vira um passo novo do roteiro:
    a pessoa disse como quer o agente, e o roteiro é onde isso fica escrito."""
    nova = {**ficha, "ferramentas": list(ficha["ferramentas"]), "por_que": dict(ficha.get("por_que") or {})}
    mudancas: list[str] = []
    renomeado = PADRAO_RENOMEAR.search(texto)
    if renomeado:
        nova["nome"] = renomeado.group(1).strip()[:LIMITE_DO_NOME]
        mudancas.append(f'nome trocado para "{nova["nome"]}"')

    sem_acento = _sem_acento(texto)
    alvos = [p for p in pontuar(texto, fichas) if p.pontos >= MINIMO_DE_PONTOS]
    if alvos and PADRAO_TIRAR.search(sem_acento):
        for p in alvos:
            nome = p.ficha["nome"]
            if nome in nova["ferramentas"]:
                nova["ferramentas"].remove(nome)
                nova["por_que"].pop(nome, None)
                nova["instrucoes"] = retirar_passos_da_ferramenta(nova["instrucoes"], nome)
                mudancas.append(f"{nome} saiu da ficha")
    elif alvos and PADRAO_PUXAR.search(sem_acento):
        for p in alvos[:MAXIMO_DE_FERRAMENTAS]:
            if pode_entrar(p.ficha) and p.ficha["nome"] not in nova["ferramentas"]:
                nome = p.ficha["nome"]
                nova["ferramentas"].append(nome)
                nova["por_que"][nome] = f"Você pediu: {', '.join(p.palavras[:3])}."
                nova["instrucoes"] = acrescentar_passo(
                    nova["instrucoes"], f"Use {nome}: {_minuscula(p.ficha['descricao'].rstrip('.'))}."
                )
                mudancas.append(f"{nome} entrou na ficha")
    if not mudancas and not so_reclama(texto):
        nova["instrucoes"] = acrescentar_passo(nova["instrucoes"], " ".join(texto.split()).rstrip(".") + ".")
        mudancas.append("acrescentei o seu pedido como um passo do roteiro")
    return nova, mudancas


def so_reclama(texto: str) -> bool:
    """O pedido é uma reclamação sem direção ("ficou ruim"): não dá para saber o que mudar, e ela não vira passo do roteiro."""
    return PADRAO_RECLAMACAO.search(_sem_acento(texto)) is not None


def acrescentar_passo(instrucoes: str, passo: str) -> str:
    linhas = [linha for linha in instrucoes.splitlines() if linha.strip()]
    if linhas and all(PASSO_NUMERADO.match(linha) for linha in linhas):
        return "\n".join([*linhas, f"{len(linhas) + 1}. {passo}"])
    return "\n".join([*linhas, passo])


def retirar_passos_da_ferramenta(instrucoes: str, nome: str) -> str:
    """Tira do roteiro numerado os passos que mandam usar a ferramenta, e renumera. Roteiro livre fica como está."""
    linhas = [linha for linha in instrucoes.splitlines() if linha.strip()]
    if not linhas or not all(PASSO_NUMERADO.match(linha) for linha in linhas):
        return instrucoes
    textos = [PASSO_NUMERADO.match(linha).group(2) for linha in linhas if f"Use {nome}:" not in linha]
    return "\n".join(f"{numero}. {texto}" for numero, texto in enumerate(textos, start=1))


# ---------------------------------------------------------------- texto
def _sem_acento(texto: str) -> str:
    sem_marcas = "".join(c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c))
    return sem_marcas.lower()


def _palavras_por_radical(texto: str) -> dict[str, str]:
    """Radical → a primeira palavra do texto que o tem (a que a pessoa escreveu, sem acento)."""
    achadas: dict[str, str] = {}
    for palavra in re.findall(r"[a-z0-9]+", _sem_acento(texto)):
        if len(palavra) >= 4 and palavra[:RADICAL] not in RADICAIS_VAZIOS:
            achadas.setdefault(palavra[:RADICAL], palavra)
    return achadas


def _radicais(texto: str) -> set[str]:
    return set(_palavras_por_radical(texto))


def _nome_legivel(nome: str) -> str:
    return nome.replace("_", " ")


def _minuscula(texto: str) -> str:
    return texto[:1].lower() + texto[1:]


def _linha(valor: object, limite: int) -> str:
    """Texto de uma linha só. Vazio se não for texto ou se passar do limite (a resposta não serve)."""
    if not isinstance(valor, str):
        return ""
    texto = " ".join(valor.split())
    return texto if len(texto) <= limite else ""


def _roteiro(valor: object) -> str:
    """O roteiro como texto de várias linhas. Aceita uma lista de passos; vazio se passar do limite."""
    if isinstance(valor, list) and all(isinstance(passo, str) for passo in valor):
        valor = "\n".join(f"{numero}. {passo.strip()}" for numero, passo in enumerate(valor, start=1) if passo.strip())
    if not isinstance(valor, str):
        return ""
    linhas = [" ".join(linha.split()) for linha in valor.splitlines()]
    texto = "\n".join(linha for linha in linhas if linha)
    return texto if len(texto) <= LIMITE_DAS_INSTRUCOES else ""
