# Automações: como funcionam

Uma automação é um agente que roda sozinho, numa agenda, em nome de quem a criou. A pessoa escreve o que quer numa frase, a plataforma mostra o que entendeu ("Entendi assim: ...") e a pessoa confirma ou corrige. Cada execução vira uma conversa marcada como automática. Quando o agente faz uma pergunta ou monta uma prévia de escrita, a execução fica "aguardando você", sem prazo, até a pessoa responder.

Os exemplos vêm dos pedidos de onboarding do DOC-MOCK §9: cobrança toda segunda, aviso diário de chargeback perto do prazo, relatório de sexta do supervisor e conferência diária das liquidações que falharam. Este arquivo descreve o que existe no código. O formato das rotas está em `frontend/CONTRATO_API.md` (§6.7).

Ficou fora, por decisão do Pedro: aviso pelos conectores (Telegram, Slack e e-mail). Os alertas aparecem só dentro da plataforma (selo na barra lateral, faixa "Aguardando você" e aviso no cartão). Também não existe gatilho por evento, agenda mensal nem tratamento de feriado (dias úteis são de segunda a sexta).

## Regras de segurança

- O dono é lido de novo a cada execução (`montar_acesso`). Funcionário desligado ou afastado, perfil fora da lista ou agente que ele não executa mais: a execução fica `negada`, a automação é pausada com `motivo_pausa = "sem_acesso"` e as prévias pendentes dela são descartadas.
- O acesso ao agente é conferido por `executar_agente` (`@exige_permissao(Acao.EXECUTAR)`), numa `Plataforma` nova a cada execução, como no chat.
- Sem ninguém olhando, escrita direta não roda. `catalogo.ferramentas_para_automacao` tira da lista as ferramentas de escrita que agem na hora. As de escrita em duas fases ficam, porque só geram a prévia. Leitura e cálculo ficam. A única exceção é o envio sozinho (seção "Envio do resultado"), que confirma a prévia em nome do dono dentro de travas fixas.
- Cada execução tem um `execucao_id` próprio, que vai ao evento de acesso, ao contexto das ferramentas, ao registro de chamadas, ao `uso_modelo` e à linha de `automacao_execucoes`.
- A instrução vai ao agente como a pergunta do turno. Ela não pode trazer CPF, cartão, e-mail nem telefone: a detecção é a de `ferramentas/mascara.py` (`contem_dado_pessoal`) e a resposta é 422 com mensagem fixa, que não repete o dado. O código de lojista (`M00001`) é permitido, porque o catálogo confere a carteira a cada chamada. O mesmo vale para o nome e para a frase da criação.
- Os logs levam só ids e situação. Nunca a instrução nem a resposta.
- Perfis sem ferramentas (`AdminGlobal`, `Auditor`, `GestorDeAcessos`) não usam as rotas (403 genérico). Automação de outra pessoa responde 404.

## Agenda e agendador

A frequência é `diaria`, `dias_uteis`, `semanal` (com os dias, de 0 = segunda a 6 = domingo) ou `uma_vez` (com o dia em `data_unica`). A hora é `HH:MM` no horário de Brasília (fuso fixo, -03:00). A próxima execução é guardada em UTC. As contas ficam em `app/agenda.py`, que só tem funções puras.

O `Agendador` (`app/agendador.py`) roda dentro do processo da API. A cada ciclo (30 s por padrão, `AUTOMACOES_INTERVALO_SEGUNDOS`) ele busca as automações ativas que venceram e reserva cada uma com uma atualização condicional da `proxima_execucao`. Se outra instância já reservou, nenhuma linha muda e a automação é pulada. A nova data parte de agora, então rodada perdida (API fora do ar) não é recuperada. A linha da execução nasce com `situacao = "rodando"` antes de a rodada começar, e a rodada vai para um pool de 2 threads. O semáforo do `LLMClient` continua limitando as chamadas ao modelo.

Na subida, o que ficou "rodando" de uma API que caiu vira `falhou` com `motivo = "reinicio"`. Esse caso não conta como falha da automação. `AUTOMACOES_LIGADAS=false` desliga só a agenda: as rotas e o "rodar agora" seguem funcionando. Mantenha um único processo do uvicorn.

## Uma execução

