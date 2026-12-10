"""Agente de atendimento: um turno de conversa por chamada de `rodar_turno`.

O back-end entrega o funcionário já validado, a lista de ferramentas do agente e o `chamar_modelo`.
O agente não conhece banco, login nem a camada de acesso ao agente (`seguranca/`). O modo terminal
(modelo direto e diretório de funcionários do mock) fica em `agentes/terminal.py`, fora do motor.
"""

import inspect
import json
import logging
import math
import re
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from ferramentas import catalogo

logger = logging.getLogger("agente_atendimento")
logger.addHandler(logging.NullHandler())  # quem usa o agente decide para onde vão os logs

# ---------- CONFIGURAÇÃO ----------
MAX_PASSOS = 50         # a KAN-38 previa 10; o grupo subiu para 50: passar disso sem terminar interrompe o turno
MAX_REPETICOES = 3      # KAN-38: mesma ferramenta e mesmos argumentos 3 vezes seguidas = loop
MAX_CHARS_MD = 6000     # limite de texto de cada leitura e de cada resultado enviado ao modelo
MAX_TURNOS_HISTORICO = 10  # quantos pares pergunta/resposta anteriores entram no prompt
MAX_CHARS_PERGUNTA = 4000  # a pergunta do funcionário é cortada aqui (BAIXO-4 da auditoria A1-A3)
# Prazo total de um turno, em segundos. SEM FONTE: não vem de requisito nem de medição; é um valor
# escolhido para a demo (até 10 chamadas a um modelo local de 27B). Troque por turno com
# `contexto["segundos_por_turno"]` e revise depois de medir com o modelo real.
SEGUNDOS_POR_TURNO = 300
# Teto do prazo vindo do contexto (BAIXO-7 da auditoria C): acima disso (ex.: 1e308) volta ao padrão.
# SEM FONTE: pouco mais de três vezes o padrão, escolhido para impedir um turno sem prazo na prática.
SEGUNDOS_MAXIMOS_POR_TURNO = 1000
# Teto de passos vindo do contexto. SEM FONTE: o mesmo valor do MAX_PASSOS, escolhido para impedir um turno sem fim na
# prática. Só quem roda sem ninguém esperando a resposta (as automações) passa `contexto["max_passos"]`; o chat e o
# terminal seguem em MAX_PASSOS. A repetição (MAX_REPETICOES) e o prazo do turno continuam valendo.
PASSOS_MAXIMOS_POR_TURNO = MAX_PASSOS

NOME_EMPRESA = "Stone"
AGENTE_ID = "agente_atendimento"

# Ferramentas que este agente pode usar: as de atendimento ao lojista (decisão F1 em docs/decisoes.md). O catálogo
# ainda confere o cargo, a área, a categoria de dado e a carteira de quem usa (DOC-MOCK §8.2): lista de agente não
# é permissão. Ficam de fora os indicadores gerenciais, o dicionário de dados, Jira, Slack, Telegram e a agenda,
# planilhas e documentos do Google ou da Microsoft (o agente geral tem todas), e o que é de outro papel
# (`aprovar_acordo`, `reprocessar_liquidacao`). `test_agente_atendimento_ferramentas.py` classifica cada ferramenta do
# catálogo: ferramenta nova precisa de decisão (entra aqui ou na lista de fora do teste).
# [A FAZER (Christopher e Isack, agentes, KAN-55): ler esta lista da configuração do agente]
FERRAMENTAS_DO_AGENTE = (
    # o lojista: cadastro, contatos, identidade, chamados, conversas e dúvidas frequentes
    "buscar_clientes",
    "listar_clientes",
    "resumir_carteira",
    "consultar_cliente",
    "consultar_contatos_lojista",
    "verificar_identidade_contato",
    "listar_chamados_cliente",
    "listar_chamados_abertos",
    "consultar_chamado",
    "consultar_historico_contato",
    "consultar_base_conhecimento",
    "buscar_emails",
    # vendas, depósitos, agenda de recebíveis, faturas, acordos e contestações
    "consultar_transacoes_cliente",
    "consultar_liquidacoes_cliente",
    "listar_liquidacoes_com_falha",
    "conferir_liquidacoes",
    "consultar_agenda_recebiveis",
    "consultar_saldo_agenda",
    "listar_faturas_em_atraso",
    "listar_acordos",
    "listar_contestacoes_cliente",
    "consultar_taxa_contestacao_cliente",
    # contas
    "calcular_multa_atraso",
    "calcular_parcelas",
    "simular_antecipacao",
    "consultar_endereco_cep",
    "consultar_cotacao_moeda",
    # escritas, todas em duas fases (o agente monta a prévia e quem pediu confirma fora dele, KAN-52, passo 7)
    "abrir_chamado",
    "adicionar_nota_chamado",
    "atualizar_situacao_chamado",
    "registrar_pedido_antecipacao",
    "executar_antecipacao",
    "registrar_acordo",
    "enviar_email",
    # anexos do chat e arquivo para baixar; pedido de ferramenta nova
    "ler_arquivo_anexado",
    "entregar_arquivo",
    "solicitar_ferramenta_ausente",
)

