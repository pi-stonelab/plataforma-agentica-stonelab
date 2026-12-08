"""OAuth2 por pessoa (fluxo do código de autorização com PKCE), o mesmo para Google e Microsoft.

O que existe aqui (e é testado contra um servidor falso local):
1. `iniciar(id_usuario, escopos)`: monta o endereço da tela de consentimento, com `state` (aleatório, de uso
   único, preso à pessoa e válido por 10 minutos) e PKCE (`code_challenge` S256; o `code_verifier` fica só aqui).
2. `concluir(id_usuario, estado, codigo)`: confere o `state`, troca o código por tokens e guarda a credencial no
   `ProvedorDeCredencial`. Erro do serviço (código vencido ou já usado) vira `AutorizacaoRecusada`.
3. `renovar(credencial)`: troca o token de renovação por um novo token de acesso. Autorização revogada vira
   `ConcessaoRevogada`, e o provedor apaga a conta.
4. `desligar(id_usuario)`: esquece a conta e, onde o serviço tem endereço de revogação (Google), revoga o token.

Pedir só o escopo mínimo: leitura por padrão (`escopos_de_leitura` do conector) e os de escrita só quando a pessoa
usa uma ferramenta de escrita (autorização incremental: o `include_granted_scopes` do Google soma o que já havia).

Os pedidos pendentes (`state`, `code_verifier`, validade de 10 minutos) ficam num `ProvedorDePedidos`: em memória aqui
(testes e demonstração) ou no banco, trocado por `usar_pedidos(...)` no `lifespan` do back-end. O mesmo vale para o
código de vínculo do Telegram, que usa o mesmo desenho (`nome="telegram"`).

Cada serviço configura o que muda no `ConfiguracaoOAuth`: o nome e o separador do parâmetro de escopos (Slack:
`user_scope`, separado por vírgula), PKCE ligado ou não, o corpo do endereço de token em JSON (Atlassian), um gancho
`ler_token` que põe a resposta no formato comum (Slack entrega o token em `authed_user`) e um gancho `completar`
que roda depois de trocar o código (Atlassian: descobrir o cloudid do site).

Nada daqui é rota HTTP: quem recebe a pessoa de volta do serviço é o back-end (`backend/app/rotas/conectores.py`).
"""

import base64
import binascii
import hashlib
import json
import secrets
import threading
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from urllib.parse import urlencode

from ferramentas.integracoes import credenciais
from ferramentas.integracoes.cliente_http import PedidoRecusado, RespostaInvalida, pedir
from ferramentas.integracoes.conector import CredencialRecusada

VALIDADE_DO_ESTADO = timedelta(minutes=10)
LIMITE_POR_PESSOA = 3
LIMITE_GERAL = 1000
SEGUNDOS_DO_TOKEN_NO_MAXIMO = 24 * 3600
ERROS_DE_AUTORIZACAO_ACABADA = frozenset({"invalid_grant", "interaction_required", "consent_required", "login_required"})
MENSAGEM_ESTADO_INVALIDO = "O pedido de autorização não vale mais (expirou, já foi usado ou é de outra pessoa)."
MENSAGEM_CODIGO_RECUSADO = "O serviço não aceitou o código de autorização (expirou ou já foi usado). Comece de novo."
MENSAGEM_RESPOSTA_INVALIDA = "O serviço respondeu a autorização num formato inesperado."


class AutorizacaoRecusada(Exception):
    """A autorização não pôde ser concluída. A mensagem é para a pessoa e nunca traz código, token nem segredo.

    `codigo` diz o motivo em uma palavra (o retorno do back-end o leva ao front): `pedido_invalido` (o `state` não
    vale), `autorizacao_recusada` (o serviço não aceitou o código) ou o que o conector acrescentar."""

    def __init__(self, mensagem, codigo="autorizacao_recusada"):
        super().__init__(mensagem)
        self.codigo = codigo