`executar_automacao` (`app/automacoes.py`) abre uma conversa com `origem = "automacao"`, título "<nome> · dd/mm HH:MM" e a instrução como mensagem da pessoa. O prompt de sistema ganha um trecho fixo (`AVISO_DE_AUTOMACAO`): a execução é agendada, ninguém está olhando, escrita só como prévia e, sem nada a relatar, a resposta começa com "SEM NOVIDADES". O motor do agente não muda. A situação da execução sai assim:

- prévia pendente ou pergunta do agente: `aguardando_voce`;
- resposta que começa com "SEM NOVIDADES": `sem_novidades`;
- outra resposta final: `concluida`;
- turno que bateu no limite (passos, repetição, tempo ou modelo fora do ar): `falhou`, com o motivo do turno. O limite de passos da automação é `AUTOMACOES_MAX_PASSOS` (o mesmo do chat, 50 por padrão e também o teto, passado ao motor em `contexto["max_passos"]`); o chat não passa nada e segue em `MAX_PASSOS` (50; a KAN-38 previa 10). Com 10, uma rodada real com o Qwen parou em `max_passos`;
- dono sem acesso: `negada`;
- erro inesperado: `falhou` com `motivo = "erro_interno"`. Diretório de funcionários fora do ar (`diretorio_indisponivel`) e uso do modelo que não pôde ser gravado (`registro_de_uso`) também são falhas.

A cada `falhou` soma uma falha seguida, e as outras situações zeram a conta. Com 3 falhas seguidas a automação é pausada (`motivo_pausa = "falhas_seguidas"`) e o alerta aparece na tela. Reativar zera as falhas e recalcula a próxima execução.

"Rodar agora" (`POST /automacoes/{id}/rodar`) cria a execução com `origem = "manual"`, responde 202 e funciona também com a automação pausada. Com uma rodada dela ainda em andamento, responde 409.

## Pendências e prévias sem prazo

As execuções seguem rodando mesmo com pendência aberta. `GET /automacoes/pendencias` lista, da mais antiga para a mais nova, o que espera o dono (`pergunta` ou `confirmacao`). Quando a pessoa responde pela conversa, `atualizar_execucao_da_conversa` recalcula a situação: segue `aguardando_voce` se há nova pergunta ou prévia na fila, senão vira `concluida`. Numa conversa automática com prévia esperando, `POST /conversas/{id}/mensagens` responde 409 até a pessoa decidir o cartão.

A prévia montada por uma automação não expira (`expira_em` sai `null` e a tela mostra "Sem prazo para decidir"), tem limite próprio de 50 por pessoa e é guardada na tabela `confirmacoes_pendentes`, cifrada com a `CHAVE_CREDENCIAIS`, para sobreviver a um reinício (`app/confirmacoes_banco.py`). Sem a chave ela fica só em memória e some se a API reiniciar. Nesse caso a execução fecha como `concluida` com `motivo = "previa_perdida"` na próxima leitura das pendências. A linha sai do banco quando a prévia é confirmada, cancelada ou descartada. A prévia do chat continua só em memória e vale 15 minutos.

A prévia é descartada quando a automação é apagada ou quando o dono perde o acesso. O cartão passa a "cancelada" e o conteúdo é apagado.

## Envio do resultado

`automacoes.envio` guarda para onde o resultado vai: a lista de destinos fixados pelo dono (até 10; cada um com a ferramenta `enviar_email`, `enviar_mensagem_slack` ou `enviar_aviso_telegram`, sem repetir destino, e pode haver mais de um da mesma ferramenta) e o modo. O endereço de e-mail fica só no banco, e a API devolve `p***@dominio`. O modelo recebe, no prompt de sistema, a instrução de usar a ferramenta com o marcador `DESTINATARIO_DA_AUTOMACAO` no lugar do endereço (com mais de um e-mail fixado, um marcador numerado para cada: `destinatario-da-automacao-1@automacao.example`, `-2@`...); `montar` troca pelo endereço fixado e esconde o campo da prévia que o modelo veria. Qualquer outro destino que o modelo tente usar é recusado. Sai sozinha no máximo uma mensagem por destino fixado em cada execução; o resto fica na fila, e a auditoria grava um evento antes de cada envio.

Dois modos. Na fila (padrão), a prévia fica na caixa "Aguardando você", com o cartão inteiro ali e o contador laranja na barra lateral; o dono confere e clica em Enviar. Sozinho, depois do turno `enviar_sozinhas` confirma em nome do dono a prévia que a própria execução gerou, se passar em todas as travas:

