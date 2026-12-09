"""Servidores de teste do Jira, do Slack e do Telegram, em socket de verdade, no formato das APIs reais.

`ServidorDeApi(responder)` sobe um `ThreadingHTTPServer` em 127.0.0.1 e chama `responder(pedido)` a cada
pedido; `pedido` traz `metodo`, `caminho` (com a query), `cabecalhos` e `corpo` (o JSON lido, ou None). A
função devolve `(status, cabecalhos, corpo_em_bytes)`. Os pedidos ficam em `servidor.pedidos`, para o teste
conferir o que o conector mandou (inclusive o corpo: aqui os dados são sintéticos).

Formatos, da documentação oficial (os valores são inventados):
- Jira Cloud REST v3 pela Atlassian (OAuth 2.0 3LO): https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/
  (oauth/token com corpo JSON, accessible-resources e ex/jira/{cloudid}/rest/api/3/...). Erros como
  {"errorMessages": [...], "errors": {...}}. O token é de cada pessoa.
- Slack Web API: https://docs.slack.dev/reference/methods/oauth.v2.access (token da pessoa em `authed_user`) e
  chat.postMessage. Recusa com HTTP 200 e {"ok": false, "error": "..."}; limite com HTTP 429 e Retry-After.
- Telegram Bot API: https://core.telegram.org/bots/api (sendMessage, getMe, getChat e getUpdates). Recusa com
  {"ok": false, "error_code": 400, "description": "Bad Request: chat not found"}.
"""

import json
import re
import threading
import time
from dataclasses import dataclass
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from ferramentas.integracoes import credenciais

JSON = {"Content-Type": "application/json; charset=utf-8"}

ANA = "F0001"  # a pessoa dos testes (Ana, atendente N1)
ATLASSIAN_CLIENT_ID = "abcdEFGH1234abcdEFGH1234abcd"
ATLASSIAN_CLIENT_SECRET = "segredo-atlassian-teste"
ATLASSIAN_REDIRECT_URI = "http://localhost:8000/conectores/retorno/jira"
JIRA_SITE = "https://stonelab.atlassian.net"
JIRA_CLOUDID = "1a2b3c4d-5e6f-4a1b-8c2d-3e4f5a6b7c8d"
JIRA_TOKEN = "token-jira-teste-token-jira-teste"
JIRA_RENOVACAO = "renovacao-de-teste-do-jira-0123456789"
JIRA_PROJETOS = "KAN,PLAT"
JIRA_TIPOS = "Tarefa,Bug"
SLACK_CLIENT_ID = "1111111111.2222222222"
SLACK_CLIENT_SECRET = "segredoslackteste"
SLACK_REDIRECT_URI = "http://localhost:8000/conectores/retorno/slack"
SLACK_TOKEN = "xoxp-1111111111-2222222222-3333333333-tokendeteste"
SLACK_CANAIS = "financeiro:C0123ABCD,plantao:C0456EFGH,arquivado:C0789IJKL"
TELEGRAM_TOKEN = "123456789:AAH-token-de-teste-do-telegram-abcdefg"
TELEGRAM_CHATS = "plantao:-1001234567890,coordenacao:987654321"
TELEGRAM_BOT = "stonelab_plataforma_bot"


@dataclass
class Pedido:
    metodo: str
    caminho: str
    cabecalhos: dict
    corpo: object
    formulario: dict | None = None  # corpo application/x-www-form-urlencoded (endereço de token do Slack)

    @property
    def rota(self):
        return urlsplit(self.caminho).path

    @property
    def consulta(self):
        return parse_qs(urlsplit(self.caminho).query)


def resposta_json(dados, status=200, extra=None):
    return status, {**JSON, **(extra or {})}, json.dumps(dados, ensure_ascii=False).encode()


