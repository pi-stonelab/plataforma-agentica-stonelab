# Monitoramento: de onde vem o custo dos tokens e por quê

Texto de apoio para a apresentação final. Explica as escolhas por trás da conta de custo da tela de Monitoramento (slides 9, 40 e 41 da Sprint 1). Os números de exemplo foram medidos numa verificação local, com a API real e o modelo em modo mock. Nesse modo os tokens são estimados pelo número de palavras, então os valores servem de ordem de grandeza.

## O problema

O modelo da plataforma (Qwen3, no servidor Ollama do professor) é local: ninguém nos cobra por uso. Mesmo assim, uma plataforma dessas numa empresa de verdade precisa mostrar quanto cada pessoa e cada agente consome, e o projeto prevê um limite de gasto por pessoa (decisão da Milene). Por isso o custo da tela é simulado: é quanto o uso custaria se fosse cobrado.

## A conta

```
custo = tokens de entrada × R$ 5 ÷ 1.000.000  +  tokens de saída × R$ 25 ÷ 1.000.000
```

São R$ 5 por milhão de tokens de entrada e R$ 25 por milhão de tokens de saída. A conta fica em `backend/app/registro.py` (`custo_simulado`). Um token é um pedaço de texto, entre uma sílaba e uma palavra curta. É a unidade em que o modelo lê e escreve, e a unidade em que os modelos de linguagem costumam ser cobrados. Tokens de entrada são tudo o que mandamos ao modelo (o roteiro do agente, o histórico, a pergunta e o resultado das ferramentas). Tokens de saída são o que o modelo escreve de volta.

## Por que a conta é assim

1. Token e não "por mensagem" ou "por minuto". Uma pergunta curta e um pedido com muito histórico gastam coisas muito diferentes, e só o token mostra isso.
2. Os tokens vêm do servidor. A cada resposta o Ollama informa quantos tokens leu (`prompt_eval_count`) e quantos escreveu (`eval_count`). Usamos esses valores e não estimamos nada, porque é a medida mais fiel que temos. Só no modo mock (testes e demonstração sem servidor) o `LLMClientMock` estima pelo número de palavras.
3. Entrada e saída têm preços diferentes, como no mercado. Os provedores cobram a saída mais cara porque o modelo lê a entrada toda de uma vez, mas escreve a saída um token por vez, e cada token novo pede uma nova passada pelo modelo. A proporção que usamos, 5 para 1, é a do Haiku 4.5 e do Opus 4.8 da Anthropic e a dos modelos GPT-6 da OpenAI. No nosso caso a saída pesa pouco no total: um passo do agente reenvia o roteiro, o histórico e o que as ferramentas devolveram, então é quase todo entrada. Na estimativa da criação de agentes, a saída é cerca de 3% dos tokens de um passo e cerca de 14% do custo dele.
4. Os valores, R$ 5 e R$ 25 por milhão, são o preço de lista do Claude Haiku 4.5 (US$ 1 e US$ 5 por milhão) a um dólar fixo de R$ 5. Escolhemos a faixa de um modelo pequeno porque o Qwen3 que o servidor roda é de porte pequeno a médio. É uma escolha de projeto: ninguém comparou a qualidade do Qwen3 com a do Haiku, e ninguém mediu o custo real de rodá-lo. O dólar fica fixo de propósito, para o custo da tela não mudar de um dia para o outro por causa do câmbio.
5. A escala fica razoável para um limite mensal. Na verificação local, uma pergunta (duas chamadas ao modelo) usou 451 tokens de entrada e 26 de saída. A conta é 451 × 5 + 26 × 25 = 2.905, ou R$ 0,0029 (com a conta antiga, R$ 0,01 por mil tokens para tudo, dava R$ 0,0048). Uma pergunta de uso real custa mais que essa de teste, de R$ 0,07 (4 passos) até R$ 0,175 (o teto de 10 passos); a seção do limite faz essa conta. Na criação de agentes, um uso de agente com 5 ferramentas (9 passos) é estimado em R$ 0,16, e 50 usos por mês em R$ 7,88. A parte de saída dessa estimativa (100 tokens por passo) é um palpite. Falta medir, no Qwen real, a média de `uso_modelo.tokens_saida` por chamada.
6. O custo é gravado na hora, em cada chamada (`uso_modelo.custo_simulado`). Se o preço mudar depois, o histórico não é reescrito sem querer. A tabela também guarda o nome do modelo, então no futuro dá para ter um preço por modelo. Foi o que aconteceu em 09/12, quando trocamos o preço único de R$ 0,01 por mil tokens pelo par atual: as linhas antigas ficaram com a conta antiga. Num banco novo, criado pelo seed, isso não aparece. Num banco de desenvolvimento com uso antigo, o gasto do mês mistura as duas contas até o mês virar.
7. A tela avisa que é aproximação, por três motivos: o preço é simulado, os tokens são os que o servidor informa (ou estimados, no mock) e os valores são arredondados em 4 casas. O aviso mostra os dois preços usados. Sem ele, o número poderia ser lido como fatura.
8. Valores abaixo de R$ 1 aparecem com até 4 casas. Uma pergunta custa frações de centavo, e com 2 casas o gasto parecia parado mesmo com o uso crescendo.
9. O limite de gasto só avisa (80% e 100%) e não bloqueia. O que acontece em 100% é decisão de produto (Milene), e bloquear exige o fluxo de aprovação do gestor, que é da Sprint 3. Os valores do limite o grupo estimou, na seção abaixo.
10. Tudo é calculado na hora, a partir do que a plataforma já grava, sem tabela nova. Assim a tela cresce sozinha com o uso e não mexemos no caminho de gravação dos outros. O custo dessa escolha é que, com muito volume, as consultas ficariam lentas; nesse caso entra uma tabela de resumo por dia (a `eventos_erro` da Sprint 3).
11. Os dias e o mês são os de Brasília. Quem usa às 23h30 vê o uso no dia certo, não no seguinte.
12. LGPD: a tela só mostra contagens, tempos, tokens e nomes de agente. Nenhum texto de conversa, argumento de ferramenta ou dado de lojista entra nessas respostas.

