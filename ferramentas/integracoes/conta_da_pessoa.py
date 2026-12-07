"""Base dos conectores em que cada pessoa liga a PRÓPRIA conta por OAuth2 (Google, Microsoft, Slack e Jira).

O que não muda de um serviço para outro, e vive aqui: o fluxo de autorização (`fluxo`, `autorizar`), o pedido com o
token da pessoa (e, num 401, uma única renovação e repetição), a tradução das recusas (limite de pedidos, falta de
permissão, sem acesso ao item, conta desligada) e o `testar` do app OAuth.

A subclasse diz como montar a `ConfiguracaoOAuth` do .env (`configuracao_oauth`) e como classificar uma recusa
(`classificar_recusa`: `limite`, `escopo`, `acesso`, `conta` ou `plataforma`). Quem escolhe os escopos é a lista de
contas (`contas.py`): o conector não decide o que pedir, só como pedir.
"""

import os

from ferramentas.base import ErroFerramenta
from ferramentas.integracoes import cliente_http, credenciais
from ferramentas.integracoes.cliente_http import PedidoRecusado, RespostaGrandeDemais, pedir
from ferramentas.integracoes.conector import Conector, CredencialRecusada, LimiteDePedidos
from ferramentas.integracoes.oauth import FluxoOAuth

# O que o endereço de token diz a um código inventado: o app está errado, ou o app está certo e só o código foi recusado.
ERROS_DO_APP = frozenset({"invalid_client", "unauthorized_client", "invalid_client_id", "bad_client_secret", "access_denied"})
CODIGOS_RECUSADOS = frozenset({"invalid_grant", "invalid_code", "code_already_used", "bad_redirect_uri"})
MENSAGEM_SEM_ACESSO = "A conta {rotulo} desta pessoa não tem acesso a este item."
MENSAGEM_GRANDE_DEMAIS = "O conteúdo é grande demais para ler por aqui. Peça um trecho menor (menos linhas ou um intervalo)."