@dataclass(frozen=True)
class ConfiguracaoOAuth:
    """O que o fluxo precisa saber do serviço. Montada pelo conector a partir do .env, a cada uso."""

    nome: str
    rotulo: str
    url_de_autorizacao: str
    url_do_token: str
    client_id: str
    redirect_uri: str
    client_secret: str = field(default="", repr=False)
    url_de_revogacao: str = ""
    parametros_da_autorizacao: dict = field(default_factory=dict)
    escopos_sempre: tuple = ()  # Microsoft: `offline_access`, sem o qual não há token de renovação
    mais_amplos: dict = field(default_factory=dict)  # escopo -> escopos que o incluem
    escopos_de_escrita: frozenset = frozenset()
    prefixo_dos_escopos: str = ""  # Microsoft devolve "https://graph.microsoft.com/Calendars.Read"; aqui fica "Calendars.Read"
    usa_pkce: bool = True  # Slack e Atlassian não documentam PKCE: não mandamos o que o serviço não conhece
    parametro_de_escopos: str = "scope"  # Slack: "user_scope" (os escopos da pessoa, não os do bot)
    separador_de_escopos: str = " "  # Slack separa por vírgula
    token_em_json: bool = False  # Atlassian só aceita o endereço de token com corpo JSON
    token_sem_validade: bool = False  # Slack sem rotação: o token não traz `expires_in` e não vence
    ler_token: Callable | None = field(default=None, compare=False)  # resposta do token -> formato comum (ver `_credencial`)
    completar: Callable | None = field(default=None, compare=False)  # (credencial, chamar) -> credencial; Atlassian: cloudid


@dataclass
class PedidoPendente:
    id_usuario: str
    nome: str
    escopos: frozenset
    code_verifier: str = field(repr=False)
    expira_em: datetime
    conta: str = ""  # o cartão que a pessoa estava conectando ("gmail"), para o retorno dizer o que foi conectado


class ProvedorDePedidos(ABC):
    """Onde ficam os pedidos pendentes. A subclasse escreve `guardar`, `retirar` e `limpar`."""

    @abstractmethod
    def guardar(self, pedido):
        """Guarda o pedido e devolve o `state` (aleatório). Cada pessoa tem no máximo `LIMITE_POR_PESSOA` pedidos."""

    @abstractmethod
    def retirar(self, estado, nome, id_usuario=None):
        """O pedido do `estado`, só se ele é deste serviço (`nome`) e, com `id_usuario`, desta pessoa. Uso único: sai
        da lista ao ser retirado. Vencido, usado, de outro serviço ou de outra pessoa: None, e o pedido do dono
        continua valendo (não dá para queimá-lo com um `state` roubado)."""

    @abstractmethod
    def limpar(self):
        """Esquece todos os pedidos (testes e reinício da demonstração)."""


class PedidosEmMemoria(ProvedorDePedidos):
    """Testes e demonstração: um dicionário no processo."""

    def __init__(self):
        self._trava = threading.Lock()
        self._pedidos = {}

    def _recolher_vencidos(self):
        agora = credenciais.agora()
        for estado in [e for e, p in self._pedidos.items() if p.expira_em <= agora]:
            del self._pedidos[estado]

    def guardar(self, pedido):
        with self._trava:
            self._recolher_vencidos()
            da_pessoa = [e for e, p in self._pedidos.items() if p.id_usuario == pedido.id_usuario]
            if len(da_pessoa) >= LIMITE_POR_PESSOA:  # a mais antiga cai: quem abriu e desistiu não trava a conta
                del self._pedidos[da_pessoa[0]]
            if len(self._pedidos) >= LIMITE_GERAL:
                del self._pedidos[next(iter(self._pedidos))]
            estado = secrets.token_urlsafe(32)
            self._pedidos[estado] = pedido
            return estado

    def retirar(self, estado, nome, id_usuario=None):
        with self._trava:
            self._recolher_vencidos()
            pedido = self._pedidos.get(estado) if isinstance(estado, str) else None
            if pedido is None or pedido.nome != nome or (id_usuario is not None and pedido.id_usuario != id_usuario):
                return None
            del self._pedidos[estado]
            return pedido

    def limpar(self):
        with self._trava:
            self._pedidos.clear()


