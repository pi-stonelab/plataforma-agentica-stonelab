"""As contas que cada pessoa liga em Conectores: o que cada uma é, o que pede, o que libera e como se desconecta.

Uma "conta" é o cartão da tela: Gmail, Google Agenda, Google Drive, Outlook, Calendário, OneDrive, Slack, Jira, SMTP
próprio e Telegram. Duas regras separam o cartão do serviço por trás dele:

- Cada pessoa tem UM token por provedor (Google, Microsoft), com a soma dos escopos que ela liberou. Cada cartão pede
  só os escopos dele (o Gmail não pede agenda), e o token do provedor cresce conforme ela liga mais cartões.
- Conectada = o token cobre os escopos de leitura do cartão (o Gmail e o Outlook só têm o de envio, que então é o que
  vale; Slack, o de enviar mensagem). Desconectar tira só os escopos do cartão; quando é o último do provedor, a conta
  inteira sai (`desligar`: revoga o token onde o serviço permite e esquece).
- Leitura de e-mails: o Gmail liga só para enviar e, se a pessoa marcar "ler meus e-mails", também lê a caixa de
  entrada. É um acréscimo ao cartão, não o que o torna conectado: `escopos_de_leitura_de_emails`.
- Acessos opcionais (`acessos_opcionais`): poderes a mais que a pessoa liga à parte, cada um com a caixa desmarcada ao
  conectar e um botão "Permitir" depois (hoje, no Slack: ler e reagir às mensagens, e criar canais). Cada um diz os
  escopos que pede e as ferramentas que só funcionam com ele; o cartão não depende deles para estar conectado.

O SMTP próprio e o Telegram não têm token: a conta é a credencial sem token com os dados cifrados (`smtp_proprio.py`,
`telegram/conector.py`).

Nada aqui devolve token, senha ou chat: só o que a tela mostra (nome da conta, desde quando, o que pode fazer).
"""

import os
from dataclasses import dataclass, replace

from ferramentas.integracoes import credenciais, envio_de_email, oauth
from ferramentas.integracoes.email import smtp_proprio
from ferramentas.integracoes.google_workspace import conector as google
from ferramentas.integracoes.jira import conector as jira
from ferramentas.integracoes.microsoft_365 import conector as microsoft
from ferramentas.integracoes.registro import conector as conector_de
from ferramentas.integracoes.slack import conector as slack
from ferramentas.integracoes.telegram import conector as telegram

OAUTH = "oauth"
SMTP = "smtp"
TELEGRAM = "telegram"
CONECTADO = "conectado"
DISPONIVEL = "disponivel"
NAO_CONFIGURADO = "nao_configurado"
CONTA_DA_DEMONSTRACAO = "Modo de demonstração"
MENSAGEM_SEM_ESCOPO_DE_ESCRITA = "Esta conta só tem acesso de leitura."
MENSAGEM_SEM_LEITURA_DE_EMAILS = "Esta conta não lê e-mails."
MENSAGEM_SEM_ACESSO_OPCIONAL = "Esta conta não tem esse acesso."


@dataclass(frozen=True)
class AcessoOpcional:
    """Um poder a mais de um cartão, que a pessoa liga à parte: os escopos que pede e as ferramentas que dependem dele."""

    chave: str
    rotulo: str  # o texto da caixa em "Conectar"
    dica: str  # o que muda para a pessoa e o que continua protegido
    escopos: frozenset
    ferramentas: tuple
    concede_leitura: bool = False  # conta como "leitura" em `acesso`


