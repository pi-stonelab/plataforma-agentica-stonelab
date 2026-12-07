"""Jira Cloud (REST API v3): ler, buscar, abrir, comentar, atribuir e mudar a situação de chamados internos da Stone,
pela conta Atlassian de cada pessoa.

Configuração (.env): `ATLASSIAN_CLIENT_ID`, `ATLASSIAN_CLIENT_SECRET` e `ATLASSIAN_REDIRECT_URI` (o app OAuth 2.0 (3LO)
criado em developer.atlassian.com/console, com o endereço de retorno `<back-end>/conectores/retorno/jira` e as
permissões `read:jira-work`, `write:jira-work` e `read:jira-user` da API do Jira), `JIRA_URL` (o site, como
https://empresa.atlassian.net; é nele que a conta da pessoa precisa ter acesso), `JIRA_PROJETOS` (chaves liberadas, com
nome opcional: `KAN:Kanban da plataforma,PLAT`) e `JIRA_TIPOS` (tipos de chamado liberados para abrir, como
`Tarefa,Bug`; o primeiro é o padrão). Preencher o `ATLASSIAN_CLIENT_ID` liga a integração; `JIRA_MODO` força `real`,
`simulado` ou `desligado`. `ATLASSIAN_URL` só existe para os testes (um servidor local no lugar do login e da API).

Cada pessoa liga a própria conta em Conectores (OAuth 2.0 com `offline_access`, que dá o token de renovação). Ao
concluir, a plataforma pergunta à Atlassian quais sites a conta enxerga (`accessible-resources`), guarda o `cloudid` do
que corresponde ao `JIRA_URL` e passa a chamar `https://api.atlassian.com/ex/jira/<cloudid>/rest/api/3/...`. Conta que
não enxerga o site: a conexão é recusada. Quem não ligou recebe "conecte sua conta em Conectores". O token e o e-mail
da conta de serviço da plataforma deixaram de existir.

O modelo nunca escolhe site nem projeto fora da lista: a chave do chamado tem de ser de um projeto liberado,
inclusive para ler. O que a pessoa pode ver e fazer dentro do projeto é o que o Jira permite à conta dela. Descrição e
comentários chegam do Jira em ADF (`adf.py`) e saem daqui em texto simples, sem e-mail nem nome de ninguém (menção vira
`[menção]`; e-mail no meio do texto sai mascarado pela ferramenta). Quem recebe um chamado é escolhido por nome: o conector
pergunta ao Jira quem pode recebê-lo e só o nome chega ao modelo (nunca e-mail, e o id da conta fica no pedido
pendente). A busca usa uma JQL montada aqui a partir de filtros fixos; o modelo nunca escreve JQL. No modo
simulado, os chamados ficam em memória
(`ChamadosSimulados`), o que a plataforma abriu ou comentou vai também para a caixa de saída simulada, e toda resposta
diz isso em `fonte`.

Pedidos (documentação oficial: https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/ e
https://developer.atlassian.com/cloud/jira/platform/rest/v3/):
- GET  auth.atlassian.com/authorize?audience=api.atlassian.com&client_id&scope&redirect_uri&state&response_type=code&prompt=consent
- POST auth.atlassian.com/oauth/token   (JSON: grant_type, client_id, client_secret, code, redirect_uri; e o de renovação)
- GET  api.atlassian.com/oauth/token/accessible-resources   → [{"id": cloudid, "url": site, "name": ...}]
- GET  /ex/jira/{cloudid}/rest/api/3/issue/{chave}?fields=...          (404: não existe ou a conta não vê)
- GET  /ex/jira/{cloudid}/rest/api/3/issue/{chave}/comment?orderBy=-created&maxResults=N
- POST /ex/jira/{cloudid}/rest/api/3/issue            {"fields": {project, issuetype, summary, description}}  → 201 {"key"}
- POST /ex/jira/{cloudid}/rest/api/3/issue/{chave}/comment  {"body": ADF}                                   → 201 {"id"}
- GET  /ex/jira/{cloudid}/rest/api/3/search/jql?jql&fields&maxResults     → {"issues": [...], "nextPageToken"?}
- GET  /ex/jira/{cloudid}/rest/api/3/myself                               → a conta de quem pede (accountId, displayName)
- GET  /ex/jira/{cloudid}/rest/api/3/user/assignable/search?issueKey&query  → quem pode receber o chamado
- PUT  /ex/jira/{cloudid}/rest/api/3/issue/{chave}/assignee  {"accountId": "..." | null}                    → 204
- GET  /ex/jira/{cloudid}/rest/api/3/issue/{chave}/transitions            → {"transitions": [{"id", "name", "to"}]}
- POST /ex/jira/{cloudid}/rest/api/3/issue/{chave}/transitions {"transition": {"id"}}                      → 204
O 403 do Jira quer dizer que a conta da pessoa não tem a permissão no projeto. Não há endereço de revogação: ao
desconectar, a plataforma esquece a conta, e a pessoa revoga o app em id.atlassian.com se quiser tirar o consentimento.
"""

import os
import re
import threading
from dataclasses import dataclass, replace
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from ferramentas import dados_sinteticos
from ferramentas.base import EfeitoIncerto, ErroFerramenta
from ferramentas.integracoes import cliente_http, credenciais, simuladas
from ferramentas.integracoes.cliente_http import PedidoRecusado, RespostaInvalida, pedir
from ferramentas.integracoes.conector import (
    ConfiguracaoInvalida,
    DestinoNaoPermitido,
    ler_lista,
    sem_acento,
)
from ferramentas.integracoes.conta_da_pessoa import ConectorComContaDaPessoa
from ferramentas.integracoes.jira.adf import adf_do_texto, texto_do_adf
from ferramentas.integracoes.oauth import AutorizacaoRecusada, ConfiguracaoOAuth
from ferramentas.integracoes.registro import registrar

