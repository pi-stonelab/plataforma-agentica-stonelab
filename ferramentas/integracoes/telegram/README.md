# Telegram

Avisos da plataforma em chats internos do Telegram (grupo de plantão, por exemplo) e no chat privado de cada pessoa
(apelido `eu`), sempre pelo bot da plataforma.

## Ferramentas que usam

- `comunicacao/enviar_aviso_telegram` (escrita em duas fases)

## Conector

`conector.py` (`ConectorTelegram`) usa a Bot API pelo cliente HTTP comum (`integracoes/cliente_http.py`):

- `POST https://api.telegram.org/bot<token>/sendMessage` com `chat_id`, `text` e
  `link_preview_options: {"is_disabled": true}` → `{"ok": true, "result": {"message_id": ...}}`
- `GET https://api.telegram.org/bot<token>/getMe` e `getChat` só no `testar`
- `GET https://api.telegram.org/bot<token>/getUpdates` (até 100 mensagens, só `message`) só no `conferir` do vínculo

Fonte: https://core.telegram.org/bots/api#sendmessage, #getme, #getchat e #getupdates.

Vínculo do chat de cada pessoa: em Conectores, `POST /conectores/telegram/vincular` devolve o link
`https://t.me/<TELEGRAM_BOT_USUARIO>?start=<código>` (o código vale 10 minutos, é de uso único e fica guardado só como
resumo); a pessoa abre o link e toca em Iniciar; `POST /conectores/telegram/conferir` procura o `/start <código>` dela
num chat privado nas mensagens do bot e guarda o número do chat (cifrado, sem token: o bot é um só, da plataforma). O
apelido `eu` só vale com o vínculo feito, e o número do chat nunca aparece para o modelo. O `getUpdates` não é
confirmado (sem `offset`): as mensagens continuam na fila do bot por 24 horas e o `conferir` pode ser repetido.

O token vai no caminho da URL, como a Bot API exige. Por isso: ele é conferido por formato antes de entrar na
URL, os loggers do httpx ficam calados, e nenhum erro, log, estado ou exceção leva a URL (há teste para cada
tipo de falha). O texto vai sem formatação (`parse_mode` ausente) e sem prévia de link. 400 ("chat not found")
e 403 (bot fora do chat ou bloqueado) viram "nada foi enviado, avise quem administra"; 401 é token recusado;
429 e 5xx contam no disjuntor; escrita sem resposta vira "pode ter saído".

Regras: o modelo e a pessoa só usam o apelido do chat (`TELEGRAM_CHATS`, mais o `eu`); o número fica no `.env` ou no vínculo. O texto passa
pela máscara de texto livre antes da prévia e sai assinado com o primeiro nome de quem confirmou.

## Ligação

1. No Telegram, fale com o @BotFather, crie um bot (`/newbot`) e copie o token (`123456789:AA...`).
2. Adicione o bot ao grupo liberado e descubra o `chat_id` do grupo (para grupos, um número negativo, como
   `-1001234567890`).
3. No `.env`: `TELEGRAM_TOKEN=<token>`, `TELEGRAM_BOT_USUARIO=<o @ do bot, sem o arroba>` (monta o link de vínculo; é
   obrigatório quando não há `TELEGRAM_CHATS`) e `TELEGRAM_CHATS=plantao:-1001234567890`. `CHAVE_CREDENCIAIS` precisa
   existir para o back-end guardar os vínculos (cifrados).
4. `MODO_TERMINAL=1 python -m ferramentas.integracoes testar telegram` confere o token e mostra o nome do bot,
   sem enviar nada.
5. Cada pessoa vincula o próprio chat em Conectores (cartão Telegram).

Sem token, a integração fica desligada e a ferramenta some do que o modelo vê. `TELEGRAM_MODO=simulado` guarda os
avisos em memória (chat de exemplo `plantao` quando não há lista; `eu` vale sem vínculo) e diz isso em `fonte`.

## Hoje

Conector real pronto. Nos testes, um servidor HTTP local no formato da Bot API
(`backend/tests/apoio_integracoes_externas.py`). O sistema `telegram` de `mock.falhas` derruba a integração.

Interface: o cartão Telegram (três passos com botões: abrir o Telegram Web, copiar a mensagem `/start CÓDIGO` e esperar; a tela confere sozinha a cada 3 segundos enquanto o código vale) está na tela Conectores, sobre `POST /conectores/telegram/vincular` e `.../conferir`.