@dataclass(frozen=True)
class Conta:
    nome: str
    rotulo: str
    descricao: str
    forma: str  # `oauth`, `smtp` ou `telegram`
    integracao: str | None  # o conector que dá a configuração e a saúde; None no SMTP próprio (o servidor é da pessoa)
    credencial: str  # a chave da conta na credencial da pessoa (o provedor do OAuth, ou `smtp_proprio`)
    ferramentas: tuple
    escopos_de_leitura: frozenset = frozenset()
    escopos_de_escrita: frozenset = frozenset()
    escopos_de_leitura_de_emails: frozenset = frozenset()  # acréscimo que a pessoa escolhe ao conectar (ou depois)
    ferramentas_de_leitura_de_emails: tuple = ()  # as que só funcionam com esse acréscimo
    so_real: bool = False  # sem modo de demonstração: precisa da conta de verdade (o simulado não tem caixa de e-mail)
    ferramentas_de_escrita: tuple = ()  # as que só funcionam com o acesso de escrita do cartão
    acessos_opcionais: tuple = ()  # `AcessoOpcional`: o que a pessoa liga à parte (Slack: ler e reagir, criar canais)

    @property
    def escopos(self):
        dos_opcionais = frozenset().union(*(opcional.escopos for opcional in self.acessos_opcionais))
        return self.escopos_de_leitura | self.escopos_de_escrita | self.escopos_de_leitura_de_emails | dos_opcionais

    @property
    def escopos_da_conexao(self):
        """O que conta como conectada: os de leitura, ou os de escrita se o cartão só tem envio (Gmail, Outlook, Slack)."""
        return self.escopos_de_leitura or self.escopos_de_escrita

    @property
    def conector(self):
        return conector_de(self.integracao) if self.integracao else None


def _oauth(
    nome, rotulo, descricao, integracao, ferramentas, leitura=(), escrita=(), so_real=False, de_escrita=(),
    leitura_de_emails=(), de_leitura_de_emails=(), opcionais=(),
):
    return Conta(
        nome=nome, rotulo=rotulo, descricao=descricao, forma=OAUTH, integracao=integracao, credencial=integracao,
        ferramentas=tuple(ferramentas), escopos_de_leitura=frozenset(leitura), escopos_de_escrita=frozenset(escrita),
        escopos_de_leitura_de_emails=frozenset(leitura_de_emails), so_real=so_real,
        ferramentas_de_escrita=tuple(de_escrita), ferramentas_de_leitura_de_emails=tuple(de_leitura_de_emails),
        acessos_opcionais=tuple(opcionais),
    )