PADRAO_PROJETO = re.compile(r"[A-Z][A-Z0-9_]{1,9}")
PADRAO_PROJETO_COM_NOME = re.compile(r"[A-Z][A-Z0-9_]{1,9}(:[^:,\n]{1,60})?")
PADRAO_CHAVE = re.compile(r"([A-Z][A-Z0-9_]{1,9})-[1-9][0-9]{0,8}")
PADRAO_TIPO = re.compile(r"[^\s,:][^,:\n]{0,38}[^\s,:]|[^\s,:]")
PADRAO_CLIENT_ID = re.compile(r"[A-Za-z0-9]{16,64}")
PADRAO_SEGREDO = re.compile(r"[A-Za-z0-9_=+/.-]{16,300}")
PADRAO_CLOUDID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
LEITURA = "read:jira-work"
ESCRITA = "write:jira-work"
# Quem é a conta de quem pede e quem pode receber um chamado. Vem junto da escrita: só a atribuição precisa dele.
ESCOPO_DE_PESSOAS = "read:jira-user"
ESCOPOS_SEMPRE = ("offline_access",)  # sem ele a Atlassian não devolve o token de renovação
HOSTS = {
    "login": "https://auth.atlassian.com",
    "api": "https://api.atlassian.com",
}
MENSAGEM_SITE_NAO_ENCONTRADO = (
    "A conta Atlassian não enxerga o site Jira desta plataforma. Entre com a conta que tem acesso a ele."
)
PADRAO_ID = re.compile(r"[0-9]{1,18}")
CAMPOS_DO_CHAMADO = "summary,status,issuetype,priority,created,updated,description,project"
COMENTARIOS_POR_CONSULTA = 5
TAMANHO_DA_DESCRICAO = 2000
TAMANHO_DO_COMENTARIO = 1000
TAMANHO_DE_CAMPO_CURTO = 255
CAMPOS_DA_LISTA = "summary,status,issuetype,priority,updated,duedate"
LIMITE_DA_BUSCA = 20
TAMANHO_DO_TEXTO_DA_BUSCA = 100
TAMANHO_DO_NOME = 80
PESSOAS_NA_RESPOSTA = 5
# Situação pedida -> categorias de situação do Jira, que têm o mesmo nome em qualquer idioma do site.
CATEGORIAS_DA_SITUACAO = {
    "abertos": ("To Do", "In Progress"),
    "a_fazer": ("To Do",),
    "em_andamento": ("In Progress",),
    "concluidos": ("Done",),
    "todos": (),
}
RESPONSAVEIS_DA_BUSCA = ("eu", "sem_responsavel", "qualquer")
PROPRIA_PESSOA = frozenset({"eu", "mim", "para mim"})
SEM_RESPONSAVEL = frozenset({"ninguem", "nenhum", "remover", "sem responsavel", "sem_responsavel"})
ROTULO_SEM_RESPONSAVEL = "ninguém (sem responsável)"
PADRAO_ID_DA_CONTA = re.compile(r"[A-Za-z0-9:_-]{1,128}")
PADRAO_DIA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
PADRAO_FORA_DA_BUSCA = re.compile(r"[\W_]+")
PADRAO_CONTROLE = re.compile(r"[\x00-\x1f\x7f]")
# Modo simulado: o que a situação de cada chamado vale na busca, para onde ele pode ir e quem existe no "Jira".
CATEGORIA_DA_SITUACAO_SIMULADA = {
    "Aberto": "To Do", "A fazer": "To Do", "Em andamento": "In Progress", "Concluído": "Done",
}
DESTINOS_SIMULADOS = ("A fazer", "Em andamento", "Concluído")
PESSOAS_SIMULADAS = (("demo-bruno", "Bruno Lima"), ("demo-carla", "Carla Souza"), ("demo-diego", "Diego Matos"))
NOME_SIMULADO_DE_QUEM_PEDE = "Você (demonstração)"
PROJETOS_SIMULADOS = ("PLAT",)
NOMES_SIMULADOS = {"PLAT": "Plataforma (demonstração)"}
TIPOS_SIMULADOS = ("Tarefa",)
FUSO = ZoneInfo("America/Sao_Paulo")
FONTE_REAL = "Jira"
FONTE_SIMULADA = "Jira simulado (modo de demonstração): nada disto existe no Jira de verdade"
MENSAGEM_TESTE_SIMULADO = "Modo simulado: os chamados ficam na memória da plataforma, sem chamar o Jira."
MENSAGEM_RECUSA_AO_ABRIR = (
    "O Jira recusou o chamado: confira se o projeto e o tipo liberados existem no Jira. Nada foi criado."
)
MENSAGEM_RECUSA_AO_COMENTAR = "O Jira recusou o comentário. Nada foi gravado."
MENSAGEM_RECUSA_AO_ATRIBUIR = (
    "O Jira recusou a atribuição: confira se essa pessoa pode receber chamados deste projeto. Nada foi alterado."
)
MENSAGEM_RECUSA_AO_MUDAR = (
    "O Jira recusou a mudança de situação: ela pode exigir campos que a plataforma não preenche (como a resolução)."
    " Nada foi alterado."
)
MENSAGEM_BUSCA_RECUSADA = "O Jira não entendeu essa busca. Tente com menos palavras."
MENSAGEM_CHAMADO_NAO_ENCONTRADO = "Chamado não encontrado no Jira."


@dataclass(frozen=True)
class ConfiguracaoJira:
    url: str  # o site (JIRA_URL): a conta da pessoa precisa enxergá-lo
    projetos: tuple
    tipos: tuple


def _data(valor):
    """Data e hora do Jira ("2026-11-20T10:15:30.000-0300") como ISO curto; formato estranho: texto cortado."""
    if not isinstance(valor, str):
        return None
    try:
        return datetime.strptime(valor, "%Y-%m-%dT%H:%M:%S.%f%z").isoformat(timespec="minutes")
    except ValueError:
        return valor[:25]


def _nome(objeto):
    """O `name` de um objeto do Jira (situação, tipo, prioridade), curto; ausente: None."""
    nome = objeto.get("name") if isinstance(objeto, dict) else None
    return nome[:TAMANHO_DE_CAMPO_CURTO] if isinstance(nome, str) else None


