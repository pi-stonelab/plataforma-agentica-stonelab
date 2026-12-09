# resumir_carteira

Conta os lojistas do seu escopo: o total e quantos há por situação, por carteira e por porte.

## Quando usar

Use para "quantos lojistas eu tenho", "quantos estão bloqueados", "como está a minha carteira". É a forma barata de responder uma pergunta de quantidade, sem listar um por um.

## Quando não usar

Não use para saber quais são os lojistas (use `listar_clientes`) nem para os dados de um lojista (use `consultar_cliente`).

## Parâmetros

Nenhum.

## O que devolve

Em `dados`: `total` e três contagens, `por_situacao`, `por_carteira` e `por_porte`, cada uma um mapa do valor para a quantidade (só aparecem os valores que existem no seu escopo). Não traz nome nem código de lojista.

## Para quem mantém

- Área: `atendimento`. Acesso: cálculo (só contagem, nada é lido por lojista).
- Integração: `crm`, pelo cadastro do mock (`contar_lojistas`), com o escopo de carteira na própria consulta.
- Permissão: categoria `cadastral`. Cargo sem lojista no escopo recebe `total` 0.
- Conteúdo de terceiros na saída: não (só números).
- Situação: ativa, dados sintéticos.
