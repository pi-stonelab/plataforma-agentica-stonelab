"""Envio sem clique das automações: o que sai sozinho, para onde e com quais travas.

Uma automação roda sem ninguém olhando e, por padrão, deixa cada envio como prévia na fila "Aguardando você". O dono pode
escolher que o envio saia sozinho, mas só para o destino que ele fixou ao criar a automação: um endereço digitado, um canal
do Slack ou um chat do Telegram, os dois últimos da lista que a plataforma libera. As travas:

- o destino que o agente pediu tem de ser exatamente o fixado; qualquer outro fica na fila;
- texto com dado que a máscara escondeu, ou com código de lojista, fica na fila;
- se a execução leu conteúdo de terceiros (Slack, Gmail, Drive, Jira), o texto fica na fila, a menos que o dono tenha
  liberado isso para esta automação;
- no máximo um envio por destino fixado em cada execução (a automação pode fixar vários destinos, até
  `LIMITE_DE_DESTINOS`, e cada um recebe uma mensagem);
- o teto de e-mails por pessoa (`limite_de_envios`) e as conferências de `confirmacoes.confirmar` valem como sempre.

O endereço fixado nunca chega ao modelo: o agente escreve `DESTINATARIO_DA_AUTOMACAO` no lugar dele (com mais de um e-mail
fixado, um marcador numerado para cada, `marcador_do_email`) e `enviar_email` troca pelo endereço na hora de montar a prévia. Quem liga isto à agenda é o back-end (`com_envio` em volta do turno e
`enviar_sozinhas` depois dele).
"""

import logging
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from ferramentas import confirmacoes, email_smtp, leitura_de_terceiros
from ferramentas.base import ErroFerramenta
from ferramentas.integracoes import envio_de_email
from ferramentas.integracoes.slack.conector import CONECTOR as SLACK
from ferramentas.integracoes.telegram.conector import APELIDO_DO_PROPRIO_CHAT
from ferramentas.integracoes.telegram.conector import CONECTOR as TELEGRAM
from ferramentas.mensagens_internas import com_rotulo, escolher_da_lista

logger = logging.getLogger(__name__)

FERRAMENTA_EMAIL = "enviar_email"
FERRAMENTA_SLACK = "enviar_mensagem_slack"
FERRAMENTA_TELEGRAM = "enviar_aviso_telegram"
FERRAMENTAS_DE_ENVIO = (FERRAMENTA_EMAIL, FERRAMENTA_SLACK, FERRAMENTA_TELEGRAM)
NOMES = {FERRAMENTA_EMAIL: "e-mail", FERRAMENTA_SLACK: "Slack", FERRAMENTA_TELEGRAM: "Telegram"}
CANAIS = {"email": FERRAMENTA_EMAIL, "slack": FERRAMENTA_SLACK, "telegram": FERRAMENTA_TELEGRAM}
MODO_FILA = "fila"
MODO_SOZINHO = "sozinho"
MODO_SOZINHO_COM_TERCEIROS = "sozinho_com_leitura_de_terceiros"
MODOS = (MODO_FILA, MODO_SOZINHO, MODO_SOZINHO_COM_TERCEIROS)
TAMANHO_DO_ENDERECO = 254
DESTINATARIO_DA_AUTOMACAO = "destinatario-da-automacao@automacao.example"
LIMITE_DE_DESTINOS = 10
_MARCADOR_DO_EMAIL = re.compile(r"destinatario-da-automacao(?:-(\d{1,2}))?@automacao\.example")
MENSAGEM_SEM_ENDERECO_FIXADO = (
    "Esta automação não tem um e-mail de destino fixado. Nada foi enviado: deixe a prévia sem enviar e diga isso no FINAL."
)
MENSAGEM_MARCADOR_SEM_NUMERO = (
    "Esta automação tem {total} e-mails de destino: escreva o endereco com um marcador numerado, de 1 a {total} "
    "(destinatario-da-automacao-1@automacao.example, por exemplo), um envio para cada."
)
MENSAGEM_MARCADOR_FORA_DA_LISTA = "Esta automação tem {total} e-mail(s) de destino: o marcador numerado vai de 1 a {total}."
MENSAGEM_DESTINO_REPETIDO = "Este destino já está na lista. Cada destino entra uma vez só."
MENSAGEM_DESTINOS_DEMAIS = f"Uma automação aceita até {LIMITE_DE_DESTINOS} destinos."
MENSAGEM_DESTINO_SEM_FORMA = "Escreva cada destino como forma:destino, por exemplo email:nome@exemplo.example; slack:plantao."
MENSAGEM_ENDERECO_INVALIDO = "O endereço de destino deve ser um e-mail, como nome@exemplo.example."
MENSAGEM_FERRAMENTA_DESCONHECIDA = "Só dá para fixar destino de e-mail, Slack ou Telegram."
MENSAGEM_CANAL_DESCONHECIDO = "Diga por onde enviar: email, slack ou telegram."
MENSAGEM_MODO_DESCONHECIDO = "O envio é fila (você confere e envia), sozinho ou sozinho_com_leitura_de_terceiros."
MENSAGEM_SEM_DESTINO = "Diga para onde enviar: o endereço de e-mail, o canal do Slack ou o chat do Telegram."


