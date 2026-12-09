# listar_chamados_abertos

Lista os chamados abertos de todos os lojistas do seu escopo, do prazo mais curto para o mais longo.

## Quando usar

Use quando o usuário quiser a visão geral da carteira: "quais chamados estão atrasados", "os críticos em aberto", "o que está aguardando a área interna". Para os chamados de um lojista, use `listar_chamados_cliente`; para os que estão com o próprio usuário, `listar_meus_chamados`.

## Quando não usar

Não use para ler as mensagens do chamado (use `consultar_chamado`). Não traz chamado já resolvido ou fechado.

## Parâmetros

- `prioridade` (texto, opcional): `baixa`, `média`, `alta` ou `crítica`.
- `categoria` (texto, opcional): uma das categorias de chamado, como `Recebimento` ou `Fatura e aluguel`.
- `situacao` (texto, opcional): `novo`, `em_atendimento`, `aguardando_lojista` ou `aguardando_area_interna`.
- `prazo` (texto, opcional): `estourado` para só os que já passaram do prazo.
- `limite` (inteiro, opcional): de 1 a 50 por página. Se faltar, vêm 20.
- `pagina` (inteiro, opcional): de 1 a 100. Se faltar, é a primeira.

## O que devolve

Em `dados`: `chamados`, `total_encontrado`, `pagina`, `truncado` e `atrasados_na_pagina`. Cada chamado tem `codigo`, `protocolo`, `id_cliente`, `categoria`, `prioridade`, `situacao`, `id_responsavel`, `dias_em_aberto`, `prazo_estourado`, `aberto_em` e `prazo_em`, sem o resumo nem as mensagens. `truncado` verdadeiro quer dizer que há mais: peça a `pagina` seguinte.

Erros possíveis: `parametro_invalido` (filtro fora da lista, limite ou página fora do intervalo).

## Para quem mantém

- Área: `atendimento`. Acesso: leitura. Só a área de atendimento (como `listar_meus_chamados`).
- Integração: `crm`, pelo mock (`listar_chamados_abertos`), com carteira, filtros e página na própria consulta.
- Permissão: categoria `chamado`; o escopo vem do cargo e lojista fora dele nunca aparece.
- Conteúdo de terceiros na saída: não (só códigos e listas fechadas).
- Situação: ativa, dados sintéticos.