# ---------- PROTOCOLO DO AGENTE ----------
SISTEMA = """Você é um assistente interno da {EMPRESA}. Ajuda funcionários a consultar dados e fazer cálculos usando ferramentas, com educação, clareza e sem inventar informações.

A cada passo, responda EXATAMENTE neste formato:

PENSAMENTO: <uma ou duas frases explicando seu raciocínio>
<UMA ação da lista abaixo>

Ações disponíveis (use apenas UMA por resposta):
LER: <caminho>   (vazio lê o índice, com as áreas e a lista de ferramentas liberadas, cada uma como area/nome: primeira frase; uma ferramenta, como financeiro/calcular_multa_atraso, mostra a descrição e os parâmetros; uma área, como financeiro, só serve para comparar ferramentas parecidas)
USAR: <nome_da_ferramenta> | <argumentos em JSON, em uma única linha>
PERGUNTAR: <pergunta ao funcionário>
FINAL: <resposta final ao funcionário>

Regras de trabalho (siga esta ordem):
1. Ao receber um pedido, use LER com o caminho vazio para ver o índice.
2. Escolha a ferramenta na lista do índice e leia a ficha dela direto (LER: <area>/<ferramenta>), sem passar pela área. Só assim você saberá como ela funciona.
3. Só use USAR em uma ferramenta que você já leu. Use exatamente os parâmetros descritos nela.
4. Se faltar um dado (ex.: o código do cliente) ou algo estiver ambíguo, use PERGUNTAR. Nunca chute.
5. Se nenhuma ferramenta servir ao pedido, diga isso no FINAL, cite só as ferramentas que você viu e sugira a mais próxima. Antes de encerrar, use PERGUNTAR para oferecer o registro de um pedido de ferramenta nova. Se o funcionário aceitar, leia e use plataforma/solicitar_ferramenta_ausente e informe só o código do pedido, sem prometer aviso, prazo ou resposta de ninguém.
6. Se uma ferramenta devolver permissao_negada, ou se um caminho não for encontrado, diga no FINAL que você não tem acesso a isso. Não sugira outro jeito de obter o mesmo dado e nunca peça ao funcionário que adivinhe nomes de ferramentas.
7. Se a ferramenta devolver erro de parâmetro ou "não encontrado" para um dado (ex.: cliente inexistente), corrija o que for seu ou use PERGUNTAR. Nunca invente dados de clientes, valores ou prazos; use somente o que as ferramentas devolverem.
8. A data de hoje vem antes da pergunta do funcionário; não use outra. Ao citar uma cotação, uma consulta ou um valor que depende do dia, diga sempre a data a que ele se refere (a que a ferramenta devolveu) e não só "hoje".
9. Se o índice tiver uma ferramenta que agenda tarefas e o pedido for para mais tarde ou para repetir ("daqui a 5 minutos", "amanhã às 9h", "toda segunda"), não faça o pedido agora: leia a ficha dessa ferramenta e use-a. Se faltar o horário, use PERGUNTAR.
10. Nunca escreva "Observação:" você mesmo; o sistema a fornecerá."""
SISTEMA = SISTEMA.replace("{EMPRESA}", NOME_EMPRESA)
# O modelo deve parar aqui, senão inventa o resultado da ferramenta. Todo `chamar_modelo` (inclusive o
# `LLMClient` do back-end e o `chamar_llm` do terminal) precisa passar isto como "stop" ao Ollama.
PARADA_DO_MODELO = "Observação:"

