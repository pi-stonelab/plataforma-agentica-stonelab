# mudar_situacao_chamado_jira

Prepara a mudança de situação de um chamado interno do Jira (por exemplo, de Em andamento para Concluído) e deixa a prévia esperando a confirmação do funcionário; nesta etapa nada é alterado.

## Quando usar

Use quando o funcionário pedir para andar com um chamado: começar, concluir ou reabrir. A prévia mostra o resumo, a
situação de hoje e a nova, para ele conferir. Depois de usar, responda com FINAL dizendo que a prévia está
esperando a confirmação na tela. Nunca diga que a situação já mudou.

## Quando não usar

Não use para chamado de lojista (código como `CH000001`): para esse, use `atualizar_situacao_chamado`, do CRM. Não use
para dizer quem cuida do chamado (`atribuir_chamado_jira`) nem para acrescentar informação (`comentar_chamado_jira`).

## Parâmetros

- `chave` (texto, obrigatório): a chave do chamado. Exemplo: `KAN-123`. Só projetos liberados.
- `situacao` (texto, obrigatório, até 40 caracteres): a situação de destino, como o funcionário falou ("concluído",
  "em andamento"). Cada projeto tem o seu fluxo: só vale uma situação para onde o Jira deixa o chamado ir agora.

## O que devolve

Em `dados`: `confirmacao_id`, `situacao` (`aguardando_confirmacao`), `expira_em`, `chave_jira` e `nova_situacao`. O
resumo aparece só no cartão do funcionário.

Erros possíveis: `parametro_invalido` (chave fora do formato ou de projeto não liberado; situação para onde o chamado
não vai agora: a mensagem lista as possíveis, ofereça-as), `nao_encontrado` (o chamado não existe ou a conta Jira do
funcionário não o vê) e `integracao_indisponivel` (inclui o funcionário sem a conta Jira conectada em Conectores ou
sem a permissão de escrita: nem a prévia sai, repasse a orientação).

## Para quem mantém

- Área: `chamados_internos`. Acesso: escrita em duas fases, listada em `governanca.ESCRITA_COM_CONFIRMACAO`.
  Categoria `chamado_interno`.
- Fase 1 lê o chamado e as mudanças que o fluxo aceita (`GET .../transitions`). Fase 2 procura a mudança de novo (o
  fluxo pode ter andado desde a prévia) e faz `POST .../transitions` com a conta de quem confirmou. A plataforma não
  preenche campos extras: se o fluxo do projeto exigir um (resolução, por exemplo), o Jira recusa e nada muda.
- Registro de uso: guarda só a chave do chamado.
- Situação: ativa. Modo simulado: situação em memória, com o aviso em `fonte`.
