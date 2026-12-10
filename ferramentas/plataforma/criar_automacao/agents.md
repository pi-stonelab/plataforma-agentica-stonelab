# criar_automacao

Agenda uma tarefa para mais tarde ou para repetir ("daqui a 5 minutos", "toda segunda às 9h"). A automação é um pedido que o mesmo agente faz sozinho numa agenda, repetindo ou uma única vez numa data marcada. Nada é criado antes de a pessoa confirmar no cartão.

## Quando usar

Use quando a pessoa pedir algo recorrente ("toda segunda", "todo dia às 8h", "me traga sempre", "avise toda sexta") ou algo para mais tarde, uma vez só ("daqui a 2 horas faça isso", "amanhã às 9h me traga o resumo", "dia 15/12 às 8h"). A automação roda com o mesmo agente desta conversa e com o acesso da própria pessoa, então nunca consegue mais do que ela consegue.

Preencha `pedido` com a ordem que o agente vai receber em cada execução, escrita como instrução completa (o que consultar, de qual período, o que entregar) e sem a parte da agenda. Preencha `quando` com a agenda nas palavras da pessoa. Se ela não disse quando, use PERGUNTAR antes de chamar a ferramenta. Não invente o dia nem a hora.

Para uma vez só, a execução precisa estar pelo menos 1 minuto à frente ("daqui a 3 minutos" vale; o agendador confere a cada 30 segundos, então o resultado pode chegar até meio minuto depois da hora), e quem roda é o agendador da plataforma: o resultado fica na conversa da automação, em Automações, e não aqui. Diga isso, sem prometer o horário exato. Se a pessoa quer o resultado agora, não use a ferramenta: faça a tarefa.

Se o pedido manda algo para fora (um resumo por e-mail, um aviso no Slack ou no Telegram), use PERGUNTAR antes de chamar a ferramenta, uma pergunta só, para o que a pessoa ainda não disse: para onde vai (o endereço de e-mail, o canal ou o chat) e se ela quer conferir cada envio na fila "Aguardando você" ou que saia sozinho. Não escreva o endereço em `pedido`: ele vai só em `destinos` (ou em `enviar_para`). Pode haver vários destinos, de formas diferentes ou da mesma forma (por exemplo dois e-mails e um canal do Slack): coloque todos em `destinos`, sem repetir nenhum. Os destinos ficam fixos na automação; o agente da automação nunca escolhe outro e manda uma mensagem para cada um.

Explique em uma frase o que as travas fazem: o envio sozinho só vai para os destinos fixados (uma mensagem para cada um), e texto com dado sensível (CPF, cartão, telefone, código de lojista no e-mail) fica na fila para ela conferir. Se a automação lê conteúdo de terceiros (Slack, e-mail, documentos) e a pessoa quer que o envio saia sozinho mesmo assim, só use `sozinho_com_leitura_de_terceiros` se ela disser isso com clareza; senão use `sozinho` e avise que, depois dessa leitura, o envio espera na fila.

Depois de usar, responda com FINAL dizendo que a prévia está esperando a confirmação na tela e repita o que está nela: nome, quando e o que faz. Se a prévia trouxer "Deduzi", diga o que foi deduzido para a pessoa conferir. Nunca diga que a automação foi criada.

## Quando não usar

Não use para uma tarefa que a pessoa quer agora: faça a tarefa. Não use para mudar ou apagar uma automação que já existe: isso se faz na tela Automações.

## Parâmetros