class _Atendimento(BaseHTTPRequestHandler):
    def _atender(self):
        servidor = self.server
        tamanho = int(self.headers.get("Content-Length") or 0)
        bruto = self.rfile.read(tamanho) if tamanho else b""
        formulario = None
        try:
            corpo = json.loads(bruto) if bruto else None
        except ValueError:
            corpo = bruto
            if "x-www-form-urlencoded" in self.headers.get("Content-Type", ""):
                formulario = {k: v[0] for k, v in parse_qs(bruto.decode(), keep_blank_values=True).items()}
        pedido = Pedido(self.command, self.path, {k.lower(): v for k, v in self.headers.items()}, corpo, formulario)
        servidor.pedidos.append(pedido)
        if servidor.atraso:
            time.sleep(servidor.atraso)
        status, cabecalhos, resposta = servidor.responder(pedido)
        if status is None:  # derrubar a conexão sem responder (o pedido já chegou)
            self.close_connection = True
            return
        self.send_response(status)
        for nome, valor in cabecalhos.items():
            self.send_header(nome, valor)
        self.send_header("Content-Length", str(len(resposta)))
        self.end_headers()
        self.wfile.write(resposta)

    do_GET = do_POST = do_PUT = _atender

    def log_message(self, *args):
        return


class ServidorDeApi(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, responder, atraso=0.0):
        super().__init__(("127.0.0.1", 0), _Atendimento)
        self.responder = responder
        self.atraso = atraso
        self.pedidos = []
        self._linha = threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"

    def __enter__(self):
        self._linha.start()
        return self

    def __exit__(self, *erro):
        self.shutdown()
        self.server_close()


# --- Jira ------------------------------------------------------------------------------------------------


def adf(*paragrafos):
    return {
        "type": "doc",
        "version": 1,
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": p}]} for p in paragrafos],
    }


def _comentario(numero, texto, quando):
    return {
        "id": str(10000 + numero),
        "author": {"accountId": "5b10ac8d82e05b22cc7d4ef5", "displayName": "Maria Analista", "emailAddress": "maria@stonelab.example"},
        "body": adf(texto),
        "created": quando,
        "updated": quando,
    }


def _pessoa_do_jira(id_conta, nome, tipo="atlassian", ativa=True):
    return {
        "accountId": id_conta,
        "displayName": nome,
        "emailAddress": f"{id_conta}@stonelab.example",
        "accountType": tipo,
        "active": ativa,
    }


def _chamado_simples(projeto, resumo, situacao, categoria, responsavel, atualizado):
    return {
        "summary": resumo,
        "status": {"name": situacao, "statusCategory": {"key": categoria}},
        "issuetype": {"name": "Tarefa"},
        "priority": {"name": "Média"},
        "created": "2026-11-10T10:00:00.000-0300",
        "updated": atualizado,
        "description": adf(f"Detalhes de: {resumo}"),
        "project": {"key": projeto},
        "assignee": responsavel,
        "comentarios": [],
    }


CATEGORIAS_DO_JIRA = {"To Do": "new", "In Progress": "indeterminate", "Done": "done"}


