# Jira

O Jira Cloud da Stone: chamados internos entre times (pedido ao time de recebíveis, falha num sistema, acesso a
um relatório). Não é o CRM dos lojistas: chamado de lojista é `CH000001`, chamado interno é `KAN-123`.

## Ferramentas que usam

- `chamados_internos/consultar_chamado_jira` (leitura)
- `chamados_internos/listar_meus_chamados_jira` (leitura: o que está com quem pergunta)
- `chamados_internos/buscar_chamados_jira` (leitura: por palavras, situação, responsável e projeto)
- `chamados_internos/abrir_chamado_jira` (escrita em duas fases)
- `chamados_internos/comentar_chamado_jira` (escrita em duas fases)
- `chamados_internos/atribuir_chamado_jira` (escrita em duas fases)
- `chamados_internos/mudar_situacao_chamado_jira` (escrita em duas fases)

## Conector

`conector.py` (`ConectorJira`) fala com a REST API v3 do Jira Cloud pelo cliente HTTP comum
(`integracoes/cliente_http.py`), **com a conta Atlassian de cada pessoa** (OAuth 2.0 3LO, ligada em Conectores). Não há
mais conta de serviço, e-mail nem token de API no `.env`: o app OAuth é da plataforma e cada pessoa autoriza o próprio
acesso (escopo `read:jira-work`; `write:jira-work` e `read:jira-user` só se ela permitir a escrita). Descrições e comentários chegam em
ADF, o formato de texto rico do Jira, e `adf.py` os converte em texto simples (sem URL de link, sem e-mail de
ninguém). Pedidos:

- `GET auth.atlassian.com/authorize` (consentimento) e `POST auth.atlassian.com/oauth/token` (corpo JSON; troca do
  código e renovação, com `offline_access`)
- `GET api.atlassian.com/oauth/token/accessible-resources`: acha o site (`cloudid`) que corresponde ao `JIRA_URL`; a
  conta que não enxerga o site é recusada
- `GET /ex/jira/{cloudid}/rest/api/3/issue/{chave}?fields=summary,status,issuetype,priority,created,updated,description,project`
- `GET /ex/jira/{cloudid}/rest/api/3/issue/{chave}/comment?orderBy=-created&maxResults=5`
- `POST /ex/jira/{cloudid}/rest/api/3/issue` com `project`, `issuetype`, `summary` e `description` (ADF)
- `POST /ex/jira/{cloudid}/rest/api/3/issue/{chave}/comment` com `body` (ADF)
- `GET /ex/jira/{cloudid}/rest/api/3/search/jql?jql&fields&maxResults=20`: a busca das duas ferramentas de leitura
- `GET /ex/jira/{cloudid}/rest/api/3/myself`: a conta de quem pede (só `accountId` e nome), para "atribuir a mim"
- `GET /ex/jira/{cloudid}/rest/api/3/user/assignable/search?issueKey&query`: quem pode receber o chamado
- `PUT /ex/jira/{cloudid}/rest/api/3/issue/{chave}/assignee` com `accountId` (ou `null`, para tirar o responsável): 204
- `GET` e `POST /ex/jira/{cloudid}/rest/api/3/issue/{chave}/transitions`: as mudanças de situação que o fluxo aceita
  agora e a escolhida (204). Campo extra que o fluxo exija (resolução, por exemplo) a plataforma não preenche: o Jira
  recusa e nada muda

Fonte: https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/,
https://developer.atlassian.com/cloud/jira/platform/rest/v3/ e a estrutura do ADF em
https://developer.atlassian.com/cloud/jira/platform/apis/document/structure/.