- `pedido` (texto, obrigatório, até 1000 caracteres): o que o agente deve fazer em cada execução. Sem CPF, cartão, e-mail nem telefone: para falar de um lojista, use o código (como `M00001`).
- `quando` (texto, obrigatório, até 200 caracteres): a agenda em palavras, como "toda segunda às 9h", "todo dia às 18h", "nos dias úteis de manhã", "daqui a 2 horas", "amanhã às 9h" ou "dia 15/12 às 8h". Sem dado pessoal. Uma data sem hora usa 09:00 e a prévia avisa em "Deduzi".
- `nome` (texto, opcional, até 80 caracteres): um nome curto para a automação. Sem ele, a plataforma usa as primeiras palavras do `pedido`.
- `envio` (texto, opcional): `fila` (padrão: cada envio da automação vira prévia para a pessoa conferir e enviar), `sozinho` (sai sozinho para o destino fixado) ou `sozinho_com_leitura_de_terceiros` (sai sozinho mesmo depois de a automação ler Slack, e-mail ou documentos).
- `destinos` (texto, opcional, até 10 destinos): a lista de para onde enviar, cada item no formato `forma:destino` e separados por ponto e vírgula, como `email:nome@exemplo.example; email:outro@exemplo.example; slack:plantao`. A `forma` é `email`, `slack` ou `telegram`; o destino é o endereço digitado pela pessoa, o canal do Slack ou o chat do Telegram da lista liberada. Não repita um destino.
- `enviar_por` e `enviar_para` (texto, opcionais): o jeito antigo, para um destino só (`email`, `slack` ou `telegram` e o destino). Se vierem junto com `destinos`, entram na lista como mais um destino. Com `envio` e sem nenhum destino, a ferramenta recusa.

## O que devolve

Em `dados`: `confirmacao_id`, `situacao` (`aguardando_confirmacao`), `expira_em`, `nome_da_automacao`, `agente`, `quando`, `o_que_faz` e, se a plataforma completou parte da agenda, `deduzi` e `aviso`. O envio escolhido aparece só no cartão da pessoa, não no que volta para você: repita o que ela pediu.

Erros possíveis: `parametro_invalido` (texto vazio, longo ou com dado pessoal, destino de envio que não vale ou faltando, agenda que não dá para entender, horário único com menos de 1 minuto de antecedência ou já passado, ou o limite de 10 automações ativas), `permissao_negada` (a pessoa não pode usar este agente em uma automação) e `integracao_indisponivel` (as automações estão fora do ar; nada foi criado).

## Para quem mantém

- Área: `plataforma`. Escrita em duas fases (`ferramentas/confirmacoes.py`), listada em `governanca.ESCRITA_COM_CONFIRMACAO`. Sem categoria de dado: o que a ferramenta lê é só o que o próprio agente escreveu.
- As automações vivem no back-end, e esta pasta não importa o back-end. O encaixe é `ferramentas/automacoes_da_plataforma.py`: o back-end liga `interpretar` (confere o acesso da pessoa ao agente, a vaga entre as 10 ativas e entende a agenda, sem gravar) e `criar` (as mesmas regras de `POST /automacoes`). Sem encaixe, a ferramenta responde `integracao_indisponivel`.
- O agente da automação é o `agente_id` do contexto da execução, nunca um argumento do modelo.
- `catalogo.ferramentas_para_automacao` tira esta ferramenta: automação não cria automação.
- O envio (`ferramentas/envio_automatico.py`): `destinos` e `enviar_para` não passam pela conferência de dado pessoal de `pedido`, `quando` e `nome` (o e-mail é o que a pessoa quer fixar), mas cada destino só entra se for um endereço bem formado ou um canal e um chat da lista que o `.env` libera, sem repetir e até `LIMITE_DE_DESTINOS` (10). Na execução, o agente usa o marcador do e-mail (numerado quando há vários) e `enviar_sozinhas` manda no máximo uma mensagem por destino fixado. O campo `envio` da prévia é só da interface e libera o texto da máscara (lista fechada em `test_ferramentas_campos_liberados.py`).
- LGPD: `pedido`, `quando` e `nome` com CPF, cartão, e-mail ou telefone são recusados (`mascara.contem_dado_pessoal`); o registro de chamadas guarda só o id da automação criada.
- Situação: ativa.
