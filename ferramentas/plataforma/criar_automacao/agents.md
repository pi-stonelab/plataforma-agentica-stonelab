# criar_automacao

Prepara uma automação: um pedido que o mesmo agente faz sozinho numa agenda, repetindo ou uma única vez numa data marcada. Nada é criado antes de a pessoa confirmar no cartão.

## Quando usar

Use quando a pessoa pedir algo recorrente ("toda segunda", "todo dia às 8h", "me traga sempre", "avise toda sexta") ou algo para mais tarde, uma vez só ("daqui a 2 horas faça isso", "amanhã às 9h me traga o resumo", "dia 15/12 às 8h"). A automação roda com o mesmo agente desta conversa e com o acesso da própria pessoa, então nunca consegue mais do que ela consegue.

Preencha `pedido` com a ordem que o agente vai receber em cada execução, escrita como instrução completa (o que consultar, de qual período, o que entregar) e sem a parte da agenda. Preencha `quando` com a agenda nas palavras da pessoa. Se ela não disse quando, use PERGUNTAR antes de chamar a ferramenta. Não invente o dia nem a hora.

Para uma vez só, a execução precisa estar pelo menos 5 minutos à frente, e quem roda é o agendador da plataforma: o resultado fica na conversa da automação, em Automações, e não aqui. Diga isso, sem prometer o horário exato. Se a pessoa quer o resultado agora, não use a ferramenta: faça a tarefa.

Depois de usar, responda com FINAL dizendo que a prévia está esperando a confirmação na tela e repita o que está nela: nome, quando e o que faz. Se a prévia trouxer "Deduzi", diga o que foi deduzido para a pessoa conferir. Nunca diga que a automação foi criada.

## Quando não usar

Não use para uma tarefa que a pessoa quer agora: faça a tarefa. Não use para mudar ou apagar uma automação que já existe: isso se faz na tela Automações.

## Parâmetros

- `pedido` (texto, obrigatório, até 1000 caracteres): o que o agente deve fazer em cada execução. Sem CPF, cartão, e-mail nem telefone: para falar de um lojista, use o código (como `M00001`).
- `quando` (texto, obrigatório, até 200 caracteres): a agenda em palavras, como "toda segunda às 9h", "todo dia às 18h", "nos dias úteis de manhã", "daqui a 2 horas", "amanhã às 9h" ou "dia 15/12 às 8h". Sem dado pessoal. Uma data sem hora usa 09:00 e a prévia avisa em "Deduzi".
- `nome` (texto, opcional, até 80 caracteres): um nome curto para a automação. Sem ele, a plataforma usa as primeiras palavras do `pedido`.

## O que devolve

Em `dados`: `confirmacao_id`, `situacao` (`aguardando_confirmacao`), `expira_em`, `nome_da_automacao`, `agente`, `quando`, `o_que_faz` e, se a plataforma completou parte da agenda, `deduzi` e `aviso`.

Erros possíveis: `parametro_invalido` (texto vazio, longo ou com dado pessoal, agenda que não dá para entender, horário único com menos de 5 minutos de antecedência ou já passado, ou o limite de 10 automações ativas), `permissao_negada` (a pessoa não pode usar este agente em uma automação) e `integracao_indisponivel` (as automações estão fora do ar; nada foi criado).

## Para quem mantém

- Área: `plataforma`. Escrita em duas fases (`ferramentas/confirmacoes.py`), listada em `governanca.ESCRITA_COM_CONFIRMACAO`. Sem categoria de dado: o que a ferramenta lê é só o que o próprio agente escreveu.
- As automações vivem no back-end, e esta pasta não importa o back-end. O encaixe é `ferramentas/automacoes_da_plataforma.py`: o back-end liga `interpretar` (confere o acesso da pessoa ao agente, a vaga entre as 10 ativas e entende a agenda, sem gravar) e `criar` (as mesmas regras de `POST /automacoes`). Sem encaixe, a ferramenta responde `integracao_indisponivel`.
- O agente da automação é o `agente_id` do contexto da execução, nunca um argumento do modelo.
- `catalogo.ferramentas_para_automacao` tira esta ferramenta: automação não cria automação.
- LGPD: `pedido`, `quando` e `nome` com CPF, cartão, e-mail ou telefone são recusados (`mascara.contem_dado_pessoal`); o registro de chamadas guarda só o id da automação criada.
- Situação: ativa.