Busca e responsável: a JQL é montada no conector (`_jql`) com projetos da lista do `.env`, opções fixas de situação e
responsável (as categorias do Jira, `To Do`, `In Progress` e `Done`, valem em qualquer idioma do site) e o texto do
modelo reduzido a letras, números e espaço; o modelo nunca escreve JQL. Quem recebe o chamado é escolhido por nome:
o conector pergunta ao Jira quem pode recebê-lo, descarta conta de app e conta inativa, e só o nome chega ao modelo
(nunca e-mail; o id da conta fica no pedido pendente). Duas pessoas com o mesmo nome: a mensagem lista os nomes e pede
o completo. O escopo `read:jira-user` do Jira permite ler e-mail de perfil, mas o conector só guarda `accountId` e nome.
A mudança de situação é procurada de novo na hora de confirmar, porque o fluxo pode ter andado desde a prévia.

Regras: só projetos de `JIRA_PROJETOS` (inclusive para ler: a chave tem de ser de um projeto liberado) e só tipos
de `JIRA_TIPOS` para abrir. O modelo nunca escolhe o site. O que a pessoa vê e faz dentro do projeto é o que o Jira
permite à conta dela (403 = sem permissão). Sem a conta ligada, a ferramenta recusa com "conecte sua conta em
Conectores"; token que a Atlassian recusou ou revogou faz a plataforma esquecer a conta. Resumo, descrição e comentário
que saem passam pela máscara de texto livre antes da prévia. 404 do Jira é "não encontrado"; outros 4xx são recusa
(nada foi criado); 5xx, tempo esgotado e queda contam no disjuntor; escrita sem resposta vira "pode ter saído".
A Atlassian responde 403 (e não 400) a código e token de renovação inválidos; o fluxo trata como recusa do código ou
como autorização acabada.

## Ligação

1. Em developer.atlassian.com/console, crie um app OAuth 2.0 (3LO), com as permissões `read:jira-work`,
   `write:jira-work` e `read:jira-user` da API do Jira e o endereço de retorno `<back-end>/conectores/retorno/jira`.
2. No `.env`: `ATLASSIAN_CLIENT_ID`, `ATLASSIAN_CLIENT_SECRET`, `ATLASSIAN_REDIRECT_URI` (o mesmo do app),
   `JIRA_URL=https://empresa.atlassian.net`, `JIRA_PROJETOS=KAN` (chaves separadas por vírgula) e `JIRA_TIPOS=Tarefa`
   (o primeiro é o padrão; use o nome do tipo como aparece no Jira do projeto). `CHAVE_CREDENCIAIS` precisa existir
   para o back-end guardar as contas das pessoas (cifradas).
3. `MODO_TERMINAL=1 python -m ferramentas.integracoes testar jira`: confere o app OAuth (manda um código inventado ao
   endereço de token; `invalid_grant` quer dizer que o app foi aceito) e lista os projetos e tipos liberados. Não liga
   conta nenhuma nem cria nada.
4. Cada pessoa liga a dela em Conectores (cartão Jira); a escrita (abrir, comentar, atribuir e mudar situação) é um
   segundo consentimento ("permitir escrita"). Quem permitiu a escrita antes do escopo `read:jira-user` existir precisa
   tocar em "permitir escrita" de novo; a leitura continua funcionando sem isso.

Sem `ATLASSIAN_CLIENT_ID`, a integração fica desligada e as sete ferramentas somem do que o modelo vê. `JIRA_MODO=simulado` liga
um Jira em memória (projeto `PLAT`, dois chamados de exemplo, cada um com um colega fictício como responsável) para demo e
testes, sem conta nenhuma; toda resposta diz isso em `fonte`. Na demo, quem atribui um chamado a si mesmo passa a vê-lo em
`listar_meus_chamados_jira`.

## Hoje

Conector real pronto, por pessoa. Nos testes, um servidor HTTP local no formato da API v3 e do OAuth da Atlassian
(`backend/tests/apoio_integracoes_externas.py`). O sistema `jira` de `mock.falhas` derruba a integração na demo.

Interface: o cartão Jira (conectar, permitir escrita, desconectar) está na tela Conectores, sobre `GET /conectores`.