class DestinoInvalido(ValueError):
    """O destino não vale para esta ferramenta. A mensagem já é a que a pessoa lê."""

    def __init__(self, mensagem):
        super().__init__(mensagem)
        self.mensagem = mensagem


@dataclass
class EnvioDaExecucao:
    """O que uma execução pode enviar sozinha. `destinos` é `{ferramenta: (destino fixado, ...)}`, cada ferramenta com
    os destinos na ordem em que a pessoa os fixou (`agrupar_destinos`)."""

    destinos: dict
    sozinho: bool = False
    liberar_texto_de_terceiros: bool = False
    inicio: float = field(default_factory=lambda: leitura_de_terceiros.agora())

    def __post_init__(self):
        if any(isinstance(destinos, str) for destinos in self.destinos.values()):  # um texto seria lido letra por letra
            raise TypeError("`destinos` é {ferramenta: (destino, ...)}: cada valor é uma tupla, não um texto.")


@dataclass(frozen=True)
class EnvioFeito:
    ferramenta: str
    destino: str  # como a pessoa lê (o endereço sai mascarado)
    mensagem: str
    saiu: bool


_EM_CURSO: ContextVar[EnvioDaExecucao | None] = ContextVar("envio_da_execucao", default=None)


@contextmanager
def com_envio(envio):
    """Dentro do bloco, `enviar_email` troca `DESTINATARIO_DA_AUTOMACAO` pelo endereço de `envio`. É por thread, como
    `confirmacoes.com_origem`: duas execuções ao mesmo tempo não se misturam."""
    marca = _EM_CURSO.set(envio)
    try:
        yield envio
    finally:
        _EM_CURSO.reset(marca)


def agrupar_destinos(itens):
    """`{ferramenta: (destino, ...)}` a partir de `envio["destinos"]`: o formato de `EnvioDaExecucao.destinos`."""
    grupos = {}
    for item in itens:
        grupos.setdefault(item["ferramenta"], []).append(item["destino"])
    return {ferramenta: tuple(destinos) for ferramenta, destinos in grupos.items()}


def marcador_do_email(numero):
    """O marcador do `numero`-ésimo e-mail fixado (de 1 em diante): o que o agente escreve quando a automação tem
    mais de um e-mail de destino."""
    return f"destinatario-da-automacao-{numero}@automacao.example"


def endereco_da_automacao(endereco):
    """O endereço fixado, se `endereco` é um marcador; qualquer outro valor volta como veio.

    Com um só e-mail fixado vale `DESTINATARIO_DA_AUTOMACAO`; com vários, cada um tem o seu marcador numerado.
    Marcador sem endereço fixado, sem número (havendo vários) ou fora da lista recusa: a prévia não pode sair com o
    marcador no lugar do destinatário."""
    if not isinstance(endereco, str):
        return endereco
    achado = _MARCADOR_DO_EMAIL.fullmatch(endereco.strip().casefold())
    if achado is None:
        return endereco
    envio = _EM_CURSO.get()
    fixados = envio.destinos.get(FERRAMENTA_EMAIL, ()) if envio else ()
    if not fixados:
        raise ErroFerramenta("parametro_invalido", MENSAGEM_SEM_ENDERECO_FIXADO)
    if achado[1] is None:
        if len(fixados) > 1:
            raise ErroFerramenta("parametro_invalido", MENSAGEM_MARCADOR_SEM_NUMERO.format(total=len(fixados)))
        return fixados[0]
    posicao = int(achado[1]) - 1
    if not 0 <= posicao < len(fixados):
        raise ErroFerramenta("parametro_invalido", MENSAGEM_MARCADOR_FORA_DA_LISTA.format(total=len(fixados)))
    return fixados[posicao]