CONTAS = {
    conta.nome: conta
    for conta in (
        _oauth(
            "gmail", "Gmail", "Envia e-mails pela sua conta Google. Só lê a sua caixa de entrada se você permitir.",
            "google_workspace", ("enviar_email", "buscar_emails_gmail"), escrita=(google.GMAIL_ENVIO,),
            leitura_de_emails=(google.GMAIL_LEITURA,), de_leitura_de_emails=("buscar_emails_gmail",), so_real=True,
        ),
        _oauth(
            "google_agenda", "Google Agenda", "Lê a sua agenda e, se você permitir, cria eventos.", "google_workspace",
            ("listar_eventos_agenda", "criar_evento_agenda"),
            leitura=(google.CALENDARIO_LEITURA,), escrita=(google.CALENDARIO_ESCRITA,), de_escrita=("criar_evento_agenda",),
        ),
        _oauth(
            "google_drive", "Google Drive", "Busca arquivos e lê planilhas e documentos. Com a sua permissão, escreve em planilhas.",
            "google_workspace",
            ("buscar_arquivos", "ler_planilha", "ler_documento", "adicionar_linha_planilha", "criar_planilha"),
            leitura=(google.PLANILHAS_LEITURA, google.DOCUMENTOS_LEITURA, google.ARQUIVOS_LEITURA),
            escrita=(google.PLANILHAS_ESCRITA,), de_escrita=("adicionar_linha_planilha", "criar_planilha"),
        ),
        _oauth(
            "outlook", "Outlook", "Envia e-mails pela sua conta Microsoft. Não lê a sua caixa.", "microsoft_365",
            ("enviar_email",), escrita=(microsoft.EMAIL_ENVIO,), so_real=True,
        ),
        _oauth(
            "microsoft_calendario", "Calendário (Microsoft)", "Lê a sua agenda e, se você permitir, cria eventos.",
            "microsoft_365", ("listar_eventos_agenda", "criar_evento_agenda"),
            leitura=(microsoft.CALENDARIO_LEITURA,), escrita=(microsoft.CALENDARIO_ESCRITA,),
            de_escrita=("criar_evento_agenda",),
        ),
        _oauth(
            "onedrive", "OneDrive", "Busca arquivos e lê planilhas e documentos. Com a sua permissão, escreve em planilhas.",
            "microsoft_365",
            ("buscar_arquivos", "ler_planilha", "ler_documento", "adicionar_linha_planilha", "criar_planilha"),
            leitura=(microsoft.ARQUIVOS_LEITURA,), escrita=(microsoft.ARQUIVOS_ESCRITA,),
            de_escrita=("adicionar_linha_planilha", "criar_planilha"),
        ),
        _oauth(
            "slack", "Slack",
            "Publica mensagens nos canais liberados, com o seu nome. Só lê, reage e cria canais se você permitir.",
            "slack", ("enviar_mensagem_slack", "ler_mensagens_slack", "reagir_mensagem_slack", "criar_canal_slack"),
            escrita=(slack.ESCOPO_DE_ENVIO,),
            opcionais=(
                AcessoOpcional(
                    "ler_e_reagir", "Também permitir ler e reagir às mensagens dos canais liberados",
                    "Os seus agentes poderão ler as últimas mensagens e threads só dos canais liberados pela plataforma "
                    "(nunca mensagens diretas) e reagir a elas, como com a estrela. Quem escreveu aparece como Pessoa 1, 2..., "
                    "o texto chega mascarado e cada reação ainda espera a sua confirmação no chat. Você pode permitir depois, no cartão.",
                    slack.ESCOPOS_DE_LER_E_REAGIR, ("ler_mensagens_slack", "reagir_mensagem_slack"), concede_leitura=True,
                ),
                AcessoOpcional(
                    "criar_canais", "Também permitir criar canais públicos",
                    "Os seus agentes poderão criar canais públicos com o nome começando por stonelab-. Cada criação espera a sua "
                    "confirmação no chat, e o canal novo só serve para publicar depois que quem administra a plataforma o liberar. "
                    "Você pode permitir depois, no cartão.",
                    frozenset({slack.ESCOPO_DE_CANAL}), ("criar_canal_slack",),
                ),
            ),
        ),
        _oauth(
            "jira", "Jira",
            "Consulta e busca chamados e, se você permitir, abre, comenta, atribui e muda a situação, com o seu nome.",
            "jira",
            (
                "consultar_chamado_jira", "listar_meus_chamados_jira", "buscar_chamados_jira",
                "abrir_chamado_jira", "comentar_chamado_jira", "atribuir_chamado_jira", "mudar_situacao_chamado_jira",
            ),
            leitura=(jira.LEITURA,), escrita=(jira.ESCRITA, jira.ESCOPO_DE_PESSOAS),
            de_escrita=(
                "abrir_chamado_jira", "comentar_chamado_jira", "atribuir_chamado_jira", "mudar_situacao_chamado_jira",
            ),
        ),
        Conta(
            "smtp_proprio", "Seu SMTP", "Envia e-mails pelo servidor de e-mail que você cadastra. Só envio.", SMTP,
            None, smtp_proprio.NOME, ("enviar_email",),
        ),
        Conta(
            "telegram", "Telegram", "Recebe no seu chat os avisos que o agente enviar para você.", TELEGRAM,
            "telegram", telegram.CONECTOR.nome, ("enviar_aviso_telegram",),
        ),
    )
}
ROTA_DE_ENVIO = {"gmail": envio_de_email.GMAIL, "outlook": envio_de_email.OUTLOOK, "smtp_proprio": envio_de_email.SMTP_PROPRIO}


def buscar(nome):
    """A conta `nome`, ou None."""
    return CONTAS.get(nome) if isinstance(nome, str) else None


def de_provedor(integracao):
    """As contas (cartões) de um provedor OAuth."""
    return [conta for conta in CONTAS.values() if conta.forma == OAUTH and conta.integracao == integracao]


def _credencial(id_usuario, conta):
    return credenciais.provedor().ler(id_usuario, conta.credencial)


def _cobre(credencial, conta, escopos):
    return credencial is not None and credencial.tem_token and credencial.cobre(escopos, conta.conector.mais_amplos)


def modo_da_conta(conta, ambiente=os.environ):
    """`real`, `simulado` ou `desligado`. O SMTP próprio não tem modo: depende só da chave de cifra, que a rota confere."""
    return "real" if conta.conector is None else conta.conector.modo(ambiente)