class JiraDeTeste:
    """Um Jira em memória: projetos KAN e PLAT, tipos por projeto, o chamado KAN-7 com 7 comentários, pessoas e fluxo."""

    def __init__(self):
        self.tipos_por_projeto = {"KAN": {"Tarefa", "Bug"}, "PLAT": {"Tarefa"}, "RH": {"Tarefa"}}
        self.chamados = {
            "KAN-7": {
                "summary": "Painel de liquidações lento",
                "status": {"name": "Em andamento", "statusCategory": {"key": "indeterminate"}},
                "issuetype": {"name": "Tarefa"},
                "priority": {"name": "Alta"},
                "created": "2026-11-20T10:15:30.000-0300",
                "updated": "2026-11-21T09:00:00.000-0300",
                "description": adf("O painel demora 40 s.", "Afeta o time de recebíveis."),
                "project": {"key": "KAN"},
                "comentarios": [
                    _comentario(n, f"Comentário {n}", f"2026-11-2{n % 10}T0{n}:00:00.000-0300") for n in range(1, 8)
                ],
            },
            "RH-1": {"summary": "Chamado de outro projeto", "project": {"key": "RH"}, "comentarios": []},
        }
        self.pessoas = {
            "conta-ana": _pessoa_do_jira("conta-ana", "Ana Atendente"),
            "conta-bruno": _pessoa_do_jira("conta-bruno", "Bruno Lima"),
            "conta-carla-s": _pessoa_do_jira("conta-carla-s", "Carla Souza"),
            "conta-carla-d": _pessoa_do_jira("conta-carla-d", "Carla Dias"),
            "conta-robo": _pessoa_do_jira("conta-robo", "Robô de automação", tipo="app"),
            "conta-inativa": _pessoa_do_jira("conta-inativa", "Diego Desligado", ativa=False),
        }
        self.contas = {ANA: "conta-ana"}  # pessoa da plataforma -> conta Atlassian
        self.chamados["KAN-7"]["assignee"] = self.pessoas["conta-bruno"]
        self.chamados["KAN-8"] = _chamado_simples(
            "KAN", "Acesso ao relatório semanal de chargebacks", "A fazer", "new", None, "2026-11-22T09:00:00.000-0300"
        )
        self.chamados["KAN-9"] = _chamado_simples(
            "KAN", "Revisar regras de antecipação", "Concluído", "done", self.pessoas["conta-ana"],
            "2026-11-19T09:00:00.000-0300",
        )
        self.chamados["PLAT-3"] = _chamado_simples(
            "PLAT", "Ajustar o painel de atendimento", "Em andamento", "indeterminate", self.pessoas["conta-ana"],
            "2026-11-23T09:00:00.000-0300",
        )
        # situação de hoje -> [(id, nome da mudança, situação de destino)]
        self.fluxo = {
            "A fazer": [("11", "Iniciar", "Em andamento"), ("31", "Concluir", "Concluído")],
            "Em andamento": [("21", "Voltar", "A fazer"), ("31", "Concluir", "Concluído")],
            "Concluído": [("41", "Reabrir", "Em andamento")],
        }
        self.categoria_da_situacao = {"A fazer": "new", "Em andamento": "indeterminate", "Concluído": "done"}
        self.consultas_jql = []
        self.sem_permissao_de_atribuir = False
        self.exigir_resolucao = False  # o fluxo pede um campo que a plataforma não preenche
        self.proximo = 124
        self.tokens = {JIRA_TOKEN: ANA}  # token de acesso -> pessoa
        self.codigos = {}
        self.renovacoes = {JIRA_RENOVACAO: ANA}
        self.sites = [{"id": JIRA_CLOUDID, "url": JIRA_SITE, "name": "stonelab", "scopes": ["read:jira-work"]}]
        self.contador = 0
        self.escopos_do_app = "read:jira-work write:jira-work read:jira-user offline_access"

    def consentir(self, usuario, url_de_autorizacao):
        """A pessoa clica em "permitir": devolve o `code` e o `state` que viriam no endereço de retorno."""
        consulta = {k: v[0] for k, v in parse_qs(urlsplit(url_de_autorizacao).query).items()}
        assert consulta["audience"] == "api.atlassian.com" and consulta["prompt"] == "consent"
        assert consulta["client_id"] == ATLASSIAN_CLIENT_ID and consulta["redirect_uri"] == ATLASSIAN_REDIRECT_URI
        assert "code_challenge" not in consulta and "offline_access" in consulta["scope"].split()
        self.contador += 1
        codigo = f"codigo-do-jira-{self.contador}"
        self.codigos[codigo] = usuario
        return codigo, consulta["state"]

    def _token(self, usuario):
        self.contador += 1
        acesso = f"token-de-acesso-do-jira-{self.contador}-0123456789"
        renovacao = f"renovacao-do-jira-{self.contador}-0123456789"
        self.tokens[acesso] = usuario
        self.renovacoes[renovacao] = usuario
        return resposta_json(
            {"access_token": acesso, "expires_in": 3600, "token_type": "Bearer", "refresh_token": renovacao,
             "scope": self.escopos_do_app}
        )

    def _endereco_de_token(self, pedido):
        corpo = pedido.corpo if isinstance(pedido.corpo, dict) else {}
        if corpo.get("client_id") != ATLASSIAN_CLIENT_ID or corpo.get("client_secret") != ATLASSIAN_CLIENT_SECRET:
            return resposta_json({"error": "access_denied", "error_description": "Unauthorized"}, 403)
        if corpo.get("grant_type") == "authorization_code":
            usuario = self.codigos.pop(corpo.get("code"), None)
            if usuario is None or corpo.get("redirect_uri") != ATLASSIAN_REDIRECT_URI:
                return resposta_json({"error": "invalid_grant", "error_description": "código vencido"}, 403)
            return self._token(usuario)
        if corpo.get("grant_type") == "refresh_token":
            usuario = self.renovacoes.get(corpo.get("refresh_token"))
            if usuario is None:
                return resposta_json({"error": "invalid_grant", "error_description": "revogado"}, 403)
            return self._token(usuario)
        return resposta_json({"error": "unsupported_grant_type"}, 400)

    def _nao_encontrado(self):
        return resposta_json({"errorMessages": ["Issue does not exist or you do not have permission to see it."], "errors": {}}, 404)

    def __call__(self, pedido):
        if pedido.rota == "/oauth/token":
            return self._endereco_de_token(pedido)
        autorizacao = pedido.cabecalhos.get("authorization", "")
        if self.tokens.get(autorizacao.removeprefix("Bearer ")) is None:
            return resposta_json({"code": 401, "message": "Unauthorized"}, 401)
        if pedido.rota == "/oauth/token/accessible-resources":
            return resposta_json(self.sites)
        partes = pedido.rota.strip("/").split("/")
        if partes[:3] != ["ex", "jira", JIRA_CLOUDID] or partes[3:6] != ["rest", "api", "3"]:
            return resposta_json({"errorMessages": ["not found"]}, 404)
        partes = partes[6:]
        if partes == ["issue"] and pedido.metodo == "POST":
            return self._criar(pedido.corpo)
        if partes == ["search", "jql"] and pedido.metodo == "GET":
            return self._buscar(pedido.consulta, self.contas[self.tokens[autorizacao.removeprefix("Bearer ")]])
        if partes == ["myself"] and pedido.metodo == "GET":
            return resposta_json(self.pessoas[self.contas[self.tokens[autorizacao.removeprefix("Bearer ")]]])
        if partes == ["user", "assignable", "search"] and pedido.metodo == "GET":
            return self._pessoas_para_atribuir(pedido.consulta)
        if len(partes) >= 2 and partes[0] == "issue":
            chamado = self.chamados.get(partes[1])
            if chamado is None:
                return self._nao_encontrado()
            if len(partes) == 2:
                campos = {k: v for k, v in chamado.items() if k != "comentarios"}
                return resposta_json({"id": "10007", "key": partes[1], "fields": campos})
            if partes[2:] == ["assignee"] and pedido.metodo == "PUT":
                return self._atribuir(chamado, pedido.corpo)
            if partes[2:] == ["transitions"] and pedido.metodo == "GET":
                return self._transicoes(chamado)
            if partes[2:] == ["transitions"] and pedido.metodo == "POST":
                return self._mudar_situacao(chamado, pedido.corpo)
            if partes[2] == "comment" and pedido.metodo == "GET":
                return self._comentarios(chamado, pedido.consulta)
            if partes[2] == "comment" and pedido.metodo == "POST":
                novo = _comentario(len(chamado["comentarios"]) + 50, "", "2026-11-22T10:00:00.000-0300")
                novo["body"] = pedido.corpo.get("body")
                chamado["comentarios"].append(novo)
                return resposta_json(novo, 201)
        return resposta_json({"errorMessages": ["not found"]}, 404)

    def _buscar(self, consulta, conta_de_quem_pede):
        """O que a JQL do conector pede, no formato que ele manda (project in, statusCategory in, assignee, text ~)."""
        jql = consulta["jql"][0]
        self.consultas_jql.append(jql)
        maximo = int(consulta.get("maxResults", ["50"])[0])
        projetos = re.findall(r'"([^"]+)"', re.search(r"project in \(([^)]*)\)", jql).group(1))
        categorias = re.search(r"statusCategory in \(([^)]*)\)", jql)
        categorias = {CATEGORIAS_DO_JIRA[c] for c in re.findall(r'"([^"]+)"', categorias.group(1))} if categorias else None
        palavras = re.search(r'text ~ "([^"]*)"', jql)
        palavras = palavras.group(1).casefold().split() if palavras else []
        achados = []
        for chave, chamado in self.chamados.items():
            dono = chamado.get("assignee")
            conteudo = (chamado.get("summary", "") + json.dumps(chamado.get("description", ""), ensure_ascii=False)).casefold()
            passa = (
                chamado.get("project", {}).get("key") in projetos
                and (categorias is None or chamado["status"]["statusCategory"]["key"] in categorias)
                and ("assignee = currentUser()" not in jql or (dono or {}).get("accountId") == conta_de_quem_pede)
                and ("assignee is EMPTY" not in jql or dono is None)
                and all(palavra in conteudo for palavra in palavras)
            )
            if passa:
                achados.append((chave, chamado))
        achados.sort(key=lambda par: par[1]["updated"], reverse=True)
        campos = ("summary", "status", "issuetype", "priority", "updated", "duedate")
        itens = [
            {"id": chave, "key": chave, "fields": {c: v for c, v in chamado.items() if c in campos}}
            for chave, chamado in achados[:maximo]
        ]
        resposta = {"issues": itens, "isLast": len(achados) <= maximo}
        if len(achados) > maximo:
            resposta["nextPageToken"] = "proxima-pagina"
        return resposta_json(resposta)

    def _pessoas_para_atribuir(self, consulta):
        busca = consulta.get("query", [""])[0].casefold()
        encontradas = [p for p in self.pessoas.values() if busca in p["displayName"].casefold()]
        return resposta_json(encontradas[: int(consulta.get("maxResults", ["50"])[0])])

    def _atribuir(self, chamado, corpo):
        if self.sem_permissao_de_atribuir:
            return resposta_json({"errorMessages": ["You do not have permission to assign issues."], "errors": {}}, 403)
        id_conta = corpo.get("accountId") if isinstance(corpo, dict) else None
        if id_conta is not None and id_conta not in self.pessoas:
            return resposta_json({"errorMessages": [], "errors": {"assignee": "User does not exist."}}, 400)
        chamado["assignee"] = self.pessoas[id_conta] if id_conta else None
        return 204, {}, b""

    def _transicoes(self, chamado):
        lista = [
            {"id": id_, "name": nome, "to": {"name": destino, "statusCategory": {"key": self.categoria_da_situacao[destino]}}}
            for id_, nome, destino in self.fluxo[chamado["status"]["name"]]
        ]
        return resposta_json({"transitions": lista})

    def _mudar_situacao(self, chamado, corpo):
        id_ = ((corpo or {}).get("transition") or {}).get("id")
        escolhida = next((t for t in self.fluxo[chamado["status"]["name"]] if t[0] == id_), None)
        if escolhida is None:
            return resposta_json({"errorMessages": ["Transition is not valid for this issue."], "errors": {}}, 400)
        if self.exigir_resolucao:
            return resposta_json({"errorMessages": [], "errors": {"resolution": "Resolution is required."}}, 400)
        destino = escolhida[2]
        chamado["status"] = {"name": destino, "statusCategory": {"key": self.categoria_da_situacao[destino]}}
        return 204, {}, b""

    def _comentarios(self, chamado, consulta):
        maximo = int(consulta.get("maxResults", ["50"])[0])
        lista = sorted(chamado["comentarios"], key=lambda c: c["created"], reverse=consulta.get("orderBy") == ["-created"])
        return resposta_json({"startAt": 0, "maxResults": maximo, "total": len(lista), "comments": lista[:maximo]})

    def _criar(self, corpo):
        campos = corpo.get("fields", {}) if isinstance(corpo, dict) else {}
        projeto = campos.get("project", {}).get("key")
        tipo = campos.get("issuetype", {}).get("name")
        erros = {}
        if projeto not in self.tipos_por_projeto:
            erros["project"] = "valid project is required"
        elif tipo not in self.tipos_por_projeto[projeto]:
            erros["issuetype"] = "Specify a valid issue type"
        if not campos.get("summary") or "\n" in campos.get("summary", ""):
            erros["summary"] = "You must specify a summary of the issue."
        if erros:
            return resposta_json({"errorMessages": [], "errors": erros}, 400)
        chave = f"{projeto}-{self.proximo}"
        self.proximo += 1
        self.chamados[chave] = {**campos, "comentarios": []}
        return resposta_json({"id": "10100", "key": chave, "self": f"https://stonelab.atlassian.net/rest/api/3/issue/{chave}"}, 201)


