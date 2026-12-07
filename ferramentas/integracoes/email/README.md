# E-mail (SMTP)

O envio de e-mail da plataforma, pela conta de envio dela (`EMAIL_REMETENTE`), com o primeiro nome de quem
confirmou no remetente e o e-mail dele no "responder para". É uma das quatro formas de envio do `enviar_email`
(a padrão): cada pessoa escolhe a dela em Conectores (`plataforma`, `smtp_proprio`, `gmail` ou `outlook`).

## Ferramentas que usam

- `comunicacao/enviar_email` (escrita em duas fases)

## Conector

`conector.py` (`ConectorEmail`) embrulha `ferramentas/email_smtp.py`, que faz o envio. Com `EMAIL_SMTP_HOST`, o modo
é `real`; sem, `desligado` (não há caixa simulada). A saúde é `indisponivel` quando o sistema `email` de
`mock.falhas` está ligado. `python -m ferramentas.integracoes testar email` (com `MODO_TERMINAL=1`) conecta, cifra e
faz o login, sem mandar nada; `python -m ferramentas.email_smtp --testar <endereço>` manda um e-mail de teste.

## Formas de envio por pessoa

`ferramentas/integracoes/envio_de_email.py` guarda a escolha de cada pessoa e faz a entrega (a mensagem é a mesma nas
quatro, `email_smtp.montar`). A forma escolhida que não está pronta recusa e orienta; nunca troca por outra em silêncio.

- `smtp_proprio` (`email/smtp_proprio.py`): o e-mail que a pessoa cadastra em Conectores (e-mail e senha de app; o servidor
  vem do domínio, `PROVEDORES`, ou da configuração avançada), com login testado antes de salvar e senha cifrada. Só envia (sem IMAP). Protegido contra uso do back-end para sondar a rede: servidor local, de
  rede privada, link-local ou CGNAT é recusado (confere os endereços que o nome resolve, a cada conexão); portas 465,
  587 e 2525 (a 1025 do Mailpit e conexão sem TLS só com `EMAIL_SMTP_PERMITIR_LOCAL=1`, para desenvolvimento); no
  máximo 5 tentativas de conexão a cada 10 minutos por pessoa. Resta uma janela mínima de DNS entre a conferência e a
  conexão (rebinding). Fora do disjuntor da plataforma: o servidor de uma pessoa não pausa o das outras.
- `gmail` e `outlook`: ver `google_workspace/README.md` e `microsoft_365/README.md`.
- O destinatário é sempre o da prévia, em todas as formas.

## Ligação

As variáveis `EMAIL_*` do `.env.example`. TLS obrigatório fora do localhost, com o certificado conferido.

## Hoje

Envio real por SMTP (Gmail com senha de app, por exemplo). Nos testes, um servidor SMTP local
(`backend/tests/apoio_smtp.py`). Ler e-mails (`buscar_emails`) é o conector `email_leitura`; enviar pela conta de
cada pessoa é o Gmail, o Outlook e o SMTP próprio, acima.

Interface: o seletor "Enviar e-mails por" e o formulário do SMTP próprio estão na tela Conectores (`frontend/js/telas/conectores.js`, `dialogoSmtp.js` e o passo a passo em `tutoriaisSmtp.js`), sobre `PUT /conectores/preferencias` e `POST /conectores/smtp`.