## Referência de mercado

Os provedores de modelo por API (Anthropic, OpenAI) cobram por token, com um preço para a entrada e outro, maior, para a saída, e divulgam o preço por milhão de tokens. Numa consulta feita em 09/12/2026, a Anthropic cobrava de US$ 1 de entrada e US$ 5 de saída por milhão no modelo menor (Haiku 4.5) até US$ 5 e US$ 25 no Opus 4.8. A OpenAI vai de centavos de dólar por milhão de entrada nos modelos menores até US$ 10 nos maiores, e nos modelos GPT-6 a saída custa cinco vezes a entrada. Esses preços mudam com frequência e as fontes não concordam em todos os modelos, então servem só como ordem de grandeza.

O que copiamos do mercado é o formato (um preço por milhão de tokens, separado para entrada e saída) e a proporção de 5 para 1. O que adaptamos à nossa realidade:
- Os preços estão em reais, com o dólar fixo em R$ 5, porque a tela é em reais e o custo não deve oscilar com o câmbio.
- Há um par de preços só, porque a plataforma roda um modelo só. A tabela `uso_modelo` já guarda o nome do modelo, então dá para ter um par por modelo mais tarde.
- Ficam de fora os descontos que alguns provedores oferecem (reaproveitar o início do prompt entre chamadas, processar em lote). Dependem do provedor e a conta não tenta imitá-los.
- Usamos a faixa de um modelo pequeno, porque o Qwen3 do servidor tem porte pequeno a médio.

Para comparar, tome a pergunta de teste (451 tokens de entrada e 26 de saída). Com os preços do Haiku 4.5 ela custaria US$ 0,000581, ou R$ 0,0029, o mesmo valor da nossa conta, que foi montada assim. Com os do Opus 4.8 custaria cerca de R$ 0,0145, cinco vezes mais.

Fontes consultadas em 09/12/2026: https://www.g2.com/articles/claude-api-pricing, https://www.cloudzero.com/blog/openai-pricing/ e https://www.cloudzero.com/blog/openai-api-pricing/.

## Limite de gasto por pessoa: de onde vêm R$ 70 e R$ 85

O limite é do mês, por pessoa, e só avisa: aviso em 80% e alerta de erro em 100%, sem bloquear nada. Como o valor não tinha sido definido, o grupo estimou. O limite existe para pegar uso fora do normal, como uma automação em laço ou um agente no teto de passos o dia inteiro. Por isso precisa ficar acima do que uma pessoa que usa muito gasta num mês comum. A estimativa parte de números que já existem no código ou foram medidos, e as premissas de uso estão listadas para quem quiser trocar.

1. Um passo do agente custa R$ 0,0175. O motor gasta 3.100 tokens por passo (medido com o Qwen3 em 08/12), dos quais 100 são de saída (estimativa). A R$ 5 e R$ 25 por milhão, a conta é (3.000 × 5 + 100 × 25) ÷ 1.000.000 = R$ 0,0175.
2. Uma pergunta usa de 4 a 10 passos. Nos cenários de avaliação (`avaliacao.json`), uma pergunta com uma ferramenta usou 4 passos, com duas usou 6 e com três usou 8. Para quem usa muito, tomei 6 passos, ou R$ 0,105 por pergunta. O teto do chat é 10 passos (R$ 0,175).
3. Quem usa muito faz 16 perguntas por dia útil. O projeto conta 15 minutos poupados por uso, então 16 usos são 4 horas de um dia de 8 em que o agente faz o trabalho. Em 22 dias úteis são 352 perguntas, ou R$ 36,96 por mês.
4. Automações e criação de agentes somam o resto. Uma execução de automação usa em média 8 passos (R$ 0,14; o teto é 15, ou R$ 0,2625) e uma automação de dias úteis roda 22 vezes por mês. Criar um agente custa a proposta mais o teste no teto do motor, 11 passos ou R$ 0,19. Um Colaborador intenso tem 3 automações e cria 1 agente por mês (R$ 9,43). Um Supervisor tem 6 automações e cria 6 agentes por mês (R$ 19,64), porque cuida da área.

