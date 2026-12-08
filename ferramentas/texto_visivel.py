"""Texto que uma pessoa veria ao abrir um e-mail em HTML, sem o que fica escondido. Função pura, sem I/O.

Por que existe: o modelo lê o texto bruto e não a tela. Quem escreve o e-mail pode esconder uma ordem para o agente
em texto que a pessoa não vê (letra da cor do fundo, fonte zero, `display:none`, fora da tela, comentário). Tirar só as
tags não resolve: o texto escondido continuaria no que o modelo recebe. Aqui só sobra o que a pessoa leria.

O que é descartado:
- script, style, head, title, noscript, template, iframe, object, embed, svg e comentários;
- elemento com o atributo `hidden` ou com estilo que esconde: `display:none`, `visibility:hidden`, `opacity` quase
  zero, fonte de até 2 px, `mso-hide:all`, caixa de 1 px com `overflow:hidden`, deslocamento de 500 px ou mais para fora
  da tela (`text-indent`, `left`, `margin-left`...), `clip` zerado, cor transparente e cor do texto igual ou quase igual
  à do fundo (contraste abaixo de 1,2). Tudo o que está dentro de um elemento escondido some junto;
- estilo vindo de `<style>` só para seletor simples (`tag`, `.classe`, `#id`, `tag.classe`). Seletor composto que esconde
  deixa `incerto` verdadeiro: o texto saiu, mas pode ter sobrado algo escondido;
- `alt`, `title` e `aria-label` nunca entram: o texto de uma imagem bloqueada é um canal de ordem escondida;
- caracteres invisíveis (largura zero, controles de direção, caracteres tag) e acentos soltos, com NFKC.

Limites aceitos: não há navegador aqui, então fundo de imagem, folha de estilo externa, seletor composto e `@media` não
são resolvidos por inteiro. Em dúvida o texto fica escondido ou o resultado vem `incerto`, nunca o contrário. Isto é uma
camada: o texto continua sendo conteúdo de terceiros, mascarado e entregue como dado.
"""

import re
import unicodedata
from dataclasses import dataclass
from html.parser import HTMLParser

from ferramentas.mascara import CARACTERES_INVISIVEIS

LIMITE_DE_ENTRADA = 1_000_000  # caracteres de HTML lidos; o resto é ignorado
PROFUNDIDADE_MAXIMA = 200  # elementos abertos ao mesmo tempo; abaixo disso o texto some (HTML feito para travar)
OCULTO_RELEVANTE = 10  # caracteres escondidos a partir dos quais vale avisar (pré-cabeçalho de newsletter é normal)
CONTRASTE_MINIMO = 1.2
TAMANHO_ESCONDIDO_PX = 2
DESLOCAMENTO_FORA_DA_TELA_PX = 500
PALAVRAS_MINIMAS_DA_DIVERGENCIA = 12
FRACAO_DA_DIVERGENCIA = 0.3

ELEMENTOS_SEM_TEXTO = frozenset(
    {"script", "style", "head", "title", "noscript", "template", "iframe", "object", "embed", "svg", "math"}
)
ELEMENTOS_VAZIOS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
)
ELEMENTOS_DE_BLOCO = frozenset(
    {"p", "div", "li", "ul", "ol", "tr", "table", "blockquote", "pre", "section", "article", "header", "footer",
     "h1", "h2", "h3", "h4", "h5", "h6"}
)
FECHAM_O_ANTERIOR = {"p": {"p"}, "li": {"li"}, "td": {"td", "th"}, "th": {"td", "th"}, "tr": {"tr", "td", "th"}}