MODELO_MENSAGEM_LIMITE_PASSOS = (
    "Não consegui concluir a consulta em {passos} passos. "
    "Tente reformular o pedido ou abra um chamado interno."
)
MENSAGEM_LIMITE_PASSOS = MODELO_MENSAGEM_LIMITE_PASSOS.format(passos=MAX_PASSOS)
MENSAGEM_REPETICAO = (
    "Interrompi a consulta: repeti a mesma ferramenta com os mesmos dados "
    f"{MAX_REPETICOES} vezes seguidas. Tente reformular o pedido ou abra um chamado interno."
)
MENSAGEM_MODELO_INDISPONIVEL = (
    "O modelo está indisponível no momento. Tente novamente em instantes ou abra um chamado interno."
)
MENSAGEM_LIMITE_TEMPO = (
    "Não consegui concluir a consulta no tempo previsto para um atendimento. "
    "Tente reformular o pedido ou abra um chamado interno."
)

# Encontra a primeira ação escrita pelo modelo (ignora qualquer coisa inventada depois dela).
ACAO_RE = re.compile(r"^\s*(LER|USAR|PERGUNTAR|FINAL)\b[ \t]*:?[ \t]*", flags=re.MULTILINE)


class ModeloIndisponivel(Exception):
    """O modelo não respondeu (conexão, timeout, resposta ilegível). A mensagem é sempre genérica:
    ela nunca leva o endereço do modelo. Quem chama o modelo pode levantar esta exceção, mas o
    motor trata qualquer `Exception` do `chamar_modelo` do mesmo jeito (veja `parar_por_modelo`)."""


# ---------- RESULTADO DE UM TURNO ----------
@dataclass
class Turno:
    """O que o back-end recebe de volta.

    tipo: "final" (resposta pronta), "pergunta" (o agente precisa de um dado do funcionário)
    ou "limite" (`motivo` diz qual: "max_passos" e "repeticao" são da KAN-38; "tempo" é o prazo
    do turno; "modelo_indisponivel" é o modelo que não respondeu).
    trajetoria: só ação + nome/caminho + status; nunca argumentos, dados ou textos do funcionário.
    estado: dicionário JSON para o próximo turno, depois de uma "pergunta".
    """

    resposta: str
    tipo: str
    trajetoria: list[str] = field(default_factory=list)
    estado: dict = field(default_factory=dict)
    motivo: str | None = None


# Forma de um caminho do catálogo ("area" ou "area/ferramenta"). É só o primeiro filtro: o que vai
# para o log e a trajetória ainda precisa ser um nome que existe no catálogo (`_alvo_seguro`).
CAMINHO_SEGURO_RE = re.compile(r"^[a-z0-9_]+(?:/[a-z0-9_]+)?$")
# execucao_id e agente_id vêm de fora e vão para o log: só letras, dígitos, "_" e "-" (sem quebra de linha).
IDENTIFICADOR_SEGURO_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