def validar_destino(ferramenta, destino):
    """O destino na grafia que fica guardada, ou `DestinoInvalido`. E-mail: endereço bem formado. Slack e Telegram:
    um item da lista que a plataforma libera (sem diferença de maiúscula nem de acento)."""
    texto = destino.strip() if isinstance(destino, str) else ""
    if ferramenta == FERRAMENTA_EMAIL:
        if len(texto) > TAMANHO_DO_ENDERECO or not email_smtp.ENDERECO_RE.fullmatch(texto) or not email_smtp.endereco_valido(texto):
            raise DestinoInvalido(MENSAGEM_ENDERECO_INVALIDO)
        return texto
    conectores = {FERRAMENTA_SLACK: (SLACK, "Canal"), FERRAMENTA_TELEGRAM: (TELEGRAM, "Chat")}
    if ferramenta not in conectores:
        raise DestinoInvalido(MENSAGEM_FERRAMENTA_DESCONHECIDA)
    conector, rotulo = conectores[ferramenta]
    try:
        return escolher_da_lista(texto, conector.apelidos(), rotulo)
    except ErroFerramenta as erro:
        raise DestinoInvalido(erro.mensagem) from None


def destino_como_exibir(ferramenta, destino, endereco_inteiro=False):
    """O destino como a interface mostra: o e-mail sai mascarado ("p***@gmail.com"), a menos que `endereco_inteiro` (o
    cartão que o dono confere antes de criar); canal e chat, com o nome legível."""
    if ferramenta == FERRAMENTA_EMAIL:
        if endereco_inteiro:
            return destino
        usuario, _, dominio = destino.partition("@")
        return f"{usuario[:1]}***@{dominio}"
    if ferramenta == FERRAMENTA_SLACK:
        return com_rotulo(destino, SLACK.rotulos(), "#")
    return com_rotulo(destino, TELEGRAM.rotulos())


def destinos_liberados(id_usuario):
    """Os canais do Slack e os chats do Telegram que a plataforma libera agora, para o formulário oferecer: o chat `eu` só
    entra se a pessoa já vinculou o Telegram. Cada item: `{destino, rotulo}`."""
    chats = [
        chat for chat in TELEGRAM.apelidos() if chat != APELIDO_DO_PROPRIO_CHAT or TELEGRAM.vinculado(id_usuario)
    ]
    return {
        FERRAMENTA_SLACK: [
            {"destino": canal, "rotulo": destino_como_exibir(FERRAMENTA_SLACK, canal)} for canal in SLACK.apelidos()
        ],
        FERRAMENTA_TELEGRAM: [
            {"destino": chat, "rotulo": destino_como_exibir(FERRAMENTA_TELEGRAM, chat)} for chat in chats
        ],
    }


def prontidao(id_usuario):
    """Cada forma de envio já funciona para a pessoa? O formulário avisa antes de salvar, porque sem a conta ligada a prévia
    nem é montada e a execução falha. `forma` é o nome da conta de e-mail que a pessoa escolheu em Conectores."""
    rota = envio_de_email.rota_da_pessoa(id_usuario)
    return {
        FERRAMENTA_EMAIL: {"pronto": envio_de_email.pronta(rota, id_usuario), "forma": envio_de_email.ROTULOS[rota]},
        FERRAMENTA_SLACK: {"pronto": SLACK.conta_ligada(id_usuario)},
        FERRAMENTA_TELEGRAM: {"pronto": TELEGRAM.vinculado(id_usuario)},
    }