_ATIVO = {"pedidos": PedidosEmMemoria()}


def usar_pedidos(provedor):
    """Define onde ficam os pedidos pendentes do processo (o back-end troca o de memória pelo do banco ao subir)."""
    if not isinstance(provedor, ProvedorDePedidos):
        raise TypeError("provedor de pedidos inválido")
    _ATIVO["pedidos"] = provedor


def pedidos():
    return _ATIVO["pedidos"]


def _desafio_pkce(verificador):
    resumo = hashlib.sha256(verificador.encode("ascii")).digest()
    return base64.urlsafe_b64encode(resumo).rstrip(b"=").decode("ascii")


def escopos_de(texto):
    """Os escopos de um campo `scope` (separados por espaço) como conjunto; ausente ou estranho: vazio."""
    return frozenset(texto.split()) if isinstance(texto, str) else frozenset()


def conta_do_id_token(id_token):
    """O e-mail (ou nome de usuário) do `id_token` de um login OpenID, só para mostrar qual conta foi ligada.

    O token vem direto do endereço de token, por HTTPS, em resposta ao nosso `client_secret`: a assinatura não é
    conferida porque nada é decidido com isso, só o texto da tela. Formato estranho: None."""
    partes = id_token.split(".") if isinstance(id_token, str) else []
    if len(partes) != 3:
        return None
    try:
        carga = json.loads(base64.urlsafe_b64decode(partes[1] + "=" * (-len(partes[1]) % 4)))
    except (ValueError, binascii.Error):
        return None
    if not isinstance(carga, dict):
        return None
    for campo in ("email", "preferred_username", "upn"):
        valor = carga.get(campo)
        if isinstance(valor, str) and 3 <= len(valor) <= 254 and valor.isprintable() and " " not in valor:
            return valor
    return None


def _erro_do_servico(erro):
    """O código de erro OAuth (`invalid_grant`...) de uma recusa 4xx do endereço de token, ou None."""
    dados = erro.dados if isinstance(erro.dados, dict) else {}
    codigo = dados.get("error")
    return codigo if isinstance(codigo, str) else None