CORES_NOMEADAS = {
    "white": (255, 255, 255), "snow": (255, 250, 250), "ivory": (255, 255, 240), "whitesmoke": (245, 245, 245),
    "ghostwhite": (248, 248, 255), "floralwhite": (255, 250, 240), "aliceblue": (240, 248, 255),
    "azure": (240, 255, 255), "mintcream": (245, 255, 250), "seashell": (255, 245, 238), "linen": (250, 240, 230),
    "honeydew": (240, 255, 240), "lavenderblush": (255, 240, 245), "oldlace": (253, 245, 230),
    "beige": (245, 245, 220), "cornsilk": (255, 248, 220), "lightyellow": (255, 255, 224),
    "lightcyan": (224, 255, 255), "lavender": (230, 230, 250), "gainsboro": (220, 220, 220),
    "lightgray": (211, 211, 211), "lightgrey": (211, 211, 211), "silver": (192, 192, 192), "gray": (128, 128, 128),
    "grey": (128, 128, 128), "black": (0, 0, 0), "red": (255, 0, 0), "blue": (0, 0, 255), "green": (0, 128, 0),
}
PADRAO_COR_HEX = re.compile(r"#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})\b")
PADRAO_COR_FUNCAO = re.compile(r"rgba?\(\s*([^)]*)\)")
PADRAO_COMPRIMENTO = re.compile(r"(-?\d*\.?\d+)\s*(px|pt|em|rem|%|ex|ch|vw|vh)?")
PADRAO_COMENTARIO_CSS = re.compile(r"/\*.*?\*/", re.DOTALL)
PADRAO_ESCAPE_CSS = re.compile(r"\\([0-9a-f]{1,6})\s?", re.IGNORECASE)
PADRAO_URL_CSS = re.compile(r"url\([^)]*\)|[a-z-]*gradient\(.*\)")
PADRAO_CARACTERE_TAG = re.compile("[\U000e0000-\U000e007f]")
PADRAO_COMENTARIO_CONDICIONAL = re.compile(r"\s*\[(?:if|endif)\b", re.IGNORECASE)
PADRAO_BLOCO_STYLE = re.compile(r"<style\b[^>]*>(.*?)</style\s*>", re.DOTALL | re.IGNORECASE)
PADRAO_REGRA_CSS = re.compile(r"([^{}]+)\{([^{}]*)\}")
PADRAO_SELETOR_SIMPLES = re.compile(r"([a-z][a-z0-9]*)?((?:\.[\w-]+)*)(#[\w-]+)?")
PADRAO_URL = re.compile(r"https?://\S+|www\.\S+")
PADRAO_PALAVRA = re.compile(r"\w{3,}")
PADRAO_ESPACOS = re.compile(r"[ \t\r\f\v]+")
PADRAO_LINHAS_VAZIAS = re.compile(r"\n{3,}")

_BRANCO = (255, 255, 255)
_PRETO = (0, 0, 0)


@dataclass(frozen=True)
class TextoVisivel:
    """`ocultos`: caracteres escondidos que foram descartados. `divergente`: o texto simples tem conteúdo que o HTML
    não mostra. `incerto`: uma regra de estilo composta pode ter escondido algo que não foi resolvido."""

    texto: str
    ocultos: int = 0
    divergente: bool = False
    incerto: bool = False

    @property
    def merece_aviso(self):
        return self.ocultos >= OCULTO_RELEVANTE or self.divergente or self.incerto


def _desfazer_escape_css(achado):
    """`\\64` em CSS vale `d`: sem isto, `d\\69splay:none` passaria por texto comum."""
    try:
        return chr(int(achado.group(1), 16))
    except (ValueError, OverflowError):
        return ""


def _declaracoes(estilo):
    """`{"propriedade": "valor"}` em minúsculas, sem comentário CSS nem `!important`."""
    resultado = {}
    estilo = PADRAO_ESCAPE_CSS.sub(_desfazer_escape_css, PADRAO_COMENTARIO_CSS.sub("", estilo or ""))
    for parte in estilo.split(";"):
        propriedade, separador, valor = parte.partition(":")
        if separador:
            resultado[propriedade.strip().lower()] = valor.replace("!important", "").strip().lower()
    return resultado


def _cor(valor):
    """(r, g, b, alfa) de uma cor CSS, ou None se não for uma cor que a função reconhece."""
    valor = (valor or "").strip().lower()
    if valor == "transparent":
        return (0, 0, 0, 0.0)
    if valor in CORES_NOMEADAS:
        return (*CORES_NOMEADAS[valor], 1.0)
    achado = PADRAO_COR_HEX.fullmatch(valor)
    if achado:
        digitos = achado.group(1)
        if len(digitos) in (3, 4):
            digitos = "".join(letra * 2 for letra in digitos)
        canais = [int(digitos[i:i + 2], 16) for i in range(0, len(digitos), 2)]
        return (*canais[:3], canais[3] / 255 if len(canais) == 4 else 1.0)
    achado = PADRAO_COR_FUNCAO.fullmatch(valor)
    if achado:
        partes = [p.strip() for p in re.split(r"[,\s/]+", achado.group(1)) if p.strip()]
        try:
            canais = [float(p.rstrip("%")) * (2.55 if p.endswith("%") else 1) for p in partes[:3]]
            alfa = float(partes[3].rstrip("%")) / (100 if partes[3].endswith("%") else 1) if len(partes) > 3 else 1.0
        except ValueError:
            return None
        if len(canais) == 3:
            return (*(max(0, min(255, round(c))) for c in canais), alfa)
    return None


def _cor_do_fundo(declaracoes, atributo_bgcolor=None):
    """A cor sólida de fundo que o elemento declara, ou None. Imagem e degradê não contam: sem renderizar não dá para
    saber, e o cliente de e-mail costuma bloquear imagem remota, então vale o fundo que já havia."""
    valor = declaracoes.get("background-color") or declaracoes.get("background") or atributo_bgcolor
    if not valor:
        return None
    for pedaco in re.findall(r"#[0-9a-f]{3,8}\b|rgba?\([^)]*\)|[a-z]+", PADRAO_URL_CSS.sub(" ", valor)):
        cor = _cor(pedaco)
        if cor is not None and cor[3] >= 0.95:
            return cor[:3]
    return None


