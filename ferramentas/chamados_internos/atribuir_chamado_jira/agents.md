# atribuir_chamado_jira

Prepara a atribuição de um chamado interno do Jira (a quem pediu, a um colega ou a ninguém) e deixa a prévia esperando a confirmação do funcionário; nesta etapa nada é alterado.

## Quando usar

Use quando o funcionário pedir para pegar um chamado ("fica comigo"), passar para um colega ou tirar o responsável.
A prévia mostra o resumo, quem está com o chamado hoje e quem vai receber, para ele conferir. Depois de usar,
responda com FINAL dizendo que a prévia está esperando a confirmação na tela. Nunca diga que o chamado já foi
atribuído.

## Quando não usar

Não use para chamado de lojista (código como `CH000001`): esse é do CRM, nas ferramentas de atendimento. Não use para
trocar a situação do chamado (`mudar_situacao_chamado_jira`) nem para acrescentar informação (`comentar_chamado_jira`).

## Parâmetros

- `chave` (texto, obrigatório): a chave do chamado. Exemplo: `KAN-123`. Só projetos liberados.
- `responsavel` (texto, obrigatório, até 80 caracteres): `eu` (o próprio funcionário), `ninguem` (tira o responsável)
  ou o nome da pessoa, como o funcionário falou ("Carla"). Só pessoas que podem receber chamados daquele projeto.
  Não escreva e-mail nem código de conta.

## O que devolve

Em `dados`: `confirmacao_id`, `situacao` (`aguardando_confirmacao`), `expira_em`, `chave_jira` e `novo_responsavel`.
O resumo e o responsável de hoje aparecem só no cartão do funcionário.

Erros possíveis: `parametro_invalido` (chave fora do formato ou de projeto não liberado; chamado que já está com essa
pessoa; nome que casa com mais de uma pessoa: a mensagem lista os nomes, peça o nome completo),
`nao_encontrado` (o chamado não existe, a conta Jira do funcionário não o vê ou não há ninguém com esse nome que
possa recebê-lo) e `integracao_indisponivel` (inclui o funcionário sem a conta Jira conectada em Conectores ou sem a
permissão de escrita: nem a prévia sai, repasse a orientação).

## Para quem mantém

- Área: `chamados_internos`. Acesso: escrita em duas fases, listada em `governanca.ESCRITA_COM_CONFIRMACAO`.
  Categoria `chamado_interno`.
- Fase 1 lê o chamado e pergunta ao Jira quem pode recebê-lo (`user/assignable/search`, até 5 nomes; "eu" vem de
  `myself`). Só o nome vai ao cartão e ao modelo; o id da conta Atlassian fica só no pedido pendente, e nunca há e-mail.
  Fase 2 faz `PUT /rest/api/3/issue/{chave}/assignee` com a conta de quem confirmou: se o Jira não deixa a pessoa
  atribuir, ele recusa e nada muda. Qualquer nível pode atribuir; a permissão é a do Jira.
- Escopo `read:jira-user` junto da escrita (por isso, quem conectou o Jira só para leitura não é afetado).
- Registro de uso: guarda só a chave do chamado.
- Situação: ativa. Modo simulado: responsável em memória, com o aviso em `fonte`.