class FluxoOAuth:
    """O fluxo OAuth de um serviço, com a configuração do momento. `chamar(etapa, funcao)` é o disjuntor do conector."""

    def __init__(self, configuracao, chamar, provedor=None):
        self.configuracao = configuracao
        self._chamar = chamar
        self._provedor = provedor

    @property
    def nome(self):
        return self.configuracao.nome

    @property
    def rotulo(self):
        return self.configuracao.rotulo

    @property
    def mais_amplos(self):
        return self.configuracao.mais_amplos

    @property
    def provedor(self):
        return self._provedor or credenciais.provedor()

    def tipo_de_acesso(self, escopos):
        """"escrita" se algum dos escopos permite alterar algo; senão "leitura" (para a mensagem à pessoa)."""
        return "escrita" if set(escopos) & self.configuracao.escopos_de_escrita else "leitura"

    def iniciar(self, id_usuario, escopos, conta=""):
        """O endereço da tela de consentimento para `id_usuario` pedir `escopos`. Redirecione a pessoa para ele.

        `conta` é o cartão que ela está conectando; volta no retorno (`concluir_do_estado`)."""
        escopos = frozenset(escopos)
        if not escopos or not isinstance(id_usuario, str) or not id_usuario.strip():
            raise ValueError("pessoa e escopos são obrigatórios")
        configuracao = self.configuracao
        verificador = secrets.token_urlsafe(64) if configuracao.usa_pkce else ""
        estado = self._pedidos.guardar(
            PedidoPendente(
                id_usuario, self.nome, escopos, verificador, credenciais.agora() + VALIDADE_DO_ESTADO, conta
            )
        )
        parametros = {
            "response_type": "code",
            "client_id": configuracao.client_id,
            "redirect_uri": configuracao.redirect_uri,
            configuracao.parametro_de_escopos: configuracao.separador_de_escopos.join(
                sorted(escopos | set(configuracao.escopos_sempre))
            ),
            "state": estado,
            **configuracao.parametros_da_autorizacao,
        }
        if configuracao.usa_pkce:
            parametros |= {"code_challenge": _desafio_pkce(verificador), "code_challenge_method": "S256"}
        return f"{configuracao.url_de_autorizacao}?{urlencode(parametros)}"

    @property
    def _pedidos(self):
        return pedidos()

    def cancelar(self, id_usuario, estado):
        """A pessoa recusou na tela de consentimento: esquece o pedido."""
        self._pedidos.retirar(estado, self.nome, id_usuario)

    def cancelar_do_estado(self, estado):
        """O mesmo, no retorno sem login: a pessoa vem do `state`. Devolve o pedido (ou None) para a auditoria."""
        return self._pedidos.retirar(estado, self.nome)

    def concluir(self, id_usuario, estado, codigo):
        """Troca o `codigo` por tokens e guarda a credencial de `id_usuario`. `AutorizacaoRecusada` se não valer."""
        return self._concluir(self._pedidos.retirar(estado, self.nome, id_usuario), codigo)[1]

    def concluir_do_estado(self, estado, codigo, preparar=None):
        """Como `concluir`, no retorno sem login: a pessoa vem do `state` (de uso único e deste serviço).
        Devolve `(pedido, credencial)`.

        `preparar(pedido, credencial)`, se dado, roda antes de guardar e devolve a credencial que será guardada. Se
        levantar, nada é guardado (é onde quem chama confere o pedido e grava a auditoria antes da ação)."""
        return self._concluir(self._pedidos.retirar(estado, self.nome), codigo, preparar)

    def _concluir(self, pedido, codigo, preparar=None):
        if pedido is None or not isinstance(codigo, str) or not 1 <= len(codigo) <= 2048:
            raise AutorizacaoRecusada(MENSAGEM_ESTADO_INVALIDO, "pedido_invalido")
        formulario = {
            "grant_type": "authorization_code",
            "code": codigo,
            "redirect_uri": self.configuracao.redirect_uri,
            **({"code_verifier": pedido.code_verifier} if self.configuracao.usa_pkce else {}),
            **self._cliente(),
        }
        try:
            dados = self._pedir_token("trocar_codigo", formulario)
        except PedidoRecusado:
            raise AutorizacaoRecusada(MENSAGEM_CODIGO_RECUSADO) from None
        anterior = self.provedor.ler(pedido.id_usuario, self.nome)
        credencial = self._credencial(dados, anterior=anterior, solicitados=pedido.escopos, somar=True)
        if self.configuracao.completar is not None:
            credencial = self.configuracao.completar(credencial, self._chamar)
        if preparar is not None:
            credencial = preparar(pedido, credencial)
        self.provedor.guardar(pedido.id_usuario, self.nome, credencial)
        return pedido, credencial

    def renovar(self, credencial):
        """Uma `Credencial` nova a partir do token de renovação. Autorização acabada: `ConcessaoRevogada`."""
        formulario = {"grant_type": "refresh_token", "refresh_token": credencial.refresh_token, **self._cliente()}
        try:
            dados = self._pedir_token("renovar", formulario)
        except PedidoRecusado as erro:
            if _erro_do_servico(erro) in ERROS_DE_AUTORIZACAO_ACABADA:
                raise credenciais.ConcessaoRevogada from None
            raise
        return self._credencial(dados, anterior=credencial)

    def desligar(self, id_usuario):
        """Esquece a conta da pessoa e, se o serviço permite, revoga o token. Falha na revogação não impede de esquecer."""
        credencial = self.provedor.ler(id_usuario, self.nome)
        self.provedor.apagar(id_usuario, self.nome)
        url = self.configuracao.url_de_revogacao
        token = credencial and (credencial.refresh_token or credencial.access_token)
        if url and token:
            try:
                self._chamar("revogar", lambda: pedir("POST", url, formulario={"token": token}, repetivel=True))
            except (ConnectionError, TimeoutError, PedidoRecusado):
                pass  # o token já saiu daqui; o serviço o invalida quando vencer ou quando a pessoa revogar lá

    def _cliente(self):
        configuracao = self.configuracao
        cliente = {"client_id": configuracao.client_id}
        if configuracao.client_secret:
            cliente["client_secret"] = configuracao.client_secret
        return cliente

    def _pedir_token(self, etapa, formulario):
        configuracao = self.configuracao
        url = configuracao.url_do_token
        corpo = {"corpo": formulario} if configuracao.token_em_json else {"formulario": formulario}
        # 401 aqui (`CredencialRecusada`) é o client_id ou o client_secret do app errados: erro de configuração
        try:
            return self._chamar(etapa, lambda: pedir("POST", url, repetivel=True, **corpo)).dados
        except CredencialRecusada as recusa:
            if recusa.status == 403 and _erro_do_servico(recusa) is not None:  # a Atlassian recusa o código ou o token com 403
                raise PedidoRecusado(recusa.status, recusa.dados) from None
            raise

    def _credencial(self, dados, anterior, solicitados=frozenset(), somar=False):
        """Valida a resposta do endereço de token e monta a `Credencial`. Formato estranho: `RespostaInvalida`.

        `somar`: o consentimento é por partes (Gmail hoje, Agenda amanhã), então os escopos que a pessoa já tinha
        continuam valendo. Os que o serviço devolve além do que foi pedido agora (o `include_granted_scopes` do Google
        devolve os de antes, inclusive os que a pessoa já desconectou aqui) não entram. Na renovação, o que vale é o
        que o registro local já tinha: nunca cresce."""
        configuracao = self.configuracao
        if not isinstance(dados, dict):
            raise RespostaInvalida(MENSAGEM_RESPOSTA_INVALIDA)
        if configuracao.ler_token is not None:
            dados = configuracao.ler_token(dados)
        token = dados.get("access_token")
        duracao = dados.get("expires_in")
        if not token_valido(token) or str(dados.get("token_type", "")).lower() != "bearer":
            raise RespostaInvalida(MENSAGEM_RESPOSTA_INVALIDA)
        if isinstance(duracao, str) and duracao.isdigit():
            duracao = int(duracao)
        if duracao is None and configuracao.token_sem_validade:
            vence_em = credenciais.SEM_VALIDADE
        elif type(duracao) is int and 1 <= duracao <= SEGUNDOS_DO_TOKEN_NO_MAXIMO:
            vence_em = credenciais.agora() + timedelta(seconds=duracao)
        else:
            raise RespostaInvalida(MENSAGEM_RESPOSTA_INVALIDA)
        renovacao = dados.get("refresh_token") or (anterior.refresh_token if anterior else None)
        if renovacao is not None and not token_valido(renovacao):
            raise RespostaInvalida(MENSAGEM_RESPOSTA_INVALIDA)
        prefixo = configuracao.prefixo_dos_escopos
        do_servico = frozenset(e.removeprefix(prefixo) for e in escopos_de(dados.get("scope")))
        antes = anterior.escopos if anterior else frozenset()
        if somar:
            permitidos = frozenset(solicitados) | set(configuracao.escopos_sempre)
            concedidos = (do_servico & permitidos if do_servico else frozenset(solicitados)) | antes
        else:
            concedidos = do_servico & antes if do_servico and anterior else (do_servico or antes)
        conta = dados.get("conta") or conta_do_id_token(dados.get("id_token")) or (anterior.conta if anterior else None)
        extras = dict(anterior.extras) if anterior else {}
        return credenciais.Credencial(token, vence_em, concedidos, renovacao, conta, extras, anterior.desde if anterior else None)


def token_valido(valor):
    """Token de verdade: texto sem espaço nem caractere de controle (vai num cabeçalho `Authorization`)."""
    return isinstance(valor, str) and 10 <= len(valor) <= 4096 and valor.isascii() and valor.isprintable() and " " not in valor