Somando, o uso intenso fica em R$ 46,39 por mês para o Colaborador (cerca de 8,2 milhões de tokens) e R$ 56,59 para o Supervisor. O limite é esse valor mais 50%, arredondado para múltiplo de 5: R$ 70 e R$ 85. Com isso o aviso de 80% (R$ 56 e R$ 68) fica uns 20% acima do uso intenso. Quem usa muito não recebe aviso à toa, e o aviso aparece quando alguém passa disso.

Duas conferências. A primeira cruza com a tela de criação de agentes: 6 agentes de 5 ferramentas com 50 usos por mês (o padrão da tela) dão R$ 47,25, quase o mesmo do Colaborador intenso. A segunda é o teto absoluto: o chat sempre no máximo de passos (R$ 61,60) mais as 10 automações diárias que a plataforma permite, todas no máximo (R$ 78,75), dão R$ 140,35. O limite fica entre o uso intenso e esse teto, então só uso fora do normal chega a 100%.

O Supervisor tem R$ 85 e não o dobro do Colaborador, como no mock da interface. Ele usa o agente como o Colaborador e soma mais automações e mais criação e teste de agentes da área, o que explica uns 20% a mais. O 20 e o 40 do mock eram valores de tela, sem conta por trás.

O que pode estar errado: as premissas de uso (16 perguntas por dia, 3 e 6 automações, 8 passos por execução) são hipóteses, porque a plataforma ainda não tem uso real; o custo por passo vem de uma medição e de uma estimativa; e o preço é simulado. Trocar o valor é mudar `LIMITE_GASTO_COLABORADOR` e `LIMITE_GASTO_SUPERVISOR` no `.env`. Quando houver uso real, vale recalcular: a tabela `uso_modelo` dá o gasto de cada pessoa no mês, e o limite pode ser o gasto das pessoas que mais usam, com a mesma folga de 50% por cima.

## Como explicar em 30 segundos

O modelo roda em servidor próprio, então não existe fatura. Para mostrar o consumo de cada pessoa e de cada agente, a plataforma conta os tokens que o servidor informa em cada chamada e converte em reais do jeito que os provedores de modelo cobram: um preço por milhão de tokens lidos (R$ 5) e outro, cinco vezes maior, por milhão de tokens escritos (R$ 25). Os valores seguem a faixa de um modelo pequeno comercial, o Haiku 4.5, com o dólar fixo em R$ 5. O número é uma aproximação, e a tela avisa isso, mas serve para comparar agentes, ver quem mais usa e aplicar um limite por pessoa.

## Perguntas que a banca pode fazer

O custo é real? Não. O modelo é local e não há cobrança. O valor é simulado e a tela diz que é aproximado.

Por que R$ 5 e R$ 25 por milhão? São o preço de lista de um modelo pequeno do mercado (Haiku 4.5, US$ 1 e US$ 5) a R$ 5 por dólar. Dá uma escala realista para o limite mensal. Trocar o preço é mudar duas constantes em `registro.py`, e o histórico já gravado continua como foi calculado.

Por que a saída custa mais que a entrada? Porque o modelo escreve um token de cada vez, e cada um pede uma nova passada pelo modelo, enquanto a entrada é lida toda de uma vez. É assim que o mercado cobra, e copiamos a proporção de 5 para 1.

Esse preço foi calibrado com o Qwen? Não. Escolhemos a faixa de um modelo pequeno comercial. O servidor é do professor e não temos o custo real de rodá-lo.

De onde vieram R$ 70 e R$ 85? Do uso de uma pessoa que usa muito (16 perguntas por dia útil e algumas automações), calculado com o custo de um passo do agente, mais 50% de folga. As premissas estão na seção do limite, e os valores se trocam por variável de ambiente.

Por que não bloqueia ao chegar no limite? Porque a regra de 100% ainda depende da decisão do produto, e o bloqueio precisa do fluxo de aprovação do gestor. Hoje a plataforma avisa em 80% e 100%.

E se trocarmos de modelo? Os tokens continuam sendo medidos pelo servidor. Só os preços precisariam ser ajustados, e a tabela de uso já guarda o nome do modelo, o que permite um preço por modelo.

Os números são confiáveis? Os tokens, as execuções, os erros e a latência vêm direto do que a plataforma grava, e o custo é uma conta simples em cima dos tokens. A parte aproximada é só o preço.