- só a execução da agenda envia; "Rodar agora" sempre deixa na fila, porque é quando a pessoa está olhando e quer ver o que sairia;
- o destino da prévia é exatamente o fixado, e cada ferramenta envia no máximo uma mensagem por execução;
- texto com dado mascarado (no e-mail, também código de lojista) fica na fila;
- se o agente leu conteúdo de terceiros desde o início da execução (`leitura_de_terceiros.leu_desde`), o envio fica na fila, a menos que o dono tenha marcado `liberar_texto_de_terceiros` nessa automação;
- os limites de envio por pessoa (5 e-mails em 10 minutos, 20 por dia) continuam valendo;
- a auditoria grava `AUTOMACAO_ENVIO_SOZINHO` antes de cada envio. Se a gravação falhar, a mensagem não sai.

O texto que o agente escreve na conversa ganha, no fim, uma nota da plataforma dizendo o que saiu sozinho e o que ficou na fila. Os logs levam só ids.

## Execução única (`uma_vez`)

Uma automação que roda uma vez, no dia (`data_unica`, em Brasília) e na hora marcados, e se encerra. A criação e a ativação exigem o horário pelo menos 1 minuto à frente (`agenda.ANTECEDENCIA_MINIMA`); pausada, a automação pode guardar um horário vencido.

- O agendador reserva a execução única e já a encerra na mesma atualização condicional: `ativa = false`, `motivo_pausa = "concluida"`. Assim uma segunda instância ou um segundo ciclo nunca a roda duas vezes, e ela não conta como falha nem pausa.
- Se a API estava fora do ar no horário, ela ainda roda até 24 horas depois (`ATRASO_QUE_AINDA_RODA`). Passando disso, a reserva a encerra como `"perdida"`, grava `AUTOMACAO_PAUSADA_PERDIDA` e não abre execução. Não há aviso novo: a pessoa vê o selo "Concluída" ou "Não rodou" e o histórico.
- "Rodar agora" em uma automação única é um teste: não a conclui.
- Para rodar de novo, a pessoa edita a data (a tela mostra "Agendar de novo"); reativar sem uma data à frente é recusado com a mensagem do horário.
- A frase da pessoa e o campo `quando` da ferramenta viram execução única quando trazem uma data ou um prazo ("amanhã às 9h", "daqui a 2 horas", "dia 15/12 às 8h", "próxima segunda às 10h") e nenhum pedido de repetição. Numa frase solta, "hoje", "amanhã" e "dia 15" só contam com horário, porque também podem ser o assunto do pedido ("chamados de hoje"); no campo `quando`, que só fala de tempo, basta a palavra. Sem horário, 09:00 com dedução. "Daqui a N horas ou minutos" vira o minuto seguinte à soma, pela hora de Brasília.

## Criar pelo chat

A pessoa pode pedir a automação conversando: a ferramenta `criar_automacao` (área `plataforma`) existe em todo agente que a pessoa usa, sem constar na lista salva dele (`FERRAMENTAS_DA_PLATAFORMA_NO_CHAT` em `app/orquestrador.py`). Ela é escrita em duas fases: o agente monta a prévia (Nome, Agente, Quando, O que faz e, se deduziu a agenda, Deduzi) e só a confirmação cria a automação. O agente da automação é o da conversa.

- A ferramenta e a rota `POST /automacoes` chamam o mesmo serviço, `automacoes.criar_automacao`: as mesmas validações, o limite de 10 ativas e a conferência de que a pessoa executa o agente. A ferramenta chega ao back-end pelo ponto de encaixe `ferramentas/automacoes_da_plataforma.py`, ligado por `app/automacoes_do_chat.py` no `lifespan`; sem ele ela responde `integracao_indisponivel`.
- Dado pessoal no pedido, na frase da agenda ou no nome é recusado com mensagem fixa, antes de montar a prévia.
- `POST /conversas/{id}/confirmacoes/{cid}` devolve `automacao_id` (o id da criada, `null` em qualquer outra ação ou ao cancelar). O id fica na mensagem de resultado (`mensagens.automacao_id`), e `GET /conversas/{id}` o traz em cada mensagem (`null` onde não há). Apagar a automação zera o campo.
- Uma execução automática nunca recebe `criar_automacao` (`catalogo.NAO_RODAM_EM_AUTOMACAO`): sai da lista na rodada e também quando a pessoa responde pelo chat uma conversa automática.
- `criada_por` guarda `"tela"` ou `"chat"` e a lista de automações a devolve.