def conectada(id_usuario, conta, ambiente=os.environ):
    """True se a pessoa tem a conta ligada de verdade agora."""
    if conta.forma == SMTP:
        return smtp_proprio.configuracao_da_pessoa(id_usuario, ambiente) is not None
    if conta.forma == TELEGRAM:
        return telegram.CONECTOR.chat_vinculado(id_usuario) is not None
    return _cobre(_credencial(id_usuario, conta), conta, conta.escopos_da_conexao)


def estado(id_usuario, conta, ambiente=os.environ):
    """`conectado`, `disponivel` (dá para conectar) ou `nao_configurado` (a plataforma ainda não liberou este serviço)."""
    modo = modo_da_conta(conta, ambiente)
    if modo == "desligado" or (conta.conector is not None and not conta.conector.configurado(ambiente)):
        return NAO_CONFIGURADO
    if modo == "simulado":
        return NAO_CONFIGURADO if conta.so_real else CONECTADO
    return CONECTADO if conectada(id_usuario, conta, ambiente) else DISPONIVEL


def conta_exibivel(id_usuario, conta, ambiente=os.environ):
    """Como a conta aparece para a pessoa (e-mail ou nome), ou None. Nunca token."""
    if modo_da_conta(conta, ambiente) == "simulado" and conta.forma != SMTP:
        return CONTA_DA_DEMONSTRACAO
    if not conectada(id_usuario, conta, ambiente):
        return None
    credencial = _credencial(id_usuario, conta)
    return credencial.conta if credencial else None


def desde(id_usuario, conta):
    """Quando a pessoa ligou este cartão (ISO 8601, UTC), ou None."""
    credencial = _credencial(id_usuario, conta)
    if credencial is None:
        return None
    data = credencial.extras.get("desde", {}).get(conta.nome) if conta.forma == OAUTH else None
    data = data or credencial.desde
    return data.isoformat() if hasattr(data, "isoformat") else data


def acesso(id_usuario, conta, ambiente=os.environ):
    """O que a conta permite: `{"leitura": bool, "escrita": bool}`. Cartão de envio (Slack, SMTP) só tem escrita; o do
    Gmail tem leitura só quando a pessoa permitiu ler a caixa de entrada."""
    if estado(id_usuario, conta, ambiente) != CONECTADO:
        return {"leitura": False, "escrita": False}
    if conta.forma != OAUTH:
        return {"leitura": False, "escrita": True}
    if modo_da_conta(conta, ambiente) == "simulado":
        return {
            "leitura": bool(
                conta.escopos_de_leitura
                or conta.escopos_de_leitura_de_emails
                or any(opcional.concede_leitura for opcional in conta.acessos_opcionais)
            ),
            "escrita": bool(conta.escopos_de_escrita),
        }
    credencial = _credencial(id_usuario, conta)
    escopos_de_leitura = (conta.escopos_de_leitura, conta.escopos_de_leitura_de_emails) + tuple(
        opcional.escopos for opcional in conta.acessos_opcionais if opcional.concede_leitura
    )
    return {
        "leitura": any(escopos and _cobre(credencial, conta, escopos) for escopos in escopos_de_leitura),
        "escrita": bool(conta.escopos_de_escrita) and _cobre(credencial, conta, conta.escopos_de_escrita),
    }


def acessos_opcionais(id_usuario, conta, ambiente=os.environ):
    """Os acessos opcionais do cartão como a tela os mostra: `chave`, `rotulo`, `dica` e se a pessoa já os permitiu."""
    conectado = estado(id_usuario, conta, ambiente) == CONECTADO
    simulado = modo_da_conta(conta, ambiente) == "simulado"
    credencial = _credencial(id_usuario, conta) if conectado and not simulado else None
    return [
        {
            "chave": opcional.chave,
            "rotulo": opcional.rotulo,
            "dica": opcional.dica,
            "permitido": conectado and (simulado or _cobre(credencial, conta, opcional.escopos)),
        }
        for opcional in conta.acessos_opcionais
    ]


