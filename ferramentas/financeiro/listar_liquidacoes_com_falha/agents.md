# listar_liquidacoes_com_falha

Lista os depósitos (liquidações) que falharam ou foram devolvidos nos lojistas do seu escopo.

## Quando usar

Use para "quais depósitos falharam", "quem não recebeu esta semana", "as devoluções do mês". Para as liquidações de um lojista específico, use `consultar_liquidacoes_cliente`.

## Quando não usar

Não use para conferir se um depósito bateu com a agenda (use `conferir_liquidacoes`) nem para reprocessar: aqui só se lê.

## Parâmetros

- `data_inicio`, `data_fim` (data, opcionais): o período, inclusivo. Quem só consulta uma janela de dias (como o atendente N1, 90 dias) não pode pedir antes dela.
- `limite` (inteiro, opcional): de 1 a 50 por página. Se faltar, vêm 20.
- `pagina` (inteiro, opcional): de 1 a 100. Se faltar, é a primeira.

## O que devolve

Em `dados`: `liquidacoes`, `total_encontrado`, `pagina`, `truncado` e `janela_dias`. Cada uma tem `id_liquidacao`, `id_cliente`, `data`, `valor`, `situacao` (`falhou` ou `devolvida`) e `motivo_falha`, da mais recente para a mais antiga. `truncado` verdadeiro quer dizer que há mais: peça a `pagina` seguinte.

Erros possíveis: `parametro_invalido` (data inicial depois da final, limite ou página fora do intervalo) e `permissao_negada` (período fora da janela do cargo).

## Para quem mantém

- Área: `financeiro`. Acesso: leitura.
- Integração: `sql`, pelo mock (`listar_liquidacoes_com_falha`), com escopo de carteira, período e página na própria consulta.
- Permissão: categoria `liquidacao`; a janela de dias do cargo vale como em `consultar_liquidacoes_cliente`.
- Conteúdo de terceiros na saída: não.
- Situação: ativa, dados sintéticos.