# ---------- ESTADO DE UM ATENDIMENTO ----------
class Atendimento:
    def __init__(self, usuario, ferramentas_do_agente, execucao_id, agente_id, estado=None):
        self.usuario = usuario
        self.ferramentas_do_agente = tuple(ferramentas_do_agente)
        self.execucao_id = execucao_id
        self.agente_id = agente_id
        self.indice_lido = False
        self.lidas = set()          # ferramentas cuja descrição já foi lida e estava liberada
        self.caminhos_lidos = []    # os mesmos caminhos, na ordem, para guardar no estado
        self.descricoes_retomadas = []
        self._retomar(estado)

    def _retomar(self, estado):
        """Refaz as travas de um turno anterior. O estado é só uma dica: cada caminho é relido
        no catálogo, que confere de novo o que está liberado agora para este funcionário."""
        if not isinstance(estado, dict) or estado.get("indice_lido") is not True:
            return
        self.indice_lido = True
        caminhos = estado.get("ferramentas_lidas")
        for caminho in caminhos[:20] if isinstance(caminhos, list) else []:
            texto, _ = self.ler(caminho) if isinstance(caminho, str) else ("", "")
            if caminho in self.caminhos_lidos:
                self.descricoes_retomadas.append(f"[{caminho}]\n{texto}")

    def estado(self):
        """Estado para o próximo turno. `indice_lido` só economiza o passo de reler o índice: quem
        forja um estado com ele verdadeiro pula esse passo e nada mais, porque a autorização é
        refeita no catálogo a cada caminho (BAIXO-1 da auditoria B)."""
        return {"indice_lido": self.indice_lido, "ferramentas_lidas": list(self.caminhos_lidos)}

    def ler(self, caminho):
        caminho = caminho.strip()
        if caminho and not self.indice_lido:
            return "erro: leia primeiro o índice (LER com o caminho vazio).", "bloqueado: índice não lido"
        if caminho and not CAMINHO_SEGURO_RE.match(caminho):
            return catalogo.MENSAGEM_INDISPONIVEL, "caminho não encontrado ou não liberado"
        texto = catalogo.ler(caminho, self.usuario, self.ferramentas_do_agente)[:MAX_CHARS_MD]
        if texto == catalogo.MENSAGEM_INDISPONIVEL:
            return texto, "caminho não encontrado ou não liberado"
        if not caminho:
            self.indice_lido = True
            return texto, "índice lido"
        nome = caminho.split("/")[-1]
        liberadas = catalogo.ferramentas_liberadas(self.usuario, self.ferramentas_do_agente)
        if nome in liberadas:
            self.lidas.add(nome)
            if caminho not in self.caminhos_lidos:
                self.caminhos_lidos.append(caminho)
        return texto, f"'{caminho}' lido"

    def usar(self, nome, argumentos_texto, passo):
        contexto = {"agente_id": self.agente_id, "execucao_id": self.execucao_id, "passo": passo}
        if nome not in self.lidas:
            # MED-2 da auditoria B: a recusa também deixa registro (sem argumentos nem dados).
            catalogo.registrar_bloqueio(nome, self.usuario, contexto, "agente")
            return "erro: leia a ferramenta (LER: <area>/<ferramenta>) antes de usá-la.", "bloqueado: ferramenta não lida"
        try:
            args = json.loads(argumentos_texto)
            if not isinstance(args, dict):
                raise TypeError("os argumentos devem ser um objeto JSON")
        except (ValueError, TypeError, RecursionError) as e:  # RecursionError: JSON aninhado demais
            return f"erro: argumentos inválidos ({e}).", "argumentos inválidos"

        resultado = catalogo.executar(nome, args, self.usuario, self.ferramentas_do_agente, contexto)
        texto = json.dumps(resultado, ensure_ascii=False, default=str)[:MAX_CHARS_MD]
        resumo = resultado["status"] if resultado["tipo_erro"] is None else resultado["tipo_erro"]
        return texto, f"'{nome}' executada: {resumo}"