def _chamado_do_jira(dados, chave, com_responsavel=False):
    campos = dados.get("fields") if isinstance(dados, dict) else None
    if not isinstance(campos, dict) or dados.get("key") != chave or not isinstance(campos.get("summary"), str):
        raise RespostaInvalida("resposta fora do formato")
    chamado = {
        "chave_jira": chave,
        "resumo": campos["summary"][:TAMANHO_DE_CAMPO_CURTO],
        "situacao": _nome(campos.get("status")),
        "tipo": _nome(campos.get("issuetype")),
        "prioridade": _nome(campos.get("priority")),
        "criado_em": _data(campos.get("created")),
        "atualizado_em": _data(campos.get("updated")),
        "texto": texto_do_adf(campos.get("description"), TAMANHO_DA_DESCRICAO),  # a descrição do chamado
    }
    if com_responsavel:  # só quem monta uma prévia pede: o nome de quem está com o chamado não vai ao modelo
        chamado["responsavel"] = _pessoa_do_jira(campos.get("assignee"))
    return chamado


def _comentarios_do_jira(dados):
    if not isinstance(dados, dict) or not isinstance(dados.get("comments"), list):
        raise RespostaInvalida("resposta fora do formato")
    total = dados.get("total") if isinstance(dados.get("total"), int) else len(dados["comments"])
    comentarios = [
        {"criado_em": _data(item.get("created")), "texto": texto_do_adf(item.get("body"), TAMANHO_DO_COMENTARIO)}
        for item in dados["comments"][:COMENTARIOS_POR_CONSULTA]
        if isinstance(item, dict)
    ]
    return comentarios, total


def _dia(valor):
    """Prazo do Jira ("2026-12-10"); formato estranho: None."""
    return valor if isinstance(valor, str) and PADRAO_DIA.fullmatch(valor) else None


def _nome_da_pessoa(dados):
    """O nome de exibição de uma pessoa do Jira: curto, sem caractere de controle; ausente: None."""
    nome = dados.get("displayName") if isinstance(dados, dict) else None
    if not isinstance(nome, str):
        return None
    return " ".join(PADRAO_CONTROLE.sub(" ", nome).split())[:TAMANHO_DO_NOME] or None


def _pessoa_do_jira(dados, so_quem_recebe=False):
    """{"id_conta", "nome"} de uma pessoa do Jira, ou None. `so_quem_recebe`: só gente ativa (app e robô ficam de fora)."""
    nome = _nome_da_pessoa(dados)
    id_conta = dados.get("accountId") if isinstance(dados, dict) else None
    if nome is None or not isinstance(id_conta, str) or not PADRAO_ID_DA_CONTA.fullmatch(id_conta):
        return None
    if so_quem_recebe and (dados.get("accountType", "atlassian") != "atlassian" or dados.get("active", True) is not True):
        return None
    return {"id_conta": id_conta, "nome": nome}


def _chamado_da_lista(item):
    """Uma linha da busca: o que a lista mostra de cada chamado, sem texto longo nem pessoa."""
    campos = item.get("fields") if isinstance(item, dict) else None
    chave = item.get("key") if isinstance(item, dict) else None
    if not isinstance(campos, dict) or not isinstance(chave, str) or not PADRAO_CHAVE.fullmatch(chave):
        raise RespostaInvalida("resposta fora do formato")
    if not isinstance(campos.get("summary"), str):
        raise RespostaInvalida("resposta fora do formato")
    return {
        "chave_jira": chave,
        "resumo": campos["summary"][:TAMANHO_DE_CAMPO_CURTO],
        "situacao": _nome(campos.get("status")),
        "tipo": _nome(campos.get("issuetype")),
        "prioridade": _nome(campos.get("priority")),
        "prazo_em": _dia(campos.get("duedate")),
        "atualizado_em": _data(campos.get("updated")),
    }


def _transicao_do_jira(item):
    """{"id", "para", "nome"} de uma mudança de situação (`para`: a situação de destino); formato estranho: None."""
    id_transicao = item.get("id") if isinstance(item, dict) else None
    nome = _nome(item)
    para = _nome(item.get("to")) or nome if isinstance(item, dict) else None
    if not isinstance(id_transicao, str) or not PADRAO_ID.fullmatch(id_transicao) or nome is None or para is None:
        return None
    return {"id": id_transicao, "para": para, "nome": nome}


def transicao_para(transicoes, pedido):
    """A mudança de situação que leva à situação `pedido` (ou tem esse nome), sem diferença de maiúscula e acento."""
    alvo = sem_acento(pedido)
    for campo in ("para", "nome"):
        achadas = [t for t in transicoes if sem_acento(t[campo]) == alvo]
        if len(achadas) == 1:
            return achadas[0]
    return None


def _texto_da_busca(texto):
    """Só letras, números e espaço: aspas e operadores da busca do Jira viram espaço, e o texto nunca vira JQL."""
    if not isinstance(texto, str):
        return ""
    return " ".join(PADRAO_FORA_DA_BUSCA.sub(" ", texto).split())[:TAMANHO_DO_TEXTO_DA_BUSCA]


def _jql(projetos, situacao, responsavel, texto):
    """A JQL da busca, montada só com valores já conferidos (projetos da lista, filtros fixos, texto limpo)."""
    entre_aspas = ", ".join('"' + valor + '"' for valor in projetos)
    partes = [f"project in ({entre_aspas})"]
    categorias = CATEGORIAS_DA_SITUACAO[situacao]
    if categorias:
        partes.append("statusCategory in (" + ", ".join('"' + categoria + '"' for categoria in categorias) + ")")
    if responsavel == "eu":
        partes.append("assignee = currentUser()")
    elif responsavel == "sem_responsavel":
        partes.append("assignee is EMPTY")
    if texto:
        partes.append('text ~ "' + texto + '"')
    return " AND ".join(partes) + " ORDER BY updated DESC"


def _agora_do_mock():
    """O "agora" do mundo simulado (15/10/2026), em ISO com o fuso: o simulado não usa o relógio de verdade."""
    return dados_sinteticos.AGORA_DO_MOCK.replace(tzinfo=FUSO).isoformat(timespec="minutes")


def _resumo_da_lista(chamado):
    """Uma linha da busca do modo simulado, no mesmo formato da busca de verdade."""
    return {
        "chave_jira": chamado["chave_jira"], "resumo": chamado["resumo"], "situacao": chamado["situacao"],
        "tipo": chamado["tipo"], "prioridade": chamado["prioridade"], "prazo_em": None,
        "atualizado_em": chamado["atualizado_em"],
    }