class ConectorComContaDaPessoa(Conector):
    tipo = "externo"
    credencial = "pessoa"
    mais_amplos = {}  # escopo -> escopos que o incluem (a subclasse diz)

    # --- o que a subclasse escreve ------------------------------------------------------------------------------

    def configuracao_oauth(self, ambiente):
        """A `oauth.ConfiguracaoOAuth` montada do .env. Variável errada: `ConfiguracaoInvalida(VARIAVEL)`."""
        raise NotImplementedError

    def classificar_recusa(self, recusa):
        """Para um 401 ou 403 do serviço: `limite`, `escopo`, `acesso`, `conta` ou `plataforma`."""
        raise NotImplementedError

    # --- conta de cada pessoa ------------------------------------------------------------------------------------

    def fluxo(self, ambiente=os.environ):
        """O `FluxoOAuth` do serviço agora (autorizar, concluir, renovar, desligar). É o que o back-end usa nas rotas."""
        return FluxoOAuth(
            self.configuracao_oauth(ambiente), lambda etapa, funcao: self.chamar(etapa, funcao, servico="autorizacao")
        )

    def autorizar_escopos(self, id_usuario, escopos, conta="", ambiente=os.environ):
        """O endereço para onde a pessoa vai ligar a conta, pedindo só `escopos`. `conta`: o cartão que ela conecta."""
        return self.fluxo(ambiente).iniciar(id_usuario, escopos, conta)

    def conta_ligada(self, id_usuario, ambiente=os.environ):
        """True se a pessoa pode usar este serviço agora: no simulado sempre; no real, se ligou a conta."""
        if self.modo(ambiente) == "simulado":
            return True
        return credenciais.provedor().ligada(id_usuario, self.nome)

    def _pedir_da_pessoa(self, ambiente, id_usuario, servico, escopos, metodo, url, **pedido):
        """O pedido com o token da pessoa. 401: renova uma vez e repete. Recusa: traduzida para o que a pessoa entende."""
        fluxo = self.fluxo(ambiente)
        provedor = fluxo.provedor
        cabecalhos = pedido.pop("cabecalhos", None) or {}

        def com_token(token):
            return pedir(metodo, url, cabecalhos={**cabecalhos, "Authorization": f"Bearer {token}"}, **pedido)

        def chamada():
            token = provedor.token_de_acesso(id_usuario, fluxo, escopos)
            try:
                return com_token(token)
            except CredencialRecusada as recusa:
                if recusa.status != 401:
                    raise self._traduzir(recusa, fluxo, escopos) from None
            token = provedor.token_de_acesso(id_usuario, fluxo, escopos, recusado=token)
            try:
                return com_token(token)
            except CredencialRecusada as recusa:
                raise self._traduzir(recusa, fluxo, escopos) from None

        try:
            return self.chamar(metodo.lower(), chamada, servico=servico)
        except RespostaGrandeDemais:  # a culpa é do pedido, não do serviço: a pessoa pede menos
            raise ErroFerramenta("parametro_invalido", MENSAGEM_GRANDE_DEMAIS) from None

    def _traduzir(self, recusa, fluxo, escopos):
        tipo = self.classificar_recusa(recusa)
        if tipo == "limite":
            return LimiteDePedidos(cliente_http.MENSAGEM)
        if tipo == "escopo":
            return credenciais.PermissaoInsuficiente(fluxo.rotulo, fluxo.tipo_de_acesso(escopos))
        if tipo == "conta":
            return credenciais.ContaNaoLigada(fluxo.rotulo)
        if tipo == "acesso":
            return ErroFerramenta("permissao_negada", MENSAGEM_SEM_ACESSO.format(rotulo=fluxo.rotulo))
        return recusa  # `plataforma`: o app do .env foi recusado (API desligada no projeto, por exemplo)

    # --- teste de quem configura ---------------------------------------------------------------------------------

    def testar_app(self, ambiente=os.environ):
        """Confere o app OAuth do .env sem nenhuma conta de pessoa: manda um código inventado ao endereço de token.

        `invalid_grant` quer dizer que o serviço aceitou o `client_id` e o segredo e só recusou o código; `invalid_client`
        e `unauthorized_client`, que o app está errado. Quem mexe em conta é cada pessoa, em Conectores."""
        configuracao = self.configuracao_oauth(ambiente)
        formulario = {
            "grant_type": "authorization_code",
            "code": "codigo-de-teste-da-plataforma",
            "redirect_uri": configuracao.redirect_uri,
            "client_id": configuracao.client_id,
            **({"client_secret": configuracao.client_secret} if configuracao.client_secret else {}),
        }
        if configuracao.usa_pkce:
            formulario["code_verifier"] = "teste-da-plataforma-" + "x" * 30
        corpo = {"corpo": formulario} if configuracao.token_em_json else {"formulario": formulario}
        try:
            resposta = self.chamar(
                "testar", lambda: pedir("POST", configuracao.url_do_token, **corpo), servico="autorizacao"
            )
        except PedidoRecusado as recusa:
            return self._frase_do_teste(recusa.dados)
        except CredencialRecusada as recusa:
            if recusa.status != 403 or not isinstance(recusa.dados, dict):  # a Atlassian recusa o código inventado com 403
                raise
            return self._frase_do_teste(recusa.dados)
        return self._frase_do_teste(resposta.dados)

    def _frase_do_teste(self, dados):
        codigo = dados.get("error") if isinstance(dados, dict) else None
        if codigo in ERROS_DO_APP:
            raise CredencialRecusada(cliente_http.MENSAGEM)
        if codigo not in CODIGOS_RECUSADOS:
            return f"O serviço respondeu, mas recusou o teste ({str(codigo)[:40]}). Confira o endereço de retorno."
        return (
            "O serviço aceitou o app (client_id e segredo conferem). Nenhuma conta foi ligada: cada pessoa conecta a "
            "própria em Conectores."
        )
