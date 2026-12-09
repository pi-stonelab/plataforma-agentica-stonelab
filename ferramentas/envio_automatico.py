"""Envio sem clique das automações: o que sai sozinho, para onde e com quais travas.

Uma automação roda sem ninguém olhando e, por padrão, deixa cada envio como prévia na fila "Aguardando você". O dono pode
escolher que o envio saia sozinho, mas só para o destino que ele fixou ao criar a automação: um endereço digitado, um canal
do Slack ou um chat do Telegram, os dois últimos da lista que a plataforma libera. As travas:

- o destino que o agente pediu tem de ser exatamente o fixado; qualquer outro fica na fila;
- texto com dado que a máscara escondeu, ou com código de lojista, fica na fila;
- se a execução leu conteúdo de terceiros (Slack, Gmail, Drive, Jira), o texto fica na fila, a menos que o dono tenha
  liberado isso para esta automação;
- no máximo um envio por ferramenta em cada execução;
- o teto de e-mails por pessoa (`limite_de_envios`) e as conferências de `confirmacoes.confirmar` valem como sempre.

O endereço fixado nunca chega ao modelo: o agente escreve `DESTINATARIO_DA_AUTOMACAO` no lugar dele e `enviar_email` troca
pelo endereço na hora de montar a prévia. Quem liga isto à agenda é o back-end (`com_envio` em volta do turno e
`enviar_sozinhas` depois dele).
"""

import logging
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
MENSAGEM_SEM_ENDERECO_FIXADO = (
    "Esta automação não tem um e-mail de destino fixado. Nada foi enviado: deixe a prévia sem enviar e diga isso no FINAL."
)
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
    """O que uma execução pode enviar sozinha. `destinos` é `{ferramenta: destino fixado}`."""

    destinos: dict
    sozinho: bool = False
    liberar_texto_de_terceiros: bool = False
    inicio: float = field(default_factory=lambda: leitura_de_terceiros.agora())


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


def endereco_da_automacao(endereco):
    """O endereço fixado, se `endereco` é o marcador; qualquer outro valor volta como veio.

    Marcador sem endereço fixado recusa: a prévia não pode sair com o marcador no lugar do destinatário."""
    if not isinstance(endereco, str) or endereco.strip().casefold() != DESTINATARIO_DA_AUTOMACAO:
        return endereco
    envio = _EM_CURSO.get()
    fixado = envio.destinos.get(FERRAMENTA_EMAIL) if envio else None
    if fixado is None:
        raise ErroFerramenta("parametro_invalido", MENSAGEM_SEM_ENDERECO_FIXADO)
    return fixado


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


def envio_do_pedido(modo, enviar_por, enviar_para):
    """O `envio` de uma automação ({sozinho, liberar_texto_de_terceiros, destinos}) a partir do que a conversa decidiu,
    ou None se nada foi dito. O destino sai validado. Levanta `DestinoInvalido`."""
    modo, enviar_por, enviar_para = (valor.strip() if isinstance(valor, str) else "" for valor in (modo, enviar_por, enviar_para))
    if not (modo or enviar_por or enviar_para):
        return None
    if modo and modo not in MODOS:
        raise DestinoInvalido(MENSAGEM_MODO_DESCONHECIDO)
    ferramenta = CANAIS.get(enviar_por.casefold().replace("-", ""))
    if ferramenta is None:
        raise DestinoInvalido(MENSAGEM_CANAL_DESCONHECIDO)
    if not enviar_para:
        raise DestinoInvalido(MENSAGEM_SEM_DESTINO)
    modo = modo or MODO_FILA
    return {
        "sozinho": modo != MODO_FILA,
        "liberar_texto_de_terceiros": modo == MODO_SOZINHO_COM_TERCEIROS,
        "destinos": [{"ferramenta": ferramenta, "destino": validar_destino(ferramenta, enviar_para)}],
    }


def descrever_envio(envio, endereco_inteiro=False):
    """O envio numa frase para o cartão e para a tela: "Sozinho, por e-mail, para p***@gmail.com"."""
    como = "Sozinho" if envio["sozinho"] else "Na sua fila, para você enviar"
    para = "; ".join(
        f"{NOMES[item['ferramenta']]} para {destino_como_exibir(item['ferramenta'], item['destino'], endereco_inteiro)}"
        for item in envio["destinos"]
    )
    ressalva = " (mesmo depois de ler conteúdo de terceiros)" if envio["liberar_texto_de_terceiros"] else ""
    return f"{como}, por {para}{ressalva}"


def enviar_sozinhas(envio, execucao_id, usuario, antes_de_enviar=None):
    """Confirma em nome do dono as prévias da execução que passam em todas as travas; as outras ficam na fila.

    `antes_de_enviar(ferramenta)` roda antes de cada envio e pode levantar para impedi-lo (o back-end grava o evento de
    auditoria aí: sem rastro, nada sai). Devolve um `EnvioFeito` por tentativa."""
    if not envio.sozinho or not envio.destinos:
        return []
    leu_terceiros = leitura_de_terceiros.leu_desde(usuario.id_usuario, envio.inicio)
    if leu_terceiros and not envio.liberar_texto_de_terceiros:
        return []
    feitos = []
    tentadas = set()
    for confirmacao_id, ferramenta, destino, com_dado_sensivel in confirmacoes.previas_da_execucao_para_envio(
        execucao_id, usuario.id_usuario
    ):
        fixado = envio.destinos.get(ferramenta)
        if fixado is None or ferramenta in tentadas or com_dado_sensivel or not _mesmo_destino(destino, fixado):
            continue
        tentadas.add(ferramenta)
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


def instrucao_para_o_agente(envio):
    """O parágrafo que o back-end soma ao aviso da execução agendada: como pedir o envio para o destino fixado.

    Sem destino fixado devolve texto vazio. O endereço de e-mail não aparece: só o marcador."""
    if not envio or not envio.destinos:
        return ""
    linhas = []
    if FERRAMENTA_EMAIL in envio.destinos:
        linhas.append(
            f"- Para enviar por e-mail, leia comunicacao/enviar_email e use enviar_email com endereco = {DESTINATARIO_DA_AUTOMACAO}."
        )
    if FERRAMENTA_SLACK in envio.destinos:
        linhas.append(
            f"- Para publicar no Slack, leia comunicacao/enviar_mensagem_slack e use enviar_mensagem_slack com canal = {envio.destinos[FERRAMENTA_SLACK]}."
        )
    if FERRAMENTA_TELEGRAM in envio.destinos:
        linhas.append(
            f"- Para avisar no Telegram, leia comunicacao/enviar_aviso_telegram e use enviar_aviso_telegram com chat = {envio.destinos[FERRAMENTA_TELEGRAM]}."
        )
    saida = (
        "O envio fica pronto na hora e sai sozinho quando você terminar, se o texto não tiver dado sensível."
        if envio.sozinho
        else "O envio fica como prévia na fila do dono, que decide se envia."
    )
    return (
        "Destinos desta automação (não use outro):\n"
        + "\n".join(linhas)
        + f"\n{saida} Mande uma só mensagem por destino."
        + " Você tem poucos passos: consulte só o que o pedido precisa e guarde os dois últimos para ler a ficha da ferramenta de envio e usá-la."
    )