class ChamadosSimulados:
    """Os chamados do modo simulado, em memória: dois de exemplo por projeto e os que a plataforma abrir."""

    def __init__(self):
        self._trava = threading.Lock()
        self._chamados = {}
        self._proximo = {}
        self._responsaveis = {}  # chave -> {"id_conta", "nome"}; chamado sem entrada está sem responsável

    def _semear(self, projeto):
        if projeto in self._proximo:
            return
        exemplos = (
            ("Painel de liquidações lento para o time de recebíveis", "Em andamento", "Tarefa"),
            ("Acesso ao relatório semanal de chargebacks", "Concluído", "Tarefa"),
        )
        for numero, (resumo, situacao, tipo) in enumerate(exemplos, start=1):
            self._chamados[f"{projeto}-{numero}"] = {
                "chave_jira": f"{projeto}-{numero}",
                "resumo": resumo,
                "situacao": situacao,
                "tipo": tipo,
                "prioridade": "Média",
                "criado_em": "2026-10-13T09:00-03:00",
                "atualizado_em": "2026-10-14T16:30-03:00",
                "texto": "Chamado de exemplo do modo de demonstração.",
                "comentarios": [{"criado_em": "2026-10-14T16:30-03:00", "texto": "Em análise pelo time responsável."}],
            }
        self._proximo[projeto] = 101
        for numero, (id_conta, nome) in enumerate(PESSOAS_SIMULADAS[:2], start=1):
            self._responsaveis[f"{projeto}-{numero}"] = {"id_conta": id_conta, "nome": nome}

    def chamado(self, chave):
        with self._trava:
            self._semear(PADRAO_CHAVE.fullmatch(chave).group(1))
            chamado = self._chamados.get(chave)
            return None if chamado is None else {**chamado, "comentarios": list(chamado["comentarios"])}

    def abrir(self, projeto, tipo, resumo, descricao):
        agora = _agora_do_mock()
        with self._trava:
            self._semear(projeto)
            chave = f"{projeto}-{self._proximo[projeto]}"
            self._proximo[projeto] += 1
            self._chamados[chave] = {
                "chave_jira": chave, "resumo": resumo, "situacao": "Aberto", "tipo": tipo, "prioridade": "Média",
                "criado_em": agora, "atualizado_em": agora, "texto": descricao, "comentarios": [],
            }
            return chave

    def comentar(self, chave, texto):
        agora = _agora_do_mock()
        with self._trava:
            self._semear(PADRAO_CHAVE.fullmatch(chave).group(1))
            chamado = self._chamados.get(chave)
            if chamado is None:
                return None
            chamado["comentarios"].insert(0, {"criado_em": agora, "texto": texto})
            chamado["atualizado_em"] = agora
            return str(len(chamado["comentarios"]))

    def buscar(self, projetos, situacao, responsavel, texto, id_conta):
        """(chamados, truncado) dos chamados dos `projetos` que passam nos filtros, os mais recentes primeiro."""
        categorias = CATEGORIAS_DA_SITUACAO[situacao]
        palavras = sem_acento(texto).split()
        achados = []
        with self._trava:
            for projeto in projetos:
                self._semear(projeto)
            for chave, chamado in self._chamados.items():
                dono = self._responsaveis.get(chave)
                categoria = CATEGORIA_DA_SITUACAO_SIMULADA.get(chamado["situacao"])
                conteudo = sem_acento(f"{chamado['resumo']} {chamado['texto']}")
                passa = (
                    PADRAO_CHAVE.fullmatch(chave).group(1) in projetos
                    and (not categorias or categoria in categorias)
                    and (responsavel != "eu" or (dono is not None and dono["id_conta"] == id_conta))
                    and (responsavel != "sem_responsavel" or dono is None)
                    and all(palavra in conteudo for palavra in palavras)
                )
                if passa:
                    achados.append({**_resumo_da_lista(chamado)})
        achados.sort(key=lambda linha: linha["atualizado_em"], reverse=True)
        return achados[:LIMITE_DA_BUSCA], len(achados) > LIMITE_DA_BUSCA

    def responsavel(self, chave):
        with self._trava:
            return self._responsaveis.get(chave)

    def atribuir(self, chave, pessoa):
        """Define a pessoa ({"id_conta", "nome"}) ou, com None, tira o responsável. False se o chamado não existe."""
        with self._trava:
            self._semear(PADRAO_CHAVE.fullmatch(chave).group(1))
            chamado = self._chamados.get(chave)
            if chamado is None:
                return False
            if pessoa is None:
                self._responsaveis.pop(chave, None)
            else:
                self._responsaveis[chave] = pessoa
            chamado["atualizado_em"] = _agora_do_mock()
            return True

    def transicoes(self, chave):
        """As mudanças de situação aceitas agora (None se o chamado não existe): qualquer destino, menos o atual."""
        with self._trava:
            self._semear(PADRAO_CHAVE.fullmatch(chave).group(1))
            chamado = self._chamados.get(chave)
            if chamado is None:
                return None
            return [{"id": destino, "para": destino, "nome": destino} for destino in DESTINOS_SIMULADOS if destino != chamado["situacao"]]

    def mudar_situacao(self, chave, destino):
        with self._trava:
            chamado = self._chamados[chave]
            chamado["situacao"] = destino
            chamado["atualizado_em"] = _agora_do_mock()

    def limpar(self):
        with self._trava:
            self._chamados.clear()
            self._proximo.clear()
            self._responsaveis.clear()


