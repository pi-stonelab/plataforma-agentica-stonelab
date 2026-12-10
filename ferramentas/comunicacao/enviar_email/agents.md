# enviar_email

Prepara um e-mail para um contato do lojista, um colega ou um endereço digitado e deixa a prévia esperando a confirmação do funcionário; nesta etapa nada é enviado.

## Quando usar

Use quando o funcionário pedir para mandar um e-mail, por exemplo ao lojista com o resumo das vendas ou a explicação de uma liquidação que falhou, a um colega ou a um endereço que ele digitou. Antes, busque com as outras ferramentas os dados que vão no texto e escreva só o que veio delas. Depois de usar, responda com FINAL dizendo que a prévia está esperando a confirmação dele na tela e repita o assunto. Nunca diga que o e-mail foi enviado: quem envia é o funcionário, ao confirmar.

## Quando não usar

Não use para um destinatário que o funcionário não pediu: o e-mail só vai para quem ele indicou. Se a prévia já foi criada e o funcionário quer mudar o texto, crie uma prévia nova com o texto corrigido; a antiga expira sozinha. Não tente trocar a forma de envio: cada pessoa escolhe a dela em Conectores e, se a escolhida não estiver pronta, a ferramenta recusa e diz o que fazer.

## Parâmetros

O destinatário é exatamente um destes três: `id_cliente` (com `papel_contato`, se quiser), `id_funcionario` ou `endereco`.

- `id_cliente` (texto, opcional): código do lojista; o e-mail vai para um contato cadastrado dele. Exemplo: `M00001`.
- `papel_contato` (texto, opcional, só junto com `id_cliente`): qual contato do lojista recebe: `financeiro`, `socio` ou `operador_caixa`. Sem ele, vai para o `financeiro` e, se o lojista não tiver, para o `socio`.
- `id_funcionario` (texto, opcional): um colega do diretório. Exemplo: `F0006`.
- `endereco` (texto, opcional, até 254 caracteres): um e-mail que o funcionário digitou, que não está no cadastro. Só use um endereço que ele escreveu na conversa; nunca invente nem complete um.
- `assunto` (texto, obrigatório, até 120 caracteres, em uma linha só): assunto do e-mail. Exemplo: `Liquidação de 14/10/2026`.
- `corpo` (texto, obrigatório, até 2000 caracteres): o texto do e-mail, em português e sem CPF, cartão ou conta completos. Para quebrar linha, use `\n` dentro do JSON.

## O que devolve

Em `dados`: `confirmacao_id` (como `CONF-ABCDEFGHJK`), `situacao` (`aguardando_confirmacao`), `expira_em` (a prévia vale 15 minutos), o destinatário, `assunto` e `corpo` como serão enviados (CPF, cartão, telefone e e-mail escritos no texto saem mascarados).

- Para lojista e colega, `para` traz o código, o papel, o nome (colega) e o e-mail mascarado.
- Para um endereço digitado, `endereco_digitado` traz o que foi digitado, `destinatario_externo` vem `true` e `aviso` pede que o funcionário confira o endereço: ele recebe exatamente este texto e só confirma marcando que conferiu (ou, se o texto leva dado sensível, digitando o endereço de novo). Repita o aviso na resposta.
- Para colega e endereço digitado, o `aviso` também diz o que sai no texto: quantos dados a máscara escondeu, quais lojistas o texto cita e se há valor em reais. Se o endereço é de exemplo (`.example`, `.test`), o aviso diz que o e-mail não chega a ninguém. Repita isso à pessoa.
- Cada pessoa envia no máximo 5 e-mails em 10 minutos e 20 por dia. No teto a prévia não sai (`parametro_invalido`, "Nada foi enviado."): diga à pessoa para esperar.

Erros possíveis: `parametro_invalido` (nenhum ou mais de um destinatário, `papel_contato` sem `id_cliente`, endereço ou código fora do formato, assunto ou corpo vazio ou longo demais), `permissao_negada` (lojista fora da sua carteira, ou código de lojista de fora da carteira citado no texto de um e-mail para colega ou endereço digitado), `nao_encontrado` (lojista sem contato com esse papel, ou colega que não existe) e `integracao_indisponivel` (a forma de envio da pessoa não está pronta, o serviço está fora do ar ou há prévias demais esperando confirmação).

## Para quem mantém