def envio_do_pedido(modo, enviar_por, enviar_para, destinos=None):
    """O `envio` de uma automação ({sozinho, liberar_texto_de_terceiros, destinos}) a partir do que a conversa decidiu,
    ou None se nada foi dito. Os destinos vêm em `destinos` ("email:nome@exemplo.example; slack:plantao") e/ou no par
    `enviar_por`/`enviar_para`; cada um sai validado. Levanta `DestinoInvalido`."""
    modo, enviar_por, enviar_para, destinos = (
        valor.strip() if isinstance(valor, str) else "" for valor in (modo, enviar_por, enviar_para, destinos)
    )
    if not (modo or enviar_por or enviar_para or destinos):
        return None
    if modo and modo not in MODOS:
        raise DestinoInvalido(MENSAGEM_MODO_DESCONHECIDO)
    itens = [
        {"ferramenta": ferramenta, "destino": validar_destino(ferramenta, destino)}
        for ferramenta, destino in _pares_do_pedido(enviar_por, enviar_para, destinos)
    ]
    exigir_lista_valida(itens)
    modo = modo or MODO_FILA
    return {
        "sozinho": modo != MODO_FILA,
        "liberar_texto_de_terceiros": modo == MODO_SOZINHO_COM_TERCEIROS,
        "destinos": itens,
    }


def _pares_do_pedido(enviar_por, enviar_para, destinos):
    """`[(ferramenta, destino ainda sem validar)]`: cada item de `destinos` ("forma:destino", separados por ponto e
    vírgula ou quebra de linha) e, se vier, o par `enviar_por`/`enviar_para`."""
    pares = []
    for parte in re.split(r"[;\n]", destinos):
        if parte.strip():
            forma, separador, destino = parte.partition(":")
            if not separador:
                raise DestinoInvalido(MENSAGEM_DESTINO_SEM_FORMA)
            pares.append((forma, destino))
    if enviar_por or enviar_para or not pares:
        pares.append((enviar_por, enviar_para))
    resolvidos = []
    for forma, destino in pares:
        ferramenta = CANAIS.get(forma.strip().casefold().replace("-", ""))
        if ferramenta is None:
            raise DestinoInvalido(MENSAGEM_CANAL_DESCONHECIDO)
        if not destino.strip():
            raise DestinoInvalido(MENSAGEM_SEM_DESTINO)
        resolvidos.append((ferramenta, destino))
    return resolvidos


def exigir_lista_valida(itens):
    """`DestinoInvalido` se a lista passa de `LIMITE_DE_DESTINOS` ou repete um destino (mesma ferramenta e mesmo valor,
    sem diferença de maiúscula). `itens` é `[{ferramenta, destino}]` com cada destino já validado."""
    if len(itens) > LIMITE_DE_DESTINOS:
        raise DestinoInvalido(MENSAGEM_DESTINOS_DEMAIS)
    vistos = set()
    for item in itens:
        chave = (item["ferramenta"], item["destino"].strip().casefold())
        if chave in vistos:
            raise DestinoInvalido(MENSAGEM_DESTINO_REPETIDO)
        vistos.add(chave)


def descrever_envio(envio, endereco_inteiro=False):
    """O envio numa frase para o cartão e para a tela: "Sozinho, por e-mail para p***@gmail.com e por Slack para #plantao"."""
    como = "Sozinho" if envio["sozinho"] else "Na sua fila, para você enviar"
    partes = [
        f"por {NOMES[item['ferramenta']]} para {destino_como_exibir(item['ferramenta'], item['destino'], endereco_inteiro)}"
        for item in envio["destinos"]
    ]
    para = ", ".join(partes[:-2] + [" e ".join(partes[-2:])])
    ressalva = " (mesmo depois de ler conteúdo de terceiros)" if envio["liberar_texto_de_terceiros"] else ""
    return f"{como}, {para}{ressalva}"


