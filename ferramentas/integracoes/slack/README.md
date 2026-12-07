# Slack

O Slack da Stone: mensagens em canais internos (plantão, financeiro), com a conta Slack de cada pessoa.

## Ferramentas que usam

- `comunicacao/enviar_mensagem_slack` (escrita em duas fases)
- `comunicacao/ler_mensagens_slack` (leitura; só com o acesso opcional de ler)
- `comunicacao/reagir_mensagem_slack` (escrita em duas fases; só com o acesso opcional de ler e reagir)
- `comunicacao/criar_canal_slack` (escrita em duas fases; só com o acesso opcional de criar canais)

## Conector

`conector.py` (`ConectorSlack`) usa a Web API pelo cliente HTTP comum (`integracoes/cliente_http.py`). A mensagem sai
**com a conta da pessoa** (token de usuário `xoxp-`, escopo de usuário `chat:write`, ligado em Conectores por OAuth
v2), que precisa estar no canal. O bot e o `SLACK_TOKEN` deixaram de existir. Quem conecta só envia; ler, reagir e criar
canais são acessos opcionais que a pessoa marca ao conectar (ou depois, em "Permitir"), cada um com seus escopos de
usuário: `channels:history` e `groups:history` (ler), `reactions:write` (reagir) e `channels:write` (criar canal público).
O Slack devolve só os escopos pedidos na última autorização, então reconectar pede de novo os que a pessoa já tinha. Pedidos:

- `GET https://slack.com/oauth/v2/authorize?client_id&user_scope=chat:write&redirect_uri&state`: consentimento (sem
  PKCE, que o Slack não documenta); só o escopo de usuário, nunca o de bot
- `POST https://slack.com/api/oauth.v2.access`: troca o código; o token da pessoa vem em `authed_user`
- `POST https://slack.com/api/auth.revoke`: ao desconectar
- `POST https://slack.com/api/chat.postMessage` com `channel`, `text`, `mrkdwn: false`, `unfurl_links: false` e
  `unfurl_media: false` → `{"ok": true, "channel", "ts"}`
- `GET https://slack.com/api/conversations.history` (`channel`, `limit`, e `latest` com `inclusive` para achar uma
  mensagem) e `conversations.replies` (`channel`, `ts`): leitura das mensagens
- `POST https://slack.com/api/reactions.add` (`channel`, `timestamp`, `name`): a reação; `already_reacted` conta como feito.
  "Favoritar" é a reação ⭐, porque `stars.add` deixou de ter efeito visível no Slack em 2023
- `POST https://slack.com/api/conversations.create` (`name`, `is_private: false`): o canal sai público, com o nome
  começando por `stonelab-`, e só quem criou entra nele

O Slack responde 200 também quando recusa (`{"ok": false, "error": "..."}`): canal inexistente, pessoa fora do canal ou
canal arquivado viram "nada foi enviado"; token revogado (`invalid_auth`, `token_revoked`...) faz a plataforma esquecer a
conta, e a pessoa conecta de novo; `ratelimited` conta no disjuntor. Escrita sem resposta vira "pode ter saído".
Fonte: https://docs.slack.dev/authentication/installing-with-oauth, https://docs.slack.dev/reference/methods/oauth.v2.access
e https://docs.slack.dev/reference/methods/chat.postMessage.

Leitura: as mensagens vêm em ordem cronológica, sem ID de usuário nem `ts` do Slack (o autor vira `Pessoa 1`, `Pessoa 2` ou
`Aplicativo`; a mensagem ganha uma `referencia` só de letras, o `ts` em base 26), com menções trocadas por `@colega`, links
reduzidos ao domínio, texto limpo de caracteres invisíveis e cortado em 500 caracteres. O texto é de terceiros: sai dentro de
`conteudo_de_terceiros` e as prévias de envio seguintes levam o aviso de que o agente leu texto de colegas. Reagir mostra à
pessoa, só no cartão, a mensagem em que vai reagir. Canal criado não entra em `SLACK_CANAIS` sozinho: o administrador o libera.

Regras: o modelo e a pessoa só usam o apelido do canal (`SLACK_CANAIS`, a lista permitida); o ID fica no `.env`. O texto
passa pela máscara de texto livre antes da prévia, vai como texto puro e sai assinado com o primeiro nome de quem
confirmou. Sem a conta ligada, nem a prévia sai: "conecte sua conta em Conectores".

## Ligação

1. Em api.slack.com/apps, crie um app no workspace da empresa. Em OAuth & Permissions, cadastre o endereço de retorno
   `<back-end>/conectores/retorno/slack` e o escopo de **usuário** `chat:write` e, para os acessos opcionais, `channels:history`, `groups:history`,
   `reactions:write` e `channels:write`.
2. Copie o "Client ID" e o "Client Secret" (Basic Information). Descubra o ID de cada canal liberado (detalhes do canal,
   no fim da janela; começa com `C` ou `G`). Cada pessoa precisa estar no canal.
3. No `.env`: `SLACK_CLIENT_ID`, `SLACK_CLIENT_SECRET`, `SLACK_REDIRECT_URI` (o mesmo do app) e
   `SLACK_CANAIS=plantao:C0123ABCD,financeiro:C0456EFGH`. `CHAVE_CREDENCIAIS` precisa existir para o back-end guardar
   as contas (cifradas).
4. `MODO_TERMINAL=1 python -m ferramentas.integracoes testar slack` confere o app OAuth (manda um código inventado: o
   Slack recusar o código e aceitar o app é o resultado esperado) e lista os canais, sem publicar nada.
5. Cada pessoa liga a dela em Conectores (cartão Slack).

Sem `SLACK_CLIENT_ID`, a integração fica desligada e a ferramenta some do que o modelo vê. `SLACK_MODO=simulado` guarda as
mensagens em memória (canais de exemplo `plantao` e `financeiro` quando não há lista), sem conta, e diz isso em `fonte`.

## Hoje

Conector real pronto, por pessoa. Nos testes, um servidor HTTP local no formato da Web API e do OAuth do Slack
(`backend/tests/apoio_integracoes_externas.py`). O sistema `slack` de `mock.falhas` derruba a integração na demo.

Interface: o cartão Slack (conectar com as caixas dos acessos opcionais, permitir mais acessos, desconectar) está na tela
Conectores, sobre `GET /conectores`.