- Área: `comunicacao`. Acesso: escrita em duas fases (`ferramentas/confirmacoes.py`), listada em `governanca.ESCRITA_COM_CONFIRMACAO`.
- Fase 1 (o agente): `montar` confere a forma de envio da pessoa (`envio_de_email.exigir_pronta`), valida o destinatário (exatamente um dos três), a carteira e o texto, e guarda o pedido. O modelo vê a prévia já mascarada; a conta de onde o e-mail sai (`enviado_por`) só aparece no cartão da pessoa.
- Fase 2 (a pessoa): `confirmacoes.confirmar(confirmacao_id, usuario, destinatario_conferido, endereco_digitado)` revalida cargo e carteira e chama `efetivar`, que envia pela forma escolhida na prévia (`ferramentas/integracoes/envio_de_email.py`). Uso único, só o mesmo funcionário, validade de 15 minutos. Não existe ferramenta de confirmar: o agente não alcança a fase 2.
- Formas de envio, uma escolha de cada pessoa em Conectores (padrão `plataforma`; nunca trocada em silêncio: se a escolhida não está pronta, recusa e orienta):
  - `plataforma`: o SMTP do .env, com o primeiro nome de quem confirmou no remetente ("Ana via Stone") e o e-mail dele no "responder para". Sem `EMAIL_SMTP_HOST` o envio está desligado e `montar` responde `integracao_indisponivel`.
  - `smtp_proprio`: o servidor que a pessoa cadastrou (`ferramentas/integracoes/email/smtp_proprio.py`), com a conta dela como remetente.
  - `gmail` e `outlook`: a Gmail API e o Microsoft Graph (`sendMail`), com o token da pessoa e só o escopo de envio (não leem a caixa), com a conta dela como remetente.
  - O destinatário é sempre o da prévia, em todas.
- Endereço digitado (`endereco`): a prévia sai com `destinatario_externo` e o aviso, o texto passa pela máscara de texto que sai da plataforma (CPF, cartão, telefone e e-mail), e a confirmação só vale com `destinatario_conferido=True` (campo opcional de `POST /conversas/{id}/confirmacoes/{id}`; sem ele a rota responde 422 e a prévia continua). Se o texto leva dado mascarado ou cita lojista, ou o assistente leu conteúdo de terceiros há pouco (`leitura_de_terceiros`), o pedido guarda `endereco_a_digitar` e a conferência é `endereco_digitado` igual ao destinatário (`confirmacoes.conferencia_que_falta`). Lojista de fora da carteira citado no texto é recusado, na prévia e de novo ao enviar.
- Quem pode: os cargos com a categoria `contato` (atendimento N1 e N2, supervisor, ouvidoria, cobrança e coordenador financeiro), sempre dentro da própria carteira.
- LGPD: assunto e corpo passam pela máscara antes da prévia, e é esse texto que vai. O conteúdo some do pedido ao confirmar, cancelar ou expirar. O registro de chamadas guarda só metadados, nunca o endereço digitado nem o texto.
- Integração: `email` (`ferramentas/integracoes/email/`) para a plataforma; `google_workspace` e `microsoft_365` para Gmail e Outlook. A ficha lista as três como alternativas (`integracoes_alternativas`): basta uma estar ligada para a ferramenta aparecer, e a prévia confere a da pessoa. O sistema `email` de `mock.falhas` desliga o envio pela plataforma.
- Interface: `titulo` e `rotulos_da_previa` na ficha montam o objeto `Confirmacao` do contrato do front (`confirmacoes.confirmacoes_da_execucao`), com `destinatario_externo` e `exige_endereco_digitado`.
- Automações: o dono pode fixar um endereço e deixar o envio sair sozinho (`ferramentas/envio_automatico.py`). O agente da automação escreve o endereço-marcador (`DESTINATARIO_DA_AUTOMACAO`, de `ferramentas/envio_automatico.py`; com mais de um e-mail fixado, o marcador numerado de `marcador_do_email`, um para cada destino) em `endereco`; `montar` troca pelo endereço fixado e o esconde do modelo (`campos_so_da_interface` no conteúdo). Sai sozinho só o que passa nas travas: destino igual ao fixado, texto sem dado mascarado nem código de lojista, sem leitura de terceiros na execução (a menos que o dono libere) e um e-mail por destino fixado em cada execução. O resto fica como prévia na fila. `destino_do_envio` e `com_dado_sensivel` são os ganchos que o módulo lê.
- Teto de envios: `ferramentas/limite_de_envios.py`. `montar` só confere (`exigir`); `efetivar` reserva a vaga (`reservar`) em volta do envio, devolve se nada saiu e mantém se o envio é incerto.
- Ligações com outras frentes:
  - Tabela e rotas de confirmação: marcador do back-end em `ferramentas/confirmacoes.py`.
  - Interface: o cartão de revisão mostra o aviso do endereço digitado, a conta de envio e a caixa "Conferi o destinatário", que envia `destinatario_conferido`, ou o campo para digitar o endereço, que envia `endereco_digitado` (`frontend/js/telas/chat.js`).
  - [A FAZER (Christopher e Isack, agentes, KAN-55): avisar no `Turno` que há prévia aguardando, para o orquestrador mostrar o cartão sem depender do texto do FINAL]
  - [DECIDIR (Pedro e Brenno, segurança): se o supervisor pode confirmar a prévia de outra pessoa; hoje só quem pediu confirma]
- Limites conhecidos: o teto de envios e a fila de prévias ficam em memória (zeram ao reiniciar; com vários processos, cada um conta o seu); depois de um envio incerto (o servidor não confirmou), conferir a caixa de saída antes de pedir outra prévia; a conferência do host do SMTP próprio é feita a cada conexão, mas ainda há uma janela mínima de DNS entre a conferência e a conexão.
- Situação: ativa, dados sintéticos. Nos testes, para servidores locais (`backend/tests/apoio_smtp.py` e `apoio_escritorio.py`).