def enviar_sozinhas(envio, execucao_id, usuario, antes_de_enviar=None):
    """Confirma em nome do dono as prévias da execução que passam em todas as travas; as outras ficam na fila.

    Sai no máximo uma prévia por destino fixado (várias ferramentas e vários destinos por ferramenta, cada um uma vez):
    uma segunda prévia para o mesmo destino espera na fila. `antes_de_enviar(ferramenta)` roda antes de cada envio e
    pode levantar para impedi-lo (o back-end grava o evento de auditoria aí: sem rastro, nada sai). Devolve um
    `EnvioFeito` por tentativa."""
    if not envio.sozinho or not envio.destinos:
        return []
    leu_terceiros = leitura_de_terceiros.leu_desde(usuario.id_usuario, envio.inicio)
    if leu_terceiros and not envio.liberar_texto_de_terceiros:
        return []
    feitos = []
    tentados = set()
    for confirmacao_id, ferramenta, destino, com_dado_sensivel in confirmacoes.previas_da_execucao_para_envio(
        execucao_id, usuario.id_usuario
    ):
        fixado = _destino_fixado(envio, ferramenta, destino)
        if fixado is None or com_dado_sensivel:
            continue
        chave = (ferramenta, fixado.strip().casefold())
        if chave in tentados:
            continue
        tentados.add(chave)
        if antes_de_enviar is not None:
            try:
                antes_de_enviar(ferramenta)
            except Exception as erro:  # noqa: BLE001 (sem rastro, nada sai: a prévia fica na fila e só o tipo vai ao log)
                logger.error("envio sozinho não autorizado: ferramenta=%s tipo=%s", ferramenta, type(erro).__name__)
                break
        resultado = confirmacoes.confirmar(confirmacao_id, usuario, destinatario_conferido=True, endereco_digitado=fixado)
        feitos.append(
            EnvioFeito(
                ferramenta,
                destino_como_exibir(ferramenta, fixado),
                resultado.get("mensagem") or "",
                resultado.get("status") == "ok",
            )
        )
    return feitos


def _mesmo_destino(destino, fixado):
    return isinstance(destino, str) and destino.strip().casefold() == fixado.strip().casefold()


def _destino_fixado(envio, ferramenta, destino):
    """O destino fixado (na grafia fixada) que o `destino` da prévia repete exatamente; None se nenhum."""
    return next((fixado for fixado in envio.destinos.get(ferramenta, ()) if _mesmo_destino(destino, fixado)), None)


def instrucao_para_o_agente(envio):
    """O parágrafo que o back-end soma ao aviso da execução agendada: como pedir o envio para cada destino fixado.

    Sem destino fixado devolve texto vazio. O endereço de e-mail não aparece: só o marcador (numerado, se há vários)."""
    if not envio or not envio.destinos:
        return ""
    linhas = []
    emails = envio.destinos.get(FERRAMENTA_EMAIL, ())
    if len(emails) == 1:
        linhas.append(
            f"- Para enviar por e-mail, leia comunicacao/enviar_email e use enviar_email com endereco = {DESTINATARIO_DA_AUTOMACAO}."
        )
    elif emails:
        marcadores = ", ".join(marcador_do_email(numero) for numero in range(1, len(emails) + 1))
        linhas.append(
            f"- Para enviar por e-mail, leia comunicacao/enviar_email e use enviar_email uma vez com cada endereco: {marcadores}."
        )
    for ferramenta, ficha, acao, parametro in (
        (FERRAMENTA_SLACK, "enviar_mensagem_slack", "publicar no Slack", "canal"),
        (FERRAMENTA_TELEGRAM, "enviar_aviso_telegram", "avisar no Telegram", "chat"),
    ):
        destinos = envio.destinos.get(ferramenta, ())
        if len(destinos) == 1:
            linhas.append(f"- Para {acao}, leia comunicacao/{ficha} e use {ficha} com {parametro} = {destinos[0]}.")
        elif destinos:
            linhas.append(
                f"- Para {acao}, leia comunicacao/{ficha} e use {ficha} uma vez com cada {parametro}: {', '.join(destinos)}."
            )
    saida = (
        "O envio fica pronto na hora e sai sozinho quando você terminar, se o texto não tiver dado sensível."
        if envio.sozinho
        else "O envio fica como prévia na fila do dono, que decide se envia."
    )
    passos_de_envio = len(envio.destinos) + sum(len(destinos) for destinos in envio.destinos.values())  # fichas + usos
    guardar = (
        "os dois últimos para ler a ficha da ferramenta de envio e usá-la"
        if passos_de_envio == 2
        else f"os {passos_de_envio} últimos para ler a ficha de cada ferramenta de envio e usar cada uma uma vez por destino"
    )
    return (
        "Destinos desta automação (não use outro):\n"
        + "\n".join(linhas)
        + f"\n{saida} Mande uma só mensagem por destino."
        + f" Você tem poucos passos: consulte só o que o pedido precisa e guarde {guardar}."
    )
