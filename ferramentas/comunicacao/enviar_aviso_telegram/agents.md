# enviar_aviso_telegram

Prepara um aviso num chat interno do Telegram e deixa a prévia esperando a confirmação do funcionário; nesta etapa nada é enviado.

## Quando usar

Use quando o funcionário pedir para avisar um grupo interno da Stone pelo Telegram (por exemplo, o plantão fora
do horário). Escreva o texto só com o que o funcionário disse e o que veio das ferramentas. Depois de usar,
responda com FINAL dizendo que a prévia está esperando a confirmação na tela. Nunca diga que o aviso foi enviado.

## Quando não usar

Não use para falar com o lojista nem com pessoas fora da Stone. Não coloque CPF, cartão, conta ou telefone de
lojista no texto. Se o chat pedido não estiver na lista, a ferramenta recusa e diz quais existem: repasse isso.
Se o funcionário pedir `eu` e ainda não vinculou o Telegram, a ferramenta recusa e manda vincular em Conectores:
repasse isso, não tente outro chat.

## Parâmetros

- `chat` (texto, obrigatório): o apelido do chat, como `plantao`, ou `eu` para o chat privado do próprio funcionário (só quando ele já vinculou o Telegram em Conectores). Só os chats liberados nesta plataforma.
- `texto` (texto, obrigatório, até 4000 caracteres): o aviso. Para quebrar linha, use `\n` dentro do JSON.

## O que devolve

Em `dados`: `confirmacao_id`, `situacao` (`aguardando_confirmacao`), `expira_em` (a prévia vale 15 minutos),
`chat` e `texto` como será enviado (dado pessoal sai mascarado, com a assinatura do funcionário).

Erros possíveis: `parametro_invalido` (chat fora da lista, texto vazio ou longo demais) e
`integracao_indisponivel` (Telegram desligado, `eu` sem o Telegram vinculado, fora do ar ou prévias demais esperando
confirmação).

## Para quem mantém

- Área: `comunicacao`. Acesso: escrita em duas fases, listada em `governanca.ESCRITA_COM_CONFIRMACAO`. Categoria
  `comunicacao_interna` (todo cargo com área).
- Fase 2: `efetivar` envia pelo bot da plataforma (`sendMessage`, sem formatação e sem prévia de link). Chat
  conferido de novo na hora de enviar. O token vai no caminho da URL e nunca aparece em log, erro ou estado.
- Chat `eu`: o chat privado que cada pessoa vincula em Conectores (`POST /conectores/telegram/vincular` devolve um
  link do bot com um código de 10 minutos; `.../conferir` o procura nas mensagens do bot e guarda o chat cifrado).
  O modelo nunca vê o número do chat. `montar` já recusa `eu` sem vínculo.
- LGPD: o texto passa pela máscara de texto livre antes da prévia, e é esse texto que sai.
- Automações: o dono pode fixar um chat e deixar o aviso sair sozinho (`ferramentas/envio_automatico.py`), com as mesmas
  travas do e-mail e do Slack. O chat `eu` só vale se a pessoa tiver vinculado o Telegram.
- Integração: `telegram` (`integracoes/telegram/README.md`). Situação: ativa; modo simulado em memória.
