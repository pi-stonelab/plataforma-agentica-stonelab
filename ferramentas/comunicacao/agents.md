# comunicacao

Mensagens: e-mail com o lojista e avisos para colegas no Slack e no Telegram.

## Como escolher

- Escrever ao lojista: a ferramenta de e-mail, que vai para um contato cadastrado dele.
- Ver o que o lojista respondeu por e-mail: a de buscar e-mails.
- Ver a caixa de entrada do próprio funcionário (Gmail, se ele permitiu): a de buscar e-mails do Gmail.
- Avisar colegas da Stone: a de Slack (canal interno) ou a de Telegram (grupo interno).
- Ver o que foi dito num canal do Slack: a de ler mensagens do Slack (só se a pessoa permitiu a leitura). Favoritar ou marcar uma
  mensagem: a de reagir, com a referência que a leitura devolve. Criar um canal novo: a de criar canal (público, com o nome
  começando por `stonelab-`).
- As de envio só montam a prévia: quem envia é o funcionário, ao confirmar na tela.
- Use só as que aparecem na lista abaixo: as outras não estão liberadas para você.

## Ferramentas

[aqui conectamos com o catálogo: ferramentas desta área liberadas para o
usuário]

## Para quem mantém

- Integrações da área: `email` (SMTP), `email_leitura` (IMAP), `google_workspace` (Gmail), `slack`, `telegram`.
- Ferramentas ativas (8):
  - `buscar_emails` (leitura)
  - `buscar_emails_gmail` (leitura, só com a permissão do funcionário)
  - `enviar_email` (escrita em duas fases)
  - `enviar_mensagem_slack` (escrita em duas fases)
  - `ler_mensagens_slack` (leitura, só com a permissão da pessoa; conteúdo de terceiros)
  - `reagir_mensagem_slack` (escrita em duas fases, só com a permissão da pessoa)
  - `criar_canal_slack` (escrita em duas fases, só com a permissão da pessoa)
  - `enviar_aviso_telegram` (escrita em duas fases)
- Integração desligada no `.env` tira a ferramenta do índice do modelo.