def acoes(id_usuario, conta, ambiente=os.environ):
    """O que a tela pode oferecer neste cartão agora (a rota confere o perfil: Admin e Auditor não têm nenhuma)."""
    situacao = estado(id_usuario, conta, ambiente)
    if situacao == NAO_CONFIGURADO or modo_da_conta(conta, ambiente) == "simulado":
        return []
    if conta.forma == SMTP:
        return ["configurar", "desconectar"] if situacao == CONECTADO else ["configurar"]
    if conta.forma == TELEGRAM:
        return ["desconectar"] if situacao == CONECTADO else ["vincular"]
    if situacao == DISPONIVEL:
        com_escrita = ["conectar_com_escrita"] if conta.escopos_de_leitura and conta.escopos_de_escrita else []
        com_leitura_de_emails = ["conectar_com_leitura_de_emails"] if conta.escopos_de_leitura_de_emails else []
        com_acessos = ["conectar_com_acessos"] if conta.acessos_opcionais else []
        return ["conectar", *com_escrita, *com_leitura_de_emails, *com_acessos]
    atual = acesso(id_usuario, conta, ambiente)
    ampliar = []
    if conta.escopos_de_leitura and conta.escopos_de_escrita and not atual["escrita"]:
        ampliar.append("permitir_escrita")
    if conta.escopos_de_leitura_de_emails and not atual["leitura"]:
        ampliar.append("permitir_leitura_de_emails")
    if not all(opcional["permitido"] for opcional in acessos_opcionais(id_usuario, conta, ambiente)):
        ampliar.append("permitir_acessos")
    return [*ampliar, "desconectar"]


def ferramentas_usaveis(id_usuario, conta, ambiente=os.environ):
    """As ferramentas do cartão que a pessoa pode usar com a conta como está agora (as de escrita pedem o acesso de
    escrita; as de ler e-mails, a permissão de ler a caixa)."""
    if estado(id_usuario, conta, ambiente) != CONECTADO:
        return ()
    atual = acesso(id_usuario, conta, ambiente)
    sem_permissao = {
        nome
        for opcional, situacao in zip(conta.acessos_opcionais, acessos_opcionais(id_usuario, conta, ambiente), strict=True)
        if not situacao["permitido"]
        for nome in opcional.ferramentas
    }
    return tuple(
        nome for nome in conta.ferramentas
        if (atual["escrita"] or nome not in conta.ferramentas_de_escrita)
        and (atual["leitura"] or nome not in conta.ferramentas_de_leitura_de_emails)
        and nome not in sem_permissao
    )


def saude(conta, ambiente=os.environ):
    """A saúde do serviço por trás (`ok`, `pausada`...), ou None quando não há uma (o SMTP próprio é da pessoa)."""
    return conta.conector.saude(ambiente) if conta.conector is not None else None


def rota_de_envio(conta):
    """A forma de envio de e-mail que este cartão habilita (`gmail`, `outlook`, `smtp_proprio`), ou None."""
    return ROTA_DE_ENVIO.get(conta.nome)


def escopos_para_autorizar(conta, com_escrita, com_leitura_de_emails=False, acessos=()):
    """Os escopos que o cartão pede: só os dele. `com_escrita`: soma os de escrita (cartão só de envio sempre os pede).
    `com_leitura_de_emails`: soma o de ler a caixa de entrada (só o Gmail tem). `acessos`: as chaves dos acessos
    opcionais que a pessoa escolheu (`ValueError` para uma chave que o cartão não tem)."""
    if conta.forma != OAUTH:
        raise ValueError("esta conta não usa autorização OAuth")
    if com_escrita and not conta.escopos_de_escrita:
        raise ValueError(MENSAGEM_SEM_ESCOPO_DE_ESCRITA)
    if com_leitura_de_emails and not conta.escopos_de_leitura_de_emails:
        raise ValueError(MENSAGEM_SEM_LEITURA_DE_EMAILS)
    escolhidos = set(acessos)
    if not escolhidos <= {opcional.chave for opcional in conta.acessos_opcionais}:
        raise ValueError(MENSAGEM_SEM_ACESSO_OPCIONAL)
    dos_opcionais = frozenset().union(
        *(opcional.escopos for opcional in conta.acessos_opcionais if opcional.chave in escolhidos)
    )
    leitura_de_emails = conta.escopos_de_leitura_de_emails if com_leitura_de_emails else frozenset()
    if com_escrita or not conta.escopos_de_leitura:
        return conta.escopos_de_leitura | conta.escopos_de_escrita | leitura_de_emails | dos_opcionais
    return conta.escopos_de_leitura | leitura_de_emails | dos_opcionais