# ---------- O PROMPT DO TURNO ----------
def montar_prompt(pergunta, historico, atendimento):
    """Conversa anterior + (se houver) o que já foi lido + a mensagem atual."""
    partes = []
    anteriores = [(str(p)[:MAX_CHARS_MD], str(r)[:MAX_CHARS_MD]) for p, r in historico]
    if anteriores:
        linhas = []
        for dita, respondida in anteriores[-MAX_TURNOS_HISTORICO:]:
            linhas += [f"Funcionário: {dita}", f"Assistente: {respondida}"]
        partes.append("Conversa anterior (do mais antigo ao mais recente):\n" + "\n".join(linhas))
    if atendimento.indice_lido:
        aviso = "Nota do sistema: neste atendimento você já leu o índice de áreas; não precisa relê-lo."
        if atendimento.descricoes_retomadas:
            aviso += (
                " Você também já leu as ferramentas abaixo e pode usar USAR nelas direto:\n\n"
                + "\n\n".join(atendimento.descricoes_retomadas)
            )
        partes.append(aviso)
    texto = pergunta if isinstance(pergunta, str) else str(pergunta)
    if len(texto) > MAX_CHARS_PERGUNTA:
        logger.info("pergunta cortada tamanho=%d limite=%d", len(texto), MAX_CHARS_PERGUNTA)
        texto = texto[:MAX_CHARS_PERGUNTA] + " [pergunta cortada pelo sistema]"
    partes.append(catalogo.data_de_hoje())  # o modelo não tem relógio: sem isso ele chuta o dia
    partes.append(f"Pergunta do funcionário: {texto}")
    return "\n\n".join(partes)


def _nomes_do_catalogo():
    """Áreas e ferramentas que existem no catálogo: os únicos nomes que podem ir para o log."""
    return catalogo.nomes_e_areas()


def _alvo_seguro(texto):
    """Caminho/nome para trajetória e log. Só passa o que existe no catálogo; o resto, mesmo
    parecido com um caminho (um CPF sem pontos, por exemplo), vira um marcador (MED-3)."""
    nomes = _nomes_do_catalogo()
    if CAMINHO_SEGURO_RE.match(texto) and all(parte in nomes for parte in texto.split("/")):
        return texto
    return "<desconhecido>"


def _identificador_seguro(valor, padrao):
    """`valor` se tem a forma de um identificador (ver IDENTIFICADOR_SEGURO_RE); senão `padrao`."""
    texto = str(valor) if valor else ""
    return texto if IDENTIFICADOR_SEGURO_RE.match(texto) else padrao


def _assinatura(nome, argumentos_texto):
    """Identifica 'mesma ferramenta, mesmos argumentos' sem guardar nem logar o conteúdo."""
    try:
        argumentos = json.dumps(json.loads(argumentos_texto), sort_keys=True)
    except (ValueError, RecursionError):
        argumentos = argumentos_texto.strip()
    return nome, argumentos