## Sugestões

`GET /automacoes/sugestoes` (`app/sugestoes_automacao.py`, declarada antes de `/automacoes/{id}`) devolve de 3 a 6 pedidos recorrentes da área do cargo, prontos para criar: `id`, `titulo`, `descricao`, `nome`, `instrucao`, `frequencia`, `dias_semana`, `hora`, `agente_id` e `agente_nome`. São modelos fixos, tirados do DOC-MOCK §9 e dos casos do mock, sem dado pessoal (os lojistas são códigos de exemplo, e a descrição diz para trocá-los). Um modelo só aparece se o cargo alcança todas as ferramentas que o pedido usa, e o agente é um que a pessoa executa e que tem essas ferramentas, escolhido como em `/interpretar`; sem um que combine, o agente geral. Perfis sem ferramentas recebem 403.

## Sem custo nem retorno

A automação não calcula custo, projeção mensal nem retorno em horas: o campo `minutos_economizados` saiu do banco e da API. O custo simulado por execução continua no `uso_modelo`, que é do Monitoramento.

## Criação a partir de uma frase

`POST /automacoes/interpretar` (`app/interpretar_automacao.py`) devolve a sugestão, o texto "Entendi assim: ...", as deduções e a confiança. A agenda sai sempre de regras: "todo dia", "dias úteis", "de segunda a sexta", nomes de dias, horas ("9h", "9:30", "8h da manhã"). O que a frase não diz vira dedução (sem horário, 09:00; sem frequência, dias úteis), e duas deduções ou mais deixam a confiança baixa. O agente é o que tem mais palavras em comum com a frase, entre os que a pessoa executa. Empate ou nenhum: o agente geral, com dedução. Com o modelo real (`LLM_MODO` diferente de `mock`), uma chamada de até 60 s reescreve o nome e a instrução, e o uso fica em `uso_modelo` com `conversa_id = "interpretar"`. Se o modelo falhar ou devolver algo sem JSON válido ou com dado pessoal, o nome e a instrução vêm da frase sem a parte da agenda.

## Auditoria e tabelas

O ciclo de vida vai para a tabela `auditoria`, só com ids: `AUTOMACAO_CRIADA`, `AUTOMACAO_EDITADA`, `AUTOMACAO_ATIVADA`, `AUTOMACAO_PAUSADA_MANUAL`, `AUTOMACAO_PAUSADA_FALHAS_SEGUIDAS`, `AUTOMACAO_PAUSADA_SEM_ACESSO`, `AUTOMACAO_PAUSADA_PERDIDA` (execução única que passou do prazo), `AUTOMACAO_APAGADA` e `AUTOMACAO_EXECUTADA` (com o `execucao_id`).

Tabelas novas, criadas pelo `create_all`: `automacoes` (com `criada_por` e `data_unica`), `automacao_execucoes` e `confirmacoes_pendentes`. As colunas `origem` e `automacao_id` de `conversas` e a coluna `automacao_id` de `mensagens` são novas numa tabela existente. Sem Alembic, quem já tem banco apaga o banco e roda o seed de novo.

## Pontos de atenção

- Texto de terceiros dentro de uma execução sem ninguém olhando (um nome fantasia ou uma mensagem de chamado pode trazer instrução, cenário 7). A defesa é a de sempre: dado de terceiros vem como dado, a máscara e só leitura ou prévia. Vale mais aqui porque ninguém vê o erro na hora.
- Muitas automações no mesmo horário competem com o chat pelo modelo. O pool tem 2 threads e o `LLMClient` limita cerca de 8 chamadas ao mesmo tempo.
- Quem responde uma pergunta numa conversa automática fala com o agente como no chat: nesses turnos a prévia vale 15 minutos, porque a pessoa está presente, e a lista de ferramentas só perde `criar_automacao`.
- A automação do sistema (pedidos de ferramenta ausente, uma vez por semana num card do Jira) continua só como marcador no código. Ela não tem pessoa dona e precisaria de tratamento à parte.