def autorizar(id_usuario, conta, com_escrita=False, com_leitura_de_emails=False, acessos=(), ambiente=os.environ):
    """O endereço da tela de consentimento do serviço para ligar este cartão. Configuração errada: `ConnectionError`.

    Os acessos opcionais que a pessoa já tem entram de novo no pedido: o Slack entrega um token novo só com o que foi
    pedido agora, e reconectar não pode tirar o que ela já tinha permitido."""
    ja_permitidos = {opcional["chave"] for opcional in acessos_opcionais(id_usuario, conta, ambiente) if opcional["permitido"]}
    escopos = escopos_para_autorizar(conta, com_escrita, com_leitura_de_emails, ja_permitidos | set(acessos))
    return conta.conector.autorizar_escopos(id_usuario, escopos, conta.nome, ambiente)


def concluir_retorno(conector, estado_da_autorizacao, codigo, antes_de_guardar=None, ambiente=os.environ):
    """Troca o código do retorno do serviço pelo token da pessoa e marca o cartão como ligado agora.

    Devolve `(id_usuario, nome do cartão)` da pessoa dona do `state`. `AutorizacaoRecusada` se o `state` ou o código
    não valem, ou se o cartão do pedido não é deste serviço; nesses casos nada é guardado.
    `antes_de_guardar(id_usuario, nome do cartão)` roda logo antes de guardar (a auditoria): se levantar, nada fica."""

    def preparar(pedido, credencial):
        conta = buscar(pedido.conta)
        if conta is None or conta.conector is not conector:
            raise oauth.AutorizacaoRecusada(oauth.MENSAGEM_ESTADO_INVALIDO, "pedido_invalido")
        if antes_de_guardar is not None:
            antes_de_guardar(pedido.id_usuario, conta.nome)
        ligadas = dict(credencial.extras.get("desde", {}))
        ligadas.setdefault(conta.nome, credenciais.agora().isoformat())
        return replace(credencial, extras={**credencial.extras, "desde": ligadas})

    pedido, _ = conector.fluxo(ambiente).concluir_do_estado(estado_da_autorizacao, codigo, preparar)
    return pedido.id_usuario, buscar(pedido.conta).nome


def _escopos_do_cartao(conta):
    """Os escopos do cartão e os mais amplos que já os cobrem (sair do cartão tira todos)."""
    amplos = {maior for escopo in conta.escopos for maior in conta.conector.mais_amplos.get(escopo, ())}
    return conta.escopos | amplos


def tem_algo_para_desconectar(id_usuario, conta, ambiente=os.environ):
    """True se `desconectar` teria algo a tirar (a rota confere antes, para auditar só o que vai acontecer)."""
    if conta.forma == SMTP or conta.forma == TELEGRAM:
        return conectada(id_usuario, conta, ambiente)
    credencial = _credencial(id_usuario, conta)
    return credencial is not None and bool(credencial.escopos & _escopos_do_cartao(conta))


def desconectar(id_usuario, conta, ambiente=os.environ):
    """Tira a conta da pessoa. OAuth: só os escopos deste cartão; sendo o último do provedor, desliga e revoga tudo.

    Devolve True se a pessoa tinha algo para desconectar."""
    if conta.forma == SMTP or conta.forma == TELEGRAM:
        existia = conectada(id_usuario, conta, ambiente)
        credenciais.provedor().apagar(id_usuario, conta.credencial)
        return existia
    credencial = _credencial(id_usuario, conta)
    if credencial is None or not (credencial.escopos & _escopos_do_cartao(conta)):
        return False
    restantes = credencial.escopos - _escopos_do_cartao(conta)
    dos_outros = set().union(*(_escopos_do_cartao(outra) for outra in de_provedor(conta.integracao) if outra is not conta))
    if restantes & dos_outros:
        ligadas = {nome: data for nome, data in credencial.extras.get("desde", {}).items() if nome != conta.nome}
        credenciais.provedor().guardar(
            id_usuario, conta.credencial,
            replace(credencial, escopos=restantes, extras={**credencial.extras, "desde": ligadas}),
        )
        return True
    try:
        conta.conector.fluxo(ambiente).desligar(id_usuario)
    except ConnectionError:  # o app saiu do .env: ainda dá para esquecer a conta daqui
        credenciais.provedor().apagar(id_usuario, conta.credencial)
    return True