class ConectorJira(ConectorComContaDaPessoa):
    nome = "jira"
    rotulo = "Jira"
    variavel_modo = "JIRA_MODO"
    modo_padrao = "desligado"
    variavel_que_liga = "ATLASSIAN_CLIENT_ID"
    variaveis = (
        "JIRA_MODO", "ATLASSIAN_CLIENT_ID", "ATLASSIAN_CLIENT_SECRET", "ATLASSIAN_REDIRECT_URI", "ATLASSIAN_URL",
        "JIRA_URL", "JIRA_PROJETOS", "JIRA_TIPOS",
    )
    servicos = (
        "autorizacao", "consultar_chamado", "consultar_comentarios", "abrir_chamado", "comentar_chamado",
        "buscar_chamados", "consultar_pessoas", "consultar_transicoes", "atribuir_chamado", "mudar_situacao",
    )
    mensagem_desligada = "Os chamados internos (Jira) não estão ligados nesta plataforma."
    como_ligar = (
        "preencha ATLASSIAN_CLIENT_ID, ATLASSIAN_CLIENT_SECRET, ATLASSIAN_REDIRECT_URI, JIRA_URL, JIRA_PROJETOS e"
        " JIRA_TIPOS (ou use JIRA_MODO=simulado)"
    )
    dica_sem_rede = "Confira a internet, ou use JIRA_MODO=simulado."
    dicas = {
        "ATLASSIAN_CLIENT_ID": (
            "ATLASSIAN_CLIENT_ID inválido: use o Client ID do app OAuth 2.0 (3LO) do console de desenvolvedor"
            " (veja ferramentas/integracoes/jira/README.md)."
        ),
        "ATLASSIAN_CLIENT_SECRET": "ATLASSIAN_CLIENT_SECRET inválido: use o Secret do mesmo app.",
        "ATLASSIAN_REDIRECT_URI": (
            "ATLASSIAN_REDIRECT_URI inválida: o endereço https da rota de retorno do back-end, igual ao cadastrado"
            " no app (sem parâmetros)."
        ),
        "ATLASSIAN_URL": "ATLASSIAN_URL inválida: deixe vazia (usa os endereços da Atlassian).",
        "JIRA_URL": "JIRA_URL inválida: use o endereço do site, como https://empresa.atlassian.net, sem / no fim.",
        "JIRA_PROJETOS": (
            "JIRA_PROJETOS inválida: as chaves dos projetos separadas por vírgula, como KAN,PLAT, com um nome"
            " opcional (KAN:Kanban da plataforma)."
        ),
        "JIRA_TIPOS": "JIRA_TIPOS inválida: os tipos de chamado separados por vírgula, como Tarefa,Bug.",
    }

    def __init__(self):
        super().__init__()
        self.simulados = ChamadosSimulados()
        self.simuladas = simuladas.caixa(self.nome)

    def _urls(self, ambiente):
        bruto = (ambiente.get("ATLASSIAN_URL") or "").strip()
        if not bruto:
            return {
                "autorizacao": f"{HOSTS['login']}/authorize", "token": f"{HOSTS['login']}/oauth/token",
                "sites": f"{HOSTS['api']}/oauth/token/accessible-resources", "jira": f"{HOSTS['api']}/ex/jira",
            }
        raiz = cliente_http.url_base(bruto, "ATLASSIAN_URL")  # testes: um servidor só no lugar dos dois endereços
        return {
            "autorizacao": f"{raiz}/authorize", "token": f"{raiz}/oauth/token",
            "sites": f"{raiz}/oauth/token/accessible-resources", "jira": f"{raiz}/ex/jira",
        }

    def configuracao_oauth(self, ambiente):
        urls = self._urls(ambiente)
        client_id = ambiente.get("ATLASSIAN_CLIENT_ID", "").strip()
        segredo = ambiente.get("ATLASSIAN_CLIENT_SECRET", "").strip()
        if not PADRAO_CLIENT_ID.fullmatch(client_id):
            raise ConfiguracaoInvalida("ATLASSIAN_CLIENT_ID")
        if not PADRAO_SEGREDO.fullmatch(segredo):
            raise ConfiguracaoInvalida("ATLASSIAN_CLIENT_SECRET")
        redirect = cliente_http.url_base(ambiente.get("ATLASSIAN_REDIRECT_URI", ""), "ATLASSIAN_REDIRECT_URI")
        site = self._configuracao(ambiente).url
        return ConfiguracaoOAuth(
            nome=self.nome,
            rotulo=self.rotulo,
            url_de_autorizacao=urls["autorizacao"],
            url_do_token=urls["token"],
            client_id=client_id,
            redirect_uri=redirect,
            client_secret=segredo,
            # consent: a pessoa vê o que está permitindo sempre; audience: a API do Jira (o "serviço" da Atlassian).
            parametros_da_autorizacao={"audience": "api.atlassian.com", "prompt": "consent"},
            escopos_sempre=ESCOPOS_SEMPRE,
            escopos_de_escrita=frozenset({ESCRITA, ESCOPO_DE_PESSOAS}),  # a mensagem pede "escrita" a quem não tem o escopo
            usa_pkce=False,
            token_em_json=True,
            completar=lambda credencial, chamar: self._com_o_site(credencial, chamar, urls["sites"], site),
        )

    def _com_o_site(self, credencial, chamar, url_dos_sites, site):
        """Descobre o cloudid do `site` entre os que a conta enxerga e o guarda na credencial (ao conectar)."""
        cabecalhos = {"Authorization": f"Bearer {credencial.access_token}"}
        dados = chamar("descobrir_site", lambda: pedir("GET", url_dos_sites, cabecalhos=cabecalhos).dados)
        sites = dados if isinstance(dados, list) else []
        for item in sites:
            id_do_site = item.get("id") if isinstance(item, dict) else None
            endereco = item.get("url") if isinstance(item, dict) else None
            if isinstance(endereco, str) and endereco.rstrip("/").lower() == site.lower() and PADRAO_CLOUDID.fullmatch(str(id_do_site)):
                return replace(credencial, conta=urlsplit(site).hostname, extras={**credencial.extras, "cloudid": id_do_site})
        raise AutorizacaoRecusada(MENSAGEM_SITE_NAO_ENCONTRADO, "site_nao_encontrado")

    def classificar_recusa(self, recusa):
        return "conta" if recusa.status == 401 else "acesso"

    def _listas(self, ambiente):
        projetos = [item.split(":", 1)[0] for item in ler_lista(ambiente, "JIRA_PROJETOS", PADRAO_PROJETO_COM_NOME)]
        tipos = ler_lista(ambiente, "JIRA_TIPOS", PADRAO_TIPO)
        return tuple(projetos), tuple(tipos)

    def nomes_dos_projetos(self, ambiente=os.environ):
        """{chave: nome legível} dos projetos com nome no .env (no simulado sem lista, o de exemplo)."""
        if self.modo(ambiente) == "simulado" and not self._listas(ambiente)[0]:
            return dict(NOMES_SIMULADOS)
        itens = (item.partition(":") for item in ler_lista(ambiente, "JIRA_PROJETOS", PADRAO_PROJETO_COM_NOME))
        return {chave: nome.strip() for chave, _, nome in itens if nome.strip()}

    def _configuracao(self, ambiente):
        url = cliente_http.url_base(ambiente.get("JIRA_URL", ""), "JIRA_URL")
        projetos, tipos = self._listas(ambiente)
        if not projetos:
            raise ConfiguracaoInvalida("JIRA_PROJETOS")
        if not tipos:
            raise ConfiguracaoInvalida("JIRA_TIPOS")
        return ConfiguracaoJira(url, projetos, tipos)

    def conferir_configuracao(self, ambiente=os.environ):
        self.configuracao_oauth(ambiente)

    def destinos(self, ambiente=os.environ):
        """(projetos, tipos) liberados agora. No simulado sem lista no .env: os de exemplo."""
        if self.modo(ambiente) == "simulado":
            projetos, tipos = self._listas(ambiente)
            return projetos or PROJETOS_SIMULADOS, tipos or TIPOS_SIMULADOS
        return self._listas(ambiente)

    def exigir_chave(self, chave, ambiente=os.environ):
        """A chave do chamado, se tem o formato e é de um projeto liberado; senão `DestinoNaoPermitido`."""
        achado = PADRAO_CHAVE.fullmatch(chave) if isinstance(chave, str) else None
        if achado is None:
            raise ValueError("chave fora do formato")
        self.exigir_destino(achado.group(1), self.destinos(ambiente)[0])
        return chave

    def chave_para_ferramenta(self, chave, ambiente=os.environ):
        """A chave pedida pelo modelo, em maiúsculas, já conferida; senão `parametro_invalido` dizendo o porquê."""
        chave = chave.strip().upper()
        if not PADRAO_CHAVE.fullmatch(chave):
            raise ErroFerramenta("parametro_invalido", "A chave do chamado deve ser como KAN-123.")
        try:
            return self.exigir_chave(chave, ambiente)
        except DestinoNaoPermitido:
            liberados = ", ".join(self.destinos(ambiente)[0]) or "nenhum"
            mensagem = f"Esse projeto não está liberado nesta plataforma. Projetos liberados: {liberados}."
            raise ErroFerramenta("parametro_invalido", mensagem) from None

    def _url_da_api(self, ambiente, id_usuario, *segmentos):
        """`https://api.atlassian.com/ex/jira/<cloudid>/rest/api/3/...` com o site que a conta da pessoa enxerga."""
        fluxo = self.fluxo(ambiente)
        credencial = fluxo.provedor.ler(id_usuario, self.nome)
        cloudid = credencial.extras.get("cloudid") if credencial else None
        if not isinstance(cloudid, str) or not PADRAO_CLOUDID.fullmatch(cloudid):
            raise credenciais.ContaNaoLigada(self.rotulo)  # conta ligada sem o site: a pessoa conecta de novo
        return cliente_http.montar_url(self._urls(ambiente)["jira"], cloudid, "rest", "api", "3", *segmentos)

    def chamado(self, id_usuario, chave, ambiente=os.environ, com_responsavel=False):
        """O chamado `chave` com os últimos comentários, ou None se não existe (ou a conta da pessoa não vê).

        `com_responsavel`: junta `responsavel` ({"id_conta", "nome"} ou None), para quem monta uma prévia."""
        modo = self._ligado(ambiente)
        self.exigir_chave(chave, ambiente)
        if modo == "simulado":
            chamado = self.simulados.chamado(chave)
            if chamado is None:
                return None
            total = len(chamado["comentarios"])
            chamado["comentarios"] = chamado["comentarios"][:COMENTARIOS_POR_CONSULTA]
            extra = {"responsavel": self.simulados.responsavel(chave)} if com_responsavel else {}
            return {**chamado, **extra, "total_comentarios": total, "fonte": FONTE_SIMULADA}
        url = self._url_da_api(ambiente, id_usuario, "issue", chave)
        campos = f"{CAMPOS_DO_CHAMADO},assignee" if com_responsavel else CAMPOS_DO_CHAMADO
        resposta = self._pedir_da_pessoa(
            ambiente, id_usuario, "consultar_chamado", {LEITURA}, "GET", url, parametros={"fields": campos}
        )
        if resposta.status == 404:
            return None
        chamado = _chamado_do_jira(resposta.dados, chave, com_responsavel)
        url_comentarios = self._url_da_api(ambiente, id_usuario, "issue", chave, "comment")
        parametros = {"orderBy": "-created", "startAt": 0, "maxResults": COMENTARIOS_POR_CONSULTA}
        resposta = self._pedir_da_pessoa(
            ambiente, id_usuario, "consultar_comentarios", {LEITURA}, "GET", url_comentarios, parametros=parametros
        )
        comentarios, total = ([], 0) if resposta.status == 404 else _comentarios_do_jira(resposta.dados)
        return {**chamado, "comentarios": comentarios, "total_comentarios": total, "fonte": FONTE_REAL}

    def _escrever(self, servico, ambiente, id_usuario, url, corpo, mensagem_de_recusa, metodo="POST"):
        """Pedido de escrita (POST, ou PUT na atribuição). Recusa (4xx): nada foi criado. Resposta sem o que esperamos
        depois de um 2xx: a ação aconteceu e não sabemos o resultado (`EfeitoIncerto`). O 204 (corpo vazio) é sucesso."""
        try:
            resposta = self._pedir_da_pessoa(ambiente, id_usuario, servico, {ESCRITA}, metodo, url, corpo=corpo)
        except PedidoRecusado:
            raise ErroFerramenta("parametro_invalido", mensagem_de_recusa) from None
        if resposta.status == 404:
            raise ErroFerramenta("nao_encontrado", "Chamado não encontrado no Jira. Nada foi gravado.")
        return resposta.dados

    def abrir(self, id_usuario, projeto, tipo, resumo, descricao, ambiente=os.environ):
        """Abre um chamado com a conta Jira de `id_usuario` e devolve a chave criada (ex.: KAN-123)."""
        modo = self._ligado(ambiente)
        projetos, tipos = self.destinos(ambiente)
        self.exigir_destino(projeto, projetos)
        self.exigir_destino(tipo, tipos)
        if modo == "simulado":
            chave = self.simulados.abrir(projeto, tipo, resumo, descricao)
            self.simuladas.guardar(chave, f"{resumo}\n\n{descricao}")
            return chave
        corpo = {
            "fields": {
                "project": {"key": projeto},
                "issuetype": {"name": tipo},
                "summary": resumo,
                "description": adf_do_texto(descricao),
            }
        }
        url = self._url_da_api(ambiente, id_usuario, "issue")
        dados = self._escrever("abrir_chamado", ambiente, id_usuario, url, corpo, MENSAGEM_RECUSA_AO_ABRIR)
        chave = dados.get("key") if isinstance(dados, dict) else None
        if not isinstance(chave, str) or not chave.startswith(f"{projeto}-") or not PADRAO_CHAVE.fullmatch(chave):
            raise EfeitoIncerto()  # o Jira aceitou o pedido, mas a resposta não diz qual chamado ficou
        return chave

    def comentar(self, id_usuario, chave, texto, ambiente=os.environ):
        """Comenta no chamado `chave` com a conta Jira de `id_usuario` e devolve o id do comentário."""
        modo = self._ligado(ambiente)
        self.exigir_chave(chave, ambiente)
        if modo == "simulado":
            id_comentario = self.simulados.comentar(chave, texto)
            if id_comentario is None:
                raise ErroFerramenta("nao_encontrado", "Chamado não encontrado no Jira. Nada foi gravado.")
            self.simuladas.guardar(chave, texto)
            return id_comentario
        url = self._url_da_api(ambiente, id_usuario, "issue", chave, "comment")
        dados = self._escrever(
            "comentar_chamado", ambiente, id_usuario, url, {"body": adf_do_texto(texto)}, MENSAGEM_RECUSA_AO_COMENTAR
        )
        id_comentario = dados.get("id") if isinstance(dados, dict) else None
        if not isinstance(id_comentario, str) or not PADRAO_ID.fullmatch(id_comentario):
            raise EfeitoIncerto()
        return id_comentario

    def buscar(self, id_usuario, projetos=(), situacao="abertos", responsavel="qualquer", texto="", ambiente=os.environ):
        """(chamados, truncado) da busca nos projetos liberados (todos, se `projetos` vem vazio).

        `situacao` e `responsavel` são as chaves de `CATEGORIAS_DA_SITUACAO` e `RESPONSAVEIS_DA_BUSCA`; o resto vira
        JQL aqui, nunca vem pronto do modelo. "eu" é a conta Atlassian de quem pede (`currentUser()`)."""
        modo = self._ligado(ambiente)
        liberados = self.destinos(ambiente)[0]
        projetos = tuple(self.exigir_destino(projeto, liberados) for projeto in projetos) or tuple(liberados)
        if situacao not in CATEGORIAS_DA_SITUACAO or responsavel not in RESPONSAVEIS_DA_BUSCA:
            raise ValueError("filtro fora da lista")
        texto = _texto_da_busca(texto)
        if modo == "simulado":
            return self.simulados.buscar(projetos, situacao, responsavel, texto, id_usuario)
        url = self._url_da_api(ambiente, id_usuario, "search", "jql")
        parametros = {
            "jql": _jql(projetos, situacao, responsavel, texto), "fields": CAMPOS_DA_LISTA, "maxResults": LIMITE_DA_BUSCA,
        }
        try:
            resposta = self._pedir_da_pessoa(
                ambiente, id_usuario, "buscar_chamados", {LEITURA}, "GET", url, parametros=parametros
            )
        except PedidoRecusado:
            raise ErroFerramenta("parametro_invalido", MENSAGEM_BUSCA_RECUSADA) from None
        dados = resposta.dados
        itens = dados.get("issues") if isinstance(dados, dict) else None
        if not isinstance(itens, list):
            raise RespostaInvalida("resposta fora do formato")
        truncado = bool(dados.get("nextPageToken")) or dados.get("isLast") is False or len(itens) > LIMITE_DA_BUSCA
        return [_chamado_da_lista(item) for item in itens[:LIMITE_DA_BUSCA]], truncado

    def pessoa_da_conta(self, id_usuario, ambiente=os.environ):
        """{"id_conta", "nome"} da conta Jira de quem pede (para "atribuir a mim")."""
        modo = self._ligado(ambiente)
        if modo == "simulado":
            contato = dados_sinteticos.contato_do_funcionario(id_usuario) or {}
            return {"id_conta": id_usuario, "nome": _nome_da_pessoa({"displayName": contato.get("nome")}) or NOME_SIMULADO_DE_QUEM_PEDE}
        url = self._url_da_api(ambiente, id_usuario, "myself")
        resposta = self._pedir_da_pessoa(ambiente, id_usuario, "consultar_pessoas", {ESCOPO_DE_PESSOAS}, "GET", url)
        pessoa = _pessoa_do_jira(resposta.dados)
        if pessoa is None:
            raise RespostaInvalida("resposta fora do formato")
        return pessoa

    def pessoas_atribuiveis(self, id_usuario, chave, consulta, ambiente=os.environ):
        """Até `PESSOAS_NA_RESPOSTA` pessoas que podem receber o chamado `chave` e casam com `consulta` (parte do nome)."""
        modo = self._ligado(ambiente)
        self.exigir_chave(chave, ambiente)
        consulta = " ".join(PADRAO_CONTROLE.sub(" ", consulta).split())
        if modo == "simulado":
            alvo = sem_acento(consulta)
            achadas = [{"id_conta": i, "nome": n} for i, n in PESSOAS_SIMULADAS if alvo in sem_acento(n)]
            return achadas[:PESSOAS_NA_RESPOSTA]
        url = self._url_da_api(ambiente, id_usuario, "user", "assignable", "search")
        parametros = {"issueKey": chave, "query": consulta, "maxResults": PESSOAS_NA_RESPOSTA * 4}
        resposta = self._pedir_da_pessoa(
            ambiente, id_usuario, "consultar_pessoas", {ESCOPO_DE_PESSOAS}, "GET", url, parametros=parametros
        )
        if not isinstance(resposta.dados, list):
            raise RespostaInvalida("resposta fora do formato")
        pessoas = [pessoa for pessoa in (_pessoa_do_jira(item, so_quem_recebe=True) for item in resposta.dados) if pessoa]
        return pessoas[:PESSOAS_NA_RESPOSTA]

    def resolver_responsavel(self, id_usuario, chave, pedido, ambiente=os.environ):
        """(id_conta, rotulo) de quem vai receber o chamado: "eu", "ninguém" (tira o responsável) ou o nome de alguém.

        Nome que não acha ninguém ou acha mais de uma pessoa volta como erro dizendo o que fazer; só nomes aparecem."""
        escolha = sem_acento(pedido)
        if escolha in SEM_RESPONSAVEL:
            return None, ROTULO_SEM_RESPONSAVEL
        if escolha in PROPRIA_PESSOA:
            pessoa = self.pessoa_da_conta(id_usuario, ambiente)
            return pessoa["id_conta"], f"{pessoa['nome']} (você)"
        candidatas = self.pessoas_atribuiveis(id_usuario, chave, pedido, ambiente)
        exatas = [pessoa for pessoa in candidatas if sem_acento(pessoa["nome"]) == escolha]
        achadas = exatas if len(exatas) == 1 else candidatas
        if not achadas:
            raise ErroFerramenta("nao_encontrado", "Não achei ninguém com esse nome que possa receber este chamado.")
        if len(achadas) > 1:
            nomes = ", ".join(pessoa["nome"] for pessoa in achadas)
            raise ErroFerramenta("parametro_invalido", f"Há mais de uma pessoa com esse nome: {nomes}. Peça o nome completo.")
        return achadas[0]["id_conta"], achadas[0]["nome"]

    def atribuir(self, id_usuario, chave, id_conta, ambiente=os.environ):
        """Passa o chamado `chave` para a conta `id_conta` (ou, com None, tira o responsável), com a conta de `id_usuario`."""
        modo = self._ligado(ambiente)
        self.exigir_chave(chave, ambiente)
        if id_conta is not None and not PADRAO_ID_DA_CONTA.fullmatch(id_conta):
            raise ValueError("conta fora do formato")
        if modo == "simulado":
            self._atribuir_simulado(id_usuario, chave, id_conta, ambiente)
            return
        url = self._url_da_api(ambiente, id_usuario, "issue", chave, "assignee")
        self._escrever(
            "atribuir_chamado", ambiente, id_usuario, url, {"accountId": id_conta}, MENSAGEM_RECUSA_AO_ATRIBUIR, metodo="PUT"
        )

    def _atribuir_simulado(self, id_usuario, chave, id_conta, ambiente):
        pessoa = None
        if id_conta is not None:
            conhecidas = {**dict(PESSOAS_SIMULADAS), id_usuario: self.pessoa_da_conta(id_usuario, ambiente)["nome"]}
            if id_conta not in conhecidas:
                raise ErroFerramenta("parametro_invalido", MENSAGEM_RECUSA_AO_ATRIBUIR)
            pessoa = {"id_conta": id_conta, "nome": conhecidas[id_conta]}
        if not self.simulados.atribuir(chave, pessoa):
            raise ErroFerramenta("nao_encontrado", f"{MENSAGEM_CHAMADO_NAO_ENCONTRADO} Nada foi alterado.")
        self.simuladas.guardar(chave, "Responsável removido." if pessoa is None else f"Atribuído a {pessoa['nome']}.")

    def transicoes(self, id_usuario, chave, ambiente=os.environ):
        """As mudanças de situação que o chamado aceita agora: [{"id", "para", "nome"}], `para` é a situação de destino."""
        modo = self._ligado(ambiente)
        self.exigir_chave(chave, ambiente)
        if modo == "simulado":
            lista = self.simulados.transicoes(chave)
            if lista is None:
                raise ErroFerramenta("nao_encontrado", MENSAGEM_CHAMADO_NAO_ENCONTRADO)
            return lista
        url = self._url_da_api(ambiente, id_usuario, "issue", chave, "transitions")
        resposta = self._pedir_da_pessoa(ambiente, id_usuario, "consultar_transicoes", {LEITURA}, "GET", url)
        if resposta.status == 404:
            raise ErroFerramenta("nao_encontrado", MENSAGEM_CHAMADO_NAO_ENCONTRADO)
        lista = resposta.dados.get("transitions") if isinstance(resposta.dados, dict) else None
        if not isinstance(lista, list):
            raise RespostaInvalida("resposta fora do formato")
        return [transicao for transicao in map(_transicao_do_jira, lista) if transicao]

    def mudar_situacao(self, id_usuario, chave, destino, ambiente=os.environ):
        """Passa o chamado para a situação `destino` e devolve o nome dela. A mudança é achada de novo na hora, porque
        o fluxo do chamado pode ter andado desde a prévia."""
        modo = self._ligado(ambiente)
        transicao = transicao_para(self.transicoes(id_usuario, chave, ambiente), destino)
        if transicao is None:
            raise ErroFerramenta("parametro_invalido", "Este chamado não aceita mais essa mudança de situação. Nada foi alterado.")
        if modo == "simulado":
            self.simulados.mudar_situacao(chave, transicao["para"])
            self.simuladas.guardar(chave, f"Situação: {transicao['para']}.")
            return transicao["para"]
        url = self._url_da_api(ambiente, id_usuario, "issue", chave, "transitions")
        corpo = {"transition": {"id": transicao["id"]}}
        self._escrever("mudar_situacao", ambiente, id_usuario, url, corpo, MENSAGEM_RECUSA_AO_MUDAR)
        return transicao["para"]

    def testar(self, ambiente=os.environ):
        """Confere o app OAuth e as listas do .env, sem nenhuma conta de pessoa e sem tocar em chamado."""
        if self._ligado(ambiente) == "simulado":
            return MENSAGEM_TESTE_SIMULADO
        config = self._configuracao(ambiente)
        return (
            f"{self.testar_app(ambiente)} Projetos liberados: {', '.join(config.projetos)}."
            f" Tipos liberados: {', '.join(config.tipos)}."
        )

    def reiniciar(self):
        super().reiniciar()
        self.simulados.limpar()
        self.simuladas.limpar()


CONECTOR = registrar(ConectorJira())
