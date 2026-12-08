# criar_canal_slack

Prepara a criação de um canal público no Slack, com o nome começando por `stonelab-`, e deixa a prévia esperando a confirmação do funcionário; nesta etapa nada é criado.

## Quando usar

Use quando o funcionário pedir um canal novo para um assunto ou projeto, por exemplo "crie um canal para o acompanhamento do chargeback X". Passe só o nome que ele quer: a ferramenta põe o prefixo `stonelab-`, tira acentos e troca espaços por hífen. Depois de usar, responda com FINAL dizendo que a prévia está esperando a confirmação na tela. Nunca diga que o canal foi criado: quem cria é o funcionário, ao confirmar.

## Quando não usar

Não use para canal privado nem para convidar pessoas: o canal sai público e vazio, e só o próprio funcionário que confirmou entra nele. Depois de criado, o canal ainda não está na lista da plataforma: quem a administra precisa liberá-lo antes de o agente poder publicar ou ler nele. Avise o funcionário disso.

## Parâmetros

- `nome` (texto, obrigatório, até 70 caracteres): o nome do canal sem o prefixo, como `chargeback-x`. Só letras sem acento, números, hífen e sublinhado; o resto é recusado.

## O que devolve

Em `dados`: `confirmacao_id`, `situacao` (`aguardando_confirmacao`), `expira_em` (a prévia vale 15 minutos), `canal` (como `#stonelab-chargeback-x`) e `visibilidade` (pública). Ao confirmar, a mensagem traz o nome e o ID do canal criado.

Erros possíveis: `parametro_invalido` (nome vazio, longo demais ou com caracteres que o Slack não aceita; ou nome que já existe, e então nada é criado) e `integracao_indisponivel` (Slack desligado, conta não conectada, sem a permissão de criar canais ou workspace que restringe a criação).

## Para quem mantém

- Área: `comunicacao`. Acesso: escrita em duas fases, listada em `governanca.ESCRITA_COM_CONFIRMACAO`. Categoria `comunicacao_interna`. Fora do agente de atendimento (`BASTIDOR_INTERNO`).
- Fase 2 chama `conversations.create` com `is_private=false`, escopo `channels:write` (acesso opcional "criar canais públicos"). O prefixo fixo evita colisão com canais existentes e deixa claro o que veio da plataforma. O ID do canal é a referência do resultado e fica no registro de auditoria.
- Para o agente poder usar o canal novo, o administrador acrescenta `apelido:ID` em `SLACK_CANAIS` no `.env` e reinicia o back-end.
- Integração: `slack` (`integracoes/slack/README.md`). Modo simulado em memória (o canal aparece na caixa de saída simulada).