# ---------- O TURNO DO AGENTE ----------
class Rodada:
    """O que muda durante um turno: trajetória e contagem de repetições. Cada `tratar_*` roda
    uma ação e devolve (observação, resumo, alvo) para o passo seguinte, ou um `Turno` que encerra."""

    def __init__(self, atendimento, execucao_id, agente_id):
        self.atendimento = atendimento
        self.execucao_id = execucao_id
        self.agente_id = agente_id
        self.trajetoria = []
        self.ultima_assinatura = None
        self.repeticoes = 0

    def terminar(self, resposta, tipo, motivo=None):
        logger.info(
            "turno encerrado execucao_id=%s agente_id=%s tipo=%s motivo=%s passos=%d",
            self.execucao_id, self.agente_id, tipo, motivo, len(self.trajetoria),
        )
        return Turno(resposta, tipo, self.trajetoria, self.atendimento.estado(), motivo)

    def tratar_formato_invalido(self, passo):
        logger.info("passo=%d execucao_id=%s resposta fora do formato", passo, self.execucao_id)
        self.trajetoria.append(f"Passo {passo}: resposta fora do formato")
        return "formato inválido: use PENSAMENTO + uma das ações (LER, USAR, PERGUNTAR, FINAL)."

    def tratar_final(self, passo, final):
        if not self.atendimento.indice_lido:
            obs = "erro: antes de responder, consulte as ferramentas com LER."
            return obs, "bloqueado: FINAL sem consultar o índice", ""
        if not final:
            return "erro: FINAL vazio.", "FINAL vazio", ""
        self.trajetoria.append(f"Passo {passo}: resposta final entregue")
        logger.info("passo=%d execucao_id=%s acao=FINAL", passo, self.execucao_id)
        return self.terminar(final, "final")

    def tratar_ler(self, primeira_linha):
        obs, resumo = self.atendimento.ler(primeira_linha)
        alvo = _alvo_seguro(primeira_linha) if primeira_linha else "índice"
        return obs, resumo, alvo

    def tratar_usar(self, passo, primeira_linha):
        partes = re.match(r"^(?:[a-z0-9_]+/)?([a-z0-9_]+)\s*\|\s*(.*)$", primeira_linha)
        if not partes:
            return "erro: use 'USAR: <ferramenta> | <json>'.", "USAR em formato inválido", ""
        nome, args = partes.group(1), partes.group(2)
        if self._repetiu(nome, args) >= MAX_REPETICOES:  # KAN-38: para antes de executar a 3ª vez
            return self._parar_por_repeticao(passo, nome)
        obs, resumo = self.atendimento.usar(nome, args, passo)
        return obs, resumo, _alvo_seguro(nome)

    def _repetiu(self, nome, args):
        """Quantas vezes seguidas esta mesma ferramenta com os mesmos argumentos apareceu.

        Limitação conhecida (KAN-69, A-11, aceita): alternar A, B, A, B zera a contagem a cada
        troca e não aciona esta regra; só o teto de MAX_PASSOS e o prazo do turno param esse laço.
        """
        assinatura = _assinatura(nome, args)
        self.repeticoes = self.repeticoes + 1 if assinatura == self.ultima_assinatura else 1
        self.ultima_assinatura = assinatura
        return self.repeticoes

    def _parar_por_repeticao(self, passo, nome):
        self.trajetoria.append(
            f"Passo {passo}: USAR -> limite: mesma ferramenta e mesmos argumentos "
            f"{MAX_REPETICOES} vezes seguidas"
        )
        logger.warning(
            "passo=%d execucao_id=%s acao=USAR ferramenta=%s repeticao=%d",
            passo, self.execucao_id, _alvo_seguro(nome), self.repeticoes,
        )
        return self.terminar(MENSAGEM_REPETICAO, "limite", "repeticao")

    def parar_por_tempo(self, passo):
        """O prazo do turno acabou: nenhuma ação a partir daqui, nem a resposta que estiver pendente."""
        self.trajetoria.append(f"Passo {passo}: limite: tempo do turno esgotado")
        logger.warning("passo=%d execucao_id=%s limite de tempo do turno", passo, self.execucao_id)
        return self.terminar(MENSAGEM_LIMITE_TEMPO, "limite", "tempo")

    def parar_por_modelo(self, passo, erro):
        """O `chamar_modelo` levantou uma exceção. Só o TIPO dela vai para o log: a mensagem de
        uma exceção de rede costuma trazer a URL do modelo, e a URL nunca sai daqui (BAIXO-2)."""
        self.trajetoria.append(f"Passo {passo}: modelo indisponível")
        logger.warning(
            "passo=%d execucao_id=%s modelo indisponivel tipo_erro=%s",
            passo, self.execucao_id, type(erro).__name__,
        )
        return self.terminar(MENSAGEM_MODELO_INDISPONIVEL, "limite", "modelo_indisponivel")

    def tratar_perguntar(self, passo, primeira_linha):
        """Encerra o turno; o funcionário responde no turno seguinte."""
        if not primeira_linha:
            return "erro: PERGUNTAR vazio.", "PERGUNTAR vazio", ""
        self.trajetoria.append(f"Passo {passo}: PERGUNTAR -> aguardando o funcionário")
        logger.info("passo=%d execucao_id=%s acao=PERGUNTAR", passo, self.execucao_id)
        return self.terminar(primeira_linha, "pergunta")

    def tratar(self, passo, acao, resto, primeira_linha):
        if acao == "FINAL":
            return self.tratar_final(passo, resto.strip())
        if acao == "LER":
            return self.tratar_ler(primeira_linha)
        if acao == "USAR":
            return self.tratar_usar(passo, primeira_linha)
        return self.tratar_perguntar(passo, primeira_linha)