def ambiente_do_jira(servidor, **extra):
    return {
        "ATLASSIAN_URL": servidor.url,
        "ATLASSIAN_CLIENT_ID": ATLASSIAN_CLIENT_ID,
        "ATLASSIAN_CLIENT_SECRET": ATLASSIAN_CLIENT_SECRET,
        "ATLASSIAN_REDIRECT_URI": ATLASSIAN_REDIRECT_URI,
        "JIRA_URL": JIRA_SITE,
        "JIRA_PROJETOS": JIRA_PROJETOS,
        "JIRA_TIPOS": JIRA_TIPOS,
        **extra,
    }


def ligar_jira(
    pessoa=ANA, escopos=("read:jira-work", "write:jira-work", "read:jira-user", "offline_access"), token=JIRA_TOKEN
):
    """A pessoa já tem a conta Jira ligada (sem passar pela tela de consentimento)."""
    credenciais.provedor().guardar(
        pessoa,
        "jira",
        credenciais.Credencial(
            token, credenciais.agora() + timedelta(hours=1), frozenset(escopos), JIRA_RENOVACAO, "stonelab.atlassian.net",
            {"cloudid": JIRA_CLOUDID},
        ),
    )


# --- Slack -----------------------------------------------------------------------------------------------


class SlackDeTeste:
    """Um Slack em memória: cada pessoa tem o token dela (`oauth.v2.access`); C0789IJKL está arquivado e o resto não existe."""

    def __init__(self):
        self.publicadas = []
        self.recusa_seguinte = None  # força um {"ok": false, "error": ...} no próximo chat.postMessage
        self.tokens = {SLACK_TOKEN: ANA}  # token da pessoa -> pessoa
        self.codigos = {}
        self.revogados = []
        self.contador = 0
        self.escopo_concedido = "chat:write"
        # Leitura e escrita nos canais: os do .env de teste, da mais antiga para a mais nova (o Slack devolve ao contrário).
        self.historico = {"C0123ABCD": [], "C0456EFGH": []}
        self.reacoes = []  # (canal, ts, nome)
        self.canais_criados = []  # o que `conversations.create` recebeu

    def consentir(self, usuario, url_de_autorizacao, escopos="chat:write"):
        """A pessoa clica em "permitir": devolve o `code` e o `state` que viriam no endereço de retorno.

        `escopos`: o que a tela de consentimento deve estar pedindo (separado por vírgula, em qualquer ordem)."""
        consulta = {k: v[0] for k, v in parse_qs(urlsplit(url_de_autorizacao).query).items()}
        assert set(consulta["user_scope"].split(",")) == set(escopos.split(",")) and "scope" not in consulta  # só o da pessoa
        assert consulta["client_id"] == SLACK_CLIENT_ID and consulta["redirect_uri"] == SLACK_REDIRECT_URI
        assert "code_challenge" not in consulta
        self.contador += 1
        codigo = f"codigo-do-slack-{self.contador}"
        self.codigos[codigo] = usuario
        return codigo, consulta["state"]

    def _endereco_de_token(self, pedido):
        f = pedido.formulario or {}
        if f.get("client_id") != SLACK_CLIENT_ID or f.get("client_secret") != SLACK_CLIENT_SECRET:
            return resposta_json({"ok": False, "error": "invalid_client_id"})
        usuario = self.codigos.pop(f.get("code"), None)
        if usuario is None or f.get("redirect_uri") != SLACK_REDIRECT_URI:
            return resposta_json({"ok": False, "error": "invalid_code"})
        self.contador += 1
        token = f"xoxp-1111111111-2222222222-{self.contador:010d}-tokendeteste"
        self.tokens[token] = usuario
        return resposta_json(
            {"ok": True, "app_id": "A0001", "team": {"id": "T0001", "name": "Stonelab"},
             "authed_user": {"id": "U0001", "scope": self.escopo_concedido, "access_token": token, "token_type": "user"}}
        )

    def __call__(self, pedido):
        if pedido.rota == "/oauth.v2.access":
            return self._endereco_de_token(pedido)
        token = pedido.cabecalhos.get("authorization", "").removeprefix("Bearer ")
        if pedido.rota == "/auth.revoke":
            self.revogados.append((pedido.formulario or {}).get("token") or token)
            return resposta_json({"ok": True, "revoked": True})
        if token not in self.tokens:
            return resposta_json({"ok": False, "error": "invalid_auth"})
        if pedido.rota == "/chat.postMessage" and pedido.metodo == "POST":
            if self.recusa_seguinte:
                erro, self.recusa_seguinte = self.recusa_seguinte, None
                if erro == "ratelimited":
                    return resposta_json({"ok": False, "error": "ratelimited"}, 429, {"Retry-After": "30"})
                return resposta_json({"ok": False, "error": erro})
            canal = pedido.corpo.get("channel")
            if canal == "C0789IJKL":
                return resposta_json({"ok": False, "error": "is_archived"})
            if canal not in ("C0123ABCD", "C0456EFGH"):
                return resposta_json({"ok": False, "error": "channel_not_found"})
            self.publicadas.append(pedido.corpo)
            ts = f"1700000000.{len(self.publicadas):06d}"
            return resposta_json({"ok": True, "channel": canal, "ts": ts, "message": {"text": pedido.corpo.get("text"), "ts": ts}})
        if pedido.rota in ("/conversations.history", "/conversations.replies"):
            return self._ler(pedido)
        if pedido.rota == "/reactions.add" and pedido.metodo == "POST":
            return self._reagir(pedido)
        if pedido.rota == "/conversations.create" and pedido.metodo == "POST":
            return self._criar_canal(pedido)
        return resposta_json({"ok": False, "error": "unknown_method"}, 404)

    def _recusa(self):
        if self.recusa_seguinte:
            erro, self.recusa_seguinte = self.recusa_seguinte, None
            if erro == "ratelimited":
                return resposta_json({"ok": False, "error": "ratelimited"}, 429, {"Retry-After": "30"})
            return resposta_json({"ok": False, "error": erro})
        return None

    def adicionar(self, canal, ts, texto, usuario="U0002", **extra):
        """Põe uma mensagem no canal (a ordem de chamada é a ordem do tempo)."""
        self.historico[canal].append({"type": "message", "user": usuario, "text": texto, "ts": ts, **extra})

    def _ler(self, pedido):
        if (recusa := self._recusa()) is not None:
            return recusa
        consulta = {k: v[0] for k, v in pedido.consulta.items()}
        mensagens = self.historico.get(consulta.get("channel"))
        if mensagens is None:
            return resposta_json({"ok": False, "error": "channel_not_found"})
        limite = int(consulta.get("limit", 100))
        if pedido.rota == "/conversations.replies":
            raiz = [m for m in mensagens if m["ts"] == consulta.get("ts")]
            if not raiz:
                return resposta_json({"ok": False, "error": "thread_not_found"})
            lista = raiz + [m for m in mensagens if m.get("thread_ts") == consulta["ts"] and m["ts"] != consulta["ts"]]
        else:
            lista = [m for m in mensagens if m.get("thread_ts") in (None, m["ts"])][::-1]  # respostas não vêm no canal
            if "latest" in consulta:
                fim = float(consulta["latest"])
                lista = [m for m in lista if float(m["ts"]) < fim or (consulta.get("inclusive") == "true" and float(m["ts"]) == fim)]
        return resposta_json({"ok": True, "messages": lista[:limite], "has_more": len(lista) > limite})

    def _reagir(self, pedido):
        if (recusa := self._recusa()) is not None:
            return recusa
        canal, ts, nome = (pedido.corpo.get(chave) for chave in ("channel", "timestamp", "name"))
        if canal not in self.historico:
            return resposta_json({"ok": False, "error": "channel_not_found"})
        if not any(m["ts"] == ts for m in self.historico[canal]):
            return resposta_json({"ok": False, "error": "message_not_found"})
        if (canal, ts, nome) in self.reacoes:
            return resposta_json({"ok": False, "error": "already_reacted"})
        self.reacoes.append((canal, ts, nome))
        return resposta_json({"ok": True})

    def _criar_canal(self, pedido):
        if (recusa := self._recusa()) is not None:
            return recusa
        nome = pedido.corpo.get("name")
        if any(criado["name"] == nome for criado in self.canais_criados):
            return resposta_json({"ok": False, "error": "name_taken"})
        self.canais_criados.append(dict(pedido.corpo))
        return resposta_json({"ok": True, "channel": {"id": f"C0NEW{len(self.canais_criados):05d}", "name": nome}})