def _luminancia(rgb):
    def canal(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (canal(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contraste(a, b):
    maior, menor = sorted((_luminancia(a), _luminancia(b)), reverse=True)
    return (maior + 0.05) / (menor + 0.05)


def _em_px(valor):
    """Comprimento CSS em pixels aproximados, ou None (`auto`, palavra-chave, função)."""
    achado = PADRAO_COMPRIMENTO.fullmatch((valor or "").strip().lower())
    if not achado:
        return None
    numero, unidade = float(achado.group(1)), achado.group(2)
    return numero * {"pt": 1.33, "em": 16, "rem": 16, "ex": 8, "ch": 8, "%": 0.16, "vw": 8, "vh": 8}.get(unidade, 1)


def _esconde_o_estilo(d):
    """O estilo, sozinho, tira o texto da vista. A comparação de cores com o fundo é feita à parte."""
    if d.get("display") == "none" or d.get("visibility") in ("hidden", "collapse") or d.get("mso-hide") == "all":
        return True
    opacidade = d.get("opacity", "1")
    try:
        if float(opacidade.rstrip("%")) / (100 if opacidade.endswith("%") else 1) <= 0.05:
            return True
    except ValueError:
        pass
    tamanho = _em_px(d.get("font-size"))
    if tamanho is not None and tamanho <= TAMANHO_ESCONDIDO_PX:
        return True
    cor = _cor(d.get("color"))
    if cor is not None and cor[3] <= 0.05:
        return True
    recortada = d.get("overflow") in ("hidden", "clip") or d.get("overflow-x") in ("hidden", "clip")
    if recortada and any((_em_px(d.get(p)) is not None and _em_px(d.get(p)) <= 1) for p in ("height", "max-height", "width", "max-width")):
        return True
    for propriedade in ("text-indent", "margin-left", "margin-top", "left", "top", "right", "bottom"):
        valor = d.get(propriedade, "")
        deslocamento = _em_px(valor)
        fora_em_pixels = deslocamento is not None and deslocamento <= -DESLOCAMENTO_FORA_DA_TELA_PX
        if fora_em_pixels or (valor.endswith("%") and deslocamento is not None and deslocamento <= -16):
            return True
    recorte = re.sub(r"\s+", "", d.get("clip", ""))
    if recorte.startswith("rect(") and re.fullmatch(r"rect\(0(px)?,0(px)?,0(px)?,0(px)?\)", recorte):
        return True
    return re.sub(r"\s+", "", d.get("clip-path", "")) in ("inset(50%)", "inset(100%)") or "scale(0)" in d.get("transform", "")


@dataclass
class _Regra:
    tag: str
    classes: frozenset
    identificador: str
    declaracoes: dict

    def vale_para(self, tag, classes, identificador):
        return (
            (not self.tag or self.tag == tag)
            and self.classes <= classes
            and (not self.identificador or self.identificador == identificador)
        )


def _regras_do_style(html):
    """As regras de seletor simples dos blocos `<style>` e se alguma regra composta esconde algo (`incerto`)."""
    regras, incerto = [], False
    for bloco in PADRAO_BLOCO_STYLE.findall(html):
        for seletores, corpo in PADRAO_REGRA_CSS.findall(PADRAO_COMENTARIO_CSS.sub("", bloco)):
            declaracoes = _declaracoes(corpo)
            for seletor in seletores.split(","):
                seletor = seletor.strip().lower()
                if seletor.startswith("@"):
                    continue
                achado = PADRAO_SELETOR_SIMPLES.fullmatch(seletor)
                if achado and seletor:
                    classes = frozenset(c for c in achado.group(2).split(".") if c)
                    regras.append(_Regra(achado.group(1) or "", classes, (achado.group(3) or "")[1:], declaracoes))
                elif _esconde_o_estilo(declaracoes):
                    incerto = True
    return regras, incerto


class _Leitor(HTMLParser):
    """Percorre o HTML guardando, por elemento aberto, se ele está escondido e quais cores valem para o texto dele."""

    def __init__(self, regras):
        super().__init__(convert_charrefs=True)
        self.regras = regras
        self.pilha = []  # (tag, escondido, cor do texto, cor do fundo)
        self.partes = []
        self.ocultos = 0
        self.estourou = False

    def _topo(self):
        return self.pilha[-1] if self.pilha else ("", False, _PRETO, _BRANCO)

    def _texto_aparece(self):
        _, escondido, cor, fundo = self._topo()
        return not escondido and _contraste(cor, fundo) >= CONTRASTE_MINIMO

    def handle_starttag(self, tag, atributos):
        tag = tag.lower()
        while self.pilha and self.pilha[-1][0] in FECHAM_O_ANTERIOR.get(tag, ()):
            self.pilha.pop()
        _, escondido_no_pai, cor, fundo = self._topo()
        if tag in ELEMENTOS_VAZIOS:
            if tag == "br" and self._texto_aparece():
                self.partes.append("\n")
            return
        if len(self.pilha) >= PROFUNDIDADE_MAXIMA:
            self.estourou = True
            self.pilha.append((tag, True, cor, fundo))
            return
        atributos = {nome.lower(): (valor or "") for nome, valor in atributos}
        classes = frozenset(atributos.get("class", "").lower().split())
        declaracoes = {}
        for regra in self.regras:
            if regra.vale_para(tag, classes, atributos.get("id", "").lower()):
                declaracoes.update(regra.declaracoes)
        declaracoes.update(_declaracoes(atributos.get("style")))
        fundo = _cor_do_fundo(declaracoes, atributos.get("bgcolor")) or fundo
        nova_cor = _cor(declaracoes.get("color") or atributos.get("color"))
        cor = cor if nova_cor is None else nova_cor[:3]
        escondido = (
            escondido_no_pai
            or tag in ELEMENTOS_SEM_TEXTO
            or "hidden" in atributos
            or _esconde_o_estilo(declaracoes)
        )
        self.pilha.append((tag, escondido, cor, fundo))
        if tag in ELEMENTOS_DE_BLOCO and self._texto_aparece():
            self.partes.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ELEMENTOS_VAZIOS:
            return
        for posicao in range(len(self.pilha) - 1, -1, -1):
            if self.pilha[posicao][0] == tag:
                if tag in ELEMENTOS_DE_BLOCO and self._texto_aparece():
                    self.partes.append("\n")
                del self.pilha[posicao:]
                return

    def handle_data(self, dados):
        if not dados.strip():
            if self._texto_aparece():
                self.partes.append(" ")
        elif self._texto_aparece():
            self.partes.append(dados)
        elif not any(elemento[0] in ELEMENTOS_SEM_TEXTO for elemento in self.pilha):
            self.ocultos += len(dados.strip())

    def handle_comment(self, dados):
        if not PADRAO_COMENTARIO_CONDICIONAL.match(dados):
            self.ocultos += len(dados.strip())


def _limpar(texto):
    if not texto.isascii():
        texto = unicodedata.normalize("NFKC", texto)
    texto = CARACTERES_INVISIVEIS.sub("", texto).replace("\xa0", " ")
    linhas = (PADRAO_ESPACOS.sub(" ", linha).strip() for linha in texto.split("\n"))
    return PADRAO_LINHAS_VAZIAS.sub("\n\n", "\n".join(linhas)).strip()


def _texto_simples(simples):
    """Texto sem HTML: só a limpeza. Os caracteres tag (um canal conhecido de mensagem escondida) contam como ocultos."""
    return TextoVisivel(_limpar(simples), ocultos=len(PADRAO_CARACTERE_TAG.findall(simples)))


def texto_visivel_do_html(html):
    """O texto do HTML que a pessoa veria, em linhas, e o que foi descartado por estar escondido."""
    html = (html or "")[:LIMITE_DE_ENTRADA]
    regras, incerto = _regras_do_style(html)
    leitor = _Leitor(regras)
    leitor.feed(html)
    leitor.close()
    texto = "".join(leitor.partes)
    ocultos = leitor.ocultos + len(PADRAO_CARACTERE_TAG.findall(texto))
    return TextoVisivel(_limpar(texto), ocultos, incerto=incerto or leitor.estourou)


def _palavras(texto):
    return set(PADRAO_PALAVRA.findall(PADRAO_URL.sub(" ", texto).lower()))


def _diverge(simples, visivel):
    """O texto simples traz muita coisa que o HTML não mostra: a pessoa e o modelo leriam mensagens diferentes."""
    extras = _palavras(simples) - _palavras(visivel)
    return len(extras) >= PALAVRAS_MINIMAS_DA_DIVERGENCIA and len(extras) > FRACAO_DA_DIVERGENCIA * len(_palavras(simples))


def texto_do_corpo(simples, html):
    """O texto de uma mensagem com as duas partes (ou uma só). Com HTML, vale o que a pessoa vê nele: o programa de
    e-mail mostra o HTML, então o texto simples não pode ser um caminho para dizer outra coisa ao modelo."""
    if not html:
        return _texto_simples(simples or "")
    visivel = texto_visivel_do_html(html)
    if simples and _diverge(_limpar(simples), visivel.texto):
        return TextoVisivel(visivel.texto, visivel.ocultos, True, visivel.incerto)
    return visivel