def _segundos_do_turno(contexto):
    """`contexto["segundos_por_turno"]` se for um número positivo, finito e até o teto; senão o padrão."""
    valor = contexto.get("segundos_por_turno")
    if isinstance(valor, bool) or not isinstance(valor, int | float):
        return SEGUNDOS_POR_TURNO
    dentro_do_limite = math.isfinite(valor) and 0 < valor <= SEGUNDOS_MAXIMOS_POR_TURNO
    return valor if dentro_do_limite else SEGUNDOS_POR_TURNO


def _passos_do_turno(contexto):
    """`contexto["max_passos"]` se for um inteiro de 1 até o teto; senão MAX_PASSOS (o limite da KAN-38)."""
    valor = contexto.get("max_passos")
    if isinstance(valor, bool) or not isinstance(valor, int):
        return MAX_PASSOS
    return valor if 1 <= valor <= PASSOS_MAXIMOS_POR_TURNO else MAX_PASSOS


def _aceita_tempo_limite(chamar_modelo):
    """True se o `chamar_modelo` declara o parâmetro `tempo_limite` (em segundos)."""
    try:
        return "tempo_limite" in inspect.signature(chamar_modelo).parameters
    except (TypeError, ValueError):
        return False


def _aceita_prompt_de_sistema(chamar_modelo):
    """False se o `chamar_modelo` é do formato `(prompt)`, como o de `LLMClient.como_chamar_modelo`.

    Esse formato já traz o prompt de sistema dentro dele. Sem como descobrir a assinatura, vale o
    formato `(prompt_sistema, prompt)`.
    """
    try:
        parametros = list(inspect.signature(chamar_modelo).parameters.values())
    except (TypeError, ValueError):
        return True
    if any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in parametros):
        return True
    posicionais = [
        p for p in parametros
        if p.name != "tempo_limite"
        and p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    return len(posicionais) >= 2


def _separar_acao(resposta, encontro):
    """Da resposta do modelo tira (ação, resto depois dela, primeira linha do resto)."""
    resto = resposta[encontro.end():]
    primeira_linha = resto.splitlines()[0].strip() if resto.strip() else ""
    return encontro.group(1), resto, primeira_linha


def rodar_turno(
    pergunta: str,
    usuario,
    ferramentas_do_agente: Sequence[str],
    chamar_modelo: Callable[..., str],
    historico: Sequence[tuple[str, str]] = (),
    estado: dict | None = None,
    contexto: dict | None = None,
    prompt_sistema: str = SISTEMA,
    relogio: Callable[[], float] = time.monotonic,
) -> Turno:
    """Roda um turno: até MAX_PASSOS chamadas ao modelo (ou `contexto["max_passos"]`) e devolve um `Turno`.

    `chamar_modelo(prompt_sistema, prompt)` devolve o texto do modelo. O prompt de sistema (o
    protocolo LER/USAR/PERGUNTAR/FINAL) vai a cada chamada; assim qualquer cliente de modelo serve.
    Também vale `chamar_modelo(prompt)`, o formato de `LLMClient.como_chamar_modelo(sistema=SISTEMA)`:
    o prompt de sistema já está dentro dele e o motor não o repete.
    `historico`: pares (mensagem do funcionário, resposta do agente) dos turnos anteriores.
    `estado`: o `Turno.estado` do turno anterior, quando ele terminou em "pergunta"; sem ele
    (conversa nova) o agente precisa ler o índice e as ferramentas de novo.
    `contexto`: pode trazer `execucao_id` (senão gera um), `agente_id`, `segundos_por_turno` e `max_passos`.
    `relogio` devolve segundos (monótonos); os testes injetam um relógio falso.
    O turno tem prazo total (SEGUNDOS_POR_TURNO): passou dele, termina em "limite" com motivo "tempo".
    Se o `chamar_modelo` declarar o parâmetro `tempo_limite`, recebe nele o tempo que sobra do turno
    (em segundos) para usar como timeout; sem o parâmetro, o prazo só é conferido entre as chamadas.
    Nenhum argumento de ferramenta, dado devolvido ou texto do funcionário vai para log ou trajetória.
    """
    contexto = contexto if isinstance(contexto, dict) else {}
    execucao_id = _identificador_seguro(contexto.get("execucao_id"), uuid.uuid4().hex)
    agente_id = _identificador_seguro(contexto.get("agente_id"), AGENTE_ID)
    atendimento = Atendimento(usuario, ferramentas_do_agente, execucao_id, agente_id, estado)
    rodada = Rodada(atendimento, execucao_id, agente_id)
    prompt = montar_prompt(pergunta, historico, atendimento)
    prazo = relogio() + _segundos_do_turno(contexto)
    passos = _passos_do_turno(contexto)
    informar_tempo = _aceita_tempo_limite(chamar_modelo)
    com_sistema = _aceita_prompt_de_sistema(chamar_modelo)

    for passo in range(1, passos + 1):
        restante = prazo - relogio()
        if restante <= 0:
            return rodada.parar_por_tempo(passo)
        try:
            argumentos = (prompt_sistema, prompt) if com_sistema else (prompt,)
            opcoes = {"tempo_limite": restante} if informar_tempo else {}
            resposta = chamar_modelo(*argumentos, **opcoes)
        except Exception as erro:  # noqa: BLE001 - qualquer falha do modelo encerra o turno
            if relogio() >= prazo:  # o timeout que demos ao modelo foi o do prazo do turno
                return rodada.parar_por_tempo(passo)
            return rodada.parar_por_modelo(passo, erro)
        if relogio() >= prazo:  # a chamada passou do prazo: a resposta dela não vira ação
            return rodada.parar_por_tempo(passo)
        if not isinstance(resposta, str):  # contrato: texto; qualquer outra coisa é resposta inválida
            resposta = ""
        encontro = ACAO_RE.search(resposta)
        if not encontro:
            obs = rodada.tratar_formato_invalido(passo)
            prompt += f"\n{resposta}\nObservação: {obs}"
            continue

        acao, resto, primeira_linha = _separar_acao(resposta, encontro)
        saida = rodada.tratar(passo, acao, resto, primeira_linha)
        if isinstance(saida, Turno):
            return saida
        obs, resumo, alvo = saida

        logger.info(
            "passo=%d execucao_id=%s acao=%s alvo=%s resultado=%s",
            passo, execucao_id, acao, alvo or "-", resumo,
        )
        rodada.trajetoria.append(f"Passo {passo}: {acao} -> {resumo[:150]}")
        # Guarda no prompt só até o fim da ação (descarta qualquer coisa inventada depois).
        registro = resposta[: encontro.end()] + (resto if acao == "FINAL" else primeira_linha)
        prompt += f"\n{registro}\nObservação: {obs}"

    return rodada.terminar(MODELO_MENSAGEM_LIMITE_PASSOS.format(passos=passos), "limite", "max_passos")


def agente(
    pergunta, usuario, chamar_modelo, ferramentas_do_agente=FERRAMENTAS_DO_AGENTE,
    prompt_sistema=SISTEMA,
):
    """Um turno sem histórico, para os testes e o terminal. Devolve (resposta, trajetoria)."""
    turno = rodar_turno(
        pergunta, usuario, ferramentas_do_agente, chamar_modelo, prompt_sistema=prompt_sistema
    )
    return turno.resposta, turno.trajetoria


if __name__ == "__main__":  # mantém `python -m agentes.agente_atendimento.agente` funcionando
    from agentes.terminal import principal

    principal(["atendimento"])