def ambiente_do_slack(servidor, **extra):
    return {
        "SLACK_URL": servidor.url,
        "SLACK_CLIENT_ID": SLACK_CLIENT_ID,
        "SLACK_CLIENT_SECRET": SLACK_CLIENT_SECRET,
        "SLACK_REDIRECT_URI": SLACK_REDIRECT_URI,
        "SLACK_CANAIS": SLACK_CANAIS,
        **extra,
    }


def ligar_slack(pessoa=ANA, token=SLACK_TOKEN, escopos=("chat:write",)):
    """A pessoa já tem a conta Slack ligada (sem passar pela tela de consentimento), com os `escopos` que permitiu."""
    credenciais.provedor().guardar(
        pessoa, "slack", credenciais.Credencial(token, credenciais.SEM_VALIDADE, frozenset(escopos), None, "Stonelab")
    )


# --- Telegram --------------------------------------------------------------------------------------------


class TelegramDeTeste:
    """O bot está nos chats -1001234567890 e 987654321; qualquer outro chat não existe para ele."""

    def __init__(self):
        self.enviadas = []
        self.mensagens_do_bot = []  # o que as pessoas escreveram ao bot (getUpdates), ainda não confirmado
        self._ultimo_update = 900
        self._chats_privados = set()  # quem já escreveu ao bot, mesmo depois de confirmado

    def pessoa_escreve(self, texto, chat_id=555000111, tipo="private", nome="Ana"):
        """A pessoa abre o link do bot e toca em Iniciar (ou escreve algo)."""
        self._ultimo_update += 1  # como no Telegram, o update_id só cresce
        self._chats_privados.add(str(chat_id))
        numero = self._ultimo_update - 900
        self.mensagens_do_bot.append(
            {"update_id": self._ultimo_update, "message": {"message_id": numero, "text": texto, "date": 1700000000,
                                                    "chat": {"id": chat_id, "type": tipo, "first_name": nome}}}
        )

    def _chats_do_bot(self):
        """Os grupos em que o bot está e os chats privados de quem já escreveu para ele."""
        return {"-1001234567890", "987654321"} | self._chats_privados

    def __call__(self, pedido):
        prefixo = f"/bot{TELEGRAM_TOKEN}/"
        if not pedido.rota.startswith(prefixo):
            return resposta_json({"ok": False, "error_code": 401, "description": "Unauthorized"}, 401)
        metodo = pedido.rota[len(prefixo):]
        if metodo == "getMe":
            return resposta_json({"ok": True, "result": {"id": 123456789, "is_bot": True, "first_name": "Plataforma",
                                                         "username": TELEGRAM_BOT}})
        if metodo == "getUpdates":  # `offset` confirma (apaga) tudo antes dele; `limit` corta o lote
            offset = int(pedido.consulta.get("offset", ["0"])[0])
            limite = int(pedido.consulta.get("limit", ["100"])[0])
            self.mensagens_do_bot[:] = [m for m in self.mensagens_do_bot if m["update_id"] >= offset]
            return resposta_json({"ok": True, "result": self.mensagens_do_bot[:limite]})
        if metodo == "getChat":
            chat_id = pedido.consulta.get("chat_id", [""])[0]
            if chat_id not in self._chats_do_bot():
                return resposta_json({"ok": False, "error_code": 400, "description": "Bad Request: chat not found"}, 400)
            return resposta_json({"ok": True, "result": {"id": int(chat_id), "type": "group", "title": "Plantão"}})
        if metodo == "sendMessage" and pedido.metodo == "POST":
            if str(pedido.corpo.get("chat_id")) not in self._chats_do_bot():
                return resposta_json({"ok": False, "error_code": 400, "description": "Bad Request: chat not found"}, 400)
            self.enviadas.append(pedido.corpo)
            return resposta_json({"ok": True, "result": {"message_id": 40 + len(self.enviadas), "date": 1700000000,
                                                         "chat": {"id": pedido.corpo["chat_id"]}, "text": pedido.corpo["text"]}})
        return resposta_json({"ok": False, "error_code": 404, "description": "Not Found"}, 404)


def ambiente_do_telegram(servidor, **extra):
    return {
        "TELEGRAM_URL": servidor.url,
        "TELEGRAM_TOKEN": TELEGRAM_TOKEN,
        "TELEGRAM_BOT_USUARIO": TELEGRAM_BOT,
        "TELEGRAM_CHATS": TELEGRAM_CHATS,
        **extra,
    }
