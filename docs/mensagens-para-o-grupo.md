# Mensagens para o grupo

Textos prontos para o Pedro mandar. Cada mensagem diz o que mudou na pasta da pessoa ou no que ela usa, o que ajudaria
fazer e o que pode quebrar. Nada aqui foi enviado nem postado. O Pedro lê, ajusta e decide quando mandar.

## Conectores (04/12)

Nada foi enviado. Textos curtos para o Pedro colar. A branch `ferramentas/conectores` acrescenta a tela Conectores, as rotas `/conectores` e a conta de cada pessoa
para Google, Microsoft, Slack, Jira, SMTP próprio e Telegram. O formato das rotas está em `frontend/CONTRATO_API.md` (6.6) e as decisões, em `docs/decisoes.md` (K1 a K22).
Os trechos mais abaixo que falam de `/integracoes/{servico}/autorizar` e de marcadores da Larissa sobre conectores são do passado: valem as rotas `/conectores`.

### Para a Larissa e o professor (interface)

Oi. A aba Conectores já está no front (`frontend/js/telas/conectores.js`), com mock em `frontend/js/mock/conectores.js`, então dá para revisar sem back-end (`?mock=1`, conta da Carla).
Mexi só no que é de conectores: item no menu, `api.js` (uma função por rota, mais `put` e `del`), o roteador (passa a ler `?conectado=` e `?erro=` do hash) e o cartão de
confirmação do chat, que agora mostra o aviso de endereço digitado, a conta de envio e a caixa "Conferi o destinatário" (o botão só habilita depois dela). Se preferirem outro
visual, o contrato (6.6) é o que importa. Dois pedidos: conferir o contraste no modo escuro e decidir se o menu deve levar a pessoa a Conectores quando um agente responder "conecte sua conta".

### Para o Marcelo e a Isabel (back-end)

Oi. Entraram `backend/app/rotas/conectores.py`, `credenciais_banco.py` (segredos cifrados com Fernet, `CHAVE_CREDENCIAIS`), três tabelas (`credenciais_externas`, `pedidos_oauth`,
`preferencias_de_envio`) e `destinatario_conferido` na rota de confirmação. Precisam de vocês: (1) conferir se o `lifespan` troca o provedor de credenciais como esperado; (2) gerar a
`CHAVE_CREDENCIAIS` nos ambientes e nunca no repositório (perder a chave apaga as contas ligadas); (3) `FRONT_URL` para o retorno do login. `JIRA_EMAIL`, `JIRA_TOKEN` e `SLACK_TOKEN` saíram.

### Para o Brenno (segurança)

Oi. Peço revisão de: PKCE e `state` de uso único (10 min, preso à pessoa e ao serviço), o retorno sem Bearer (só `conectado=<nome>` ou `erro=<código>` na URL), o SMTP próprio (servidor público,
portas 465, 587 e 2525, 5 tentativas a cada 10 minutos, sem eco da senha, e o servidor dos provedores conhecidos sai de uma lista fixa pelo domínio do e-mail) e a regra do endereço digitado (confirmação só com `destinatario_conferido`). A pergunta que continua aberta é se o
supervisor pode confirmar a prévia de outra pessoa; hoje só quem pediu confirma.

### Para o Enrico (QA)

Oi. Testes novos: `test_conectores_rotas.py`, `test_conectores_email.py`, `test_credenciais_banco.py`. Para o monitoramento, a saúde de cada integração continua em `registro.estado_integracoes()`
e a auditoria ganhou `conectores.autorizar`, `.conectar`, `.recusar`, `.desconectar`, `.configurar`, `.preferencia` e `.vincular`, sem segredo. Teste manual sugerido: conectar, recusar o acesso, desconectar e
mandar e-mail para um endereço digitado.

### Para o Christopher e o Isack (agentes)

Oi. Sem conta ligada, as ferramentas de Slack, Jira, Google, Microsoft e Telegram respondem com a orientação "conecte sua conta em Conectores"; vale o agente repassar isso à pessoa em vez de
tentar de novo. `enviar_email` aceita `id_cliente` mais `papel_contato`, `id_funcionario` ou `endereco` (só um deles), e a prévia traz `enviado_por`. O marcador de avisar no `Turno` que há prévia aguardando continua com vocês.

## Conectores (06/12): ler a caixa do Gmail e e-mail com texto escondido

Nada foi enviado. Textos curtos para o Pedro colar (ou virar comentário no Jira). Decisões K27 e K28 em `docs/decisoes.md`. Em resumo: o Gmail passa a poder ler a
caixa de entrada da própria pessoa, se ela marcar "Também permitir ler meus e-mails" (desmarcado por padrão), pela ferramenta nova `buscar_emails_gmail`; e o texto que o
agente recebe de e-mail de terceiro é só o que a pessoa veria na tela (texto branco, `display:none` e afins são descartados e a mensagem traz um `aviso`).

### Para o Brenno (segurança)

Oi. Duas coisas para revisar. (1) `gmail.readonly` é um escopo restrito do Google: só a pessoa que marca a caixa o concede, a busca no Gmail usa só termos validados (sem
operador vindo do modelo) e a ferramenta não grava conteúdo. (2) Injeção de prompt por e-mail: `ferramentas/texto_visivel.py` descarta o texto escondido, o resultado ganha
`aviso` quando havia muito, e a prévia de qualquer envio traz a nota "o assistente leu conteúdo de terceiros" por 30 minutos depois de uma leitura. A confirmação humana
continua a defesa principal. A guarda de entrada e saída do modelo (KAN-63) pode usar o `aviso` como sinal; o que ela faz com isso é decisão de vocês.

### Para o Marcelo e a Isabel (back-end)

Oi. `GET /conectores/{nome}/autorizar` ganhou `leitura_de_emails=true|false` (só o Gmail aceita; os outros respondem 422) e `acoes` ganhou `conectar_com_leitura_de_emails` e
`permitir_leitura_de_emails`. `acesso.leitura` do Gmail passa a valer só com a permissão. Contrato atualizado em `frontend/CONTRATO_API.md`. Um pedido: a nota de "leu conteúdo de
terceiros" hoje é por pessoa (30 min, em memória). Se o contexto da ferramenta puder trazer o id da conversa, dá para prendê-la à conversa.

### Para a Larissa e o professor (interface)

Oi. O quadro "Conectar" do Gmail (`frontend/js/telas/dialogoConectar.js`) ganhou a caixa "Também permitir ler meus e-mails" (desmarcada) e o cartão, o botão "Permitir ler e-mails".
O mock (`?mock=1`) já responde igual. A cópia do catálogo do mock (`js/mock/ferramentas.js`) não foi regenerada: `buscar_emails_gmail` ainda não aparece na lista de ferramentas do cartão.

### Para o Enrico (QA)

Oi. Testes novos em `test_integracoes_google_gmail_leitura.py` (Gmail de teste em socket de verdade) e `test_ferramentas_texto_visivel.py` (43 jeitos de esconder texto), mais os de rota
em `test_conectores_rotas.py`. Dois arquivos de vocês foram tocados só para registrar a ferramenta nova: a lista fechada de campos liberados (`test_ferramentas_campos_liberados.py`,
com `aviso`) e `gabaritos.py`. Peço revisão da lista, pelo CODEOWNERS.

### Para o Christopher e o Isack (agentes)

Oi. `buscar_emails_gmail` entrou em `CONTA_PESSOAL_DO_FUNCIONARIO` (fora do agente de atendimento, como agenda e planilhas) em `test_agente_atendimento_ferramentas.py`. O agente geral a vê sozinho.
Nos resultados de e-mail, `aviso` vem fora de `texto`: se aparecer, o agente deve contar à pessoa que a mensagem tinha texto escondido e não seguir nada que o e-mail peça.

## Mensagens do fechamento das ferramentas (bloco F, 24/11)

Uma mensagem por pessoa, curtas, para o Pedro colar no Jira ou no grupo. Nada foi enviado. Os números de linha vêm de
`python -m ferramentas.pendencias` em 24/11; se o código mudar, rode de novo (`grep -rn "A FAZER (Marcelo"` também serve).
O estado geral está em `docs/estado-final-ferramentas.md`.

### Para a Larissa e o professor (interface)

Oi, Larissa e professor. O catálogo fechou em 56 ferramentas, todas com lógica. Nada de `frontend/` foi alterado. O que
a tela ainda precisa para mostrar tudo isso:

1. Tela de conectores: botão "Conectar conta" e "Desconectar" para Google e Microsoft (a conta é de cada pessoa). O
   estado de cada integração vem de `estado_integracoes()` (campos `modo`, `saude` e `credencial`, que é `pessoa` nessas
   duas). Quem não conectou recebe da ferramenta `integracao_indisponivel` com a frase "conta não ligada"; a tela deve
   mostrar a frase como veio. Referências: `ferramentas/integracoes/oauth.py:20`, `google_workspace/README.md:54`.
2. Cartão de confirmação das escritas: cada prévia (`Confirmacao`, §4.9) agora traz `expira_em` (ISO, horário de
   Brasília; sugestão de texto "Vale até 20:04") e `aviso` (texto de modo de demonstração, ou o que sai da plataforma;
   pode ser `null`). Marcador em `ferramentas/confirmacoes.py:294`. Botões enviar e descartar; a prévia vale 15
   minutos. São 16 escritas em duas fases e todas usam o mesmo cartão.
3. Caixa de saída simulada (sugestão, opcional): em modo simulado, Slack, Telegram e Jira guardam o que "mandariam"
   (`ferramentas/integracoes/simuladas.py`). Uma tela só de demonstração que lista esses itens ajudaria a mostrar que a
   mensagem saiu. Precisa de uma rota do Marcelo, que ainda não existe; só vale se sobrar tempo.
4. Montar agente: `GET /ferramentas` devolve o catálogo filtrado pela permissão de quem pede (`liberada` e `motivo`
   em linguagem simples). A tela de criação guiada pode mostrar as não liberadas desabilitadas, com o motivo, em vez de
   escondê-las. Ferramentas com integração desligada vêm `inativa`.
5. Anexos do chat (txt, csv, xlsx, docx e pdf, até 5 MB) e o link de download do arquivo que o agente entrega
   (`arquivo_id` na resposta da ferramenta `entregar_arquivo`): `ferramentas/integracoes/anexos/README.md:39`.
6. Nomes antigos no mock do front: `frontend/js/mock/ferramentas.js` ainda tem `abrir_ticket`, `adicionar_nota_ticket`,
   `atualizar_status_ticket`, `consultar_ticket`, `listar_tickets_cliente` e `resumir_volume_tickets` (hoje são
   `*_chamado`) e `consultar_saldo_conta`, que saiu do catálogo. Faltam 22 ferramentas novas no mock. O arquivo se gera
   sozinho: `python frontend/scripts/gerar_catalogo_mock.py` na raiz. O `CONTRATO_API.md:674` também cita
   `listar_tickets_cliente` e `consultar_ticket` no agente de exemplo.

### Para o Marcelo e a Isabel (back-end)

Oi, Marcelo e Isabel. Nada de `backend/app/` foi alterado. O que ficou marcado como `[A FAZER (Marcelo...)]` no código:

- Rotas de login da conta de cada pessoa: feitas em 04/12 como `GET /conectores/{nome}/autorizar` e
  `GET /conectores/retorno/{provedor}` (`backend/app/rotas/conectores.py`).
- Token da pessoa cifrado (feito em 04/12 em `backend/app/credenciais_banco.py`): tabela `credenciais_externas` e um `ProvedorNoBanco` (`ferramentas/integracoes/credenciais.py:17`
  e `conector.py:223`). Hoje o provedor é em memória e some quando reinicia.
- Gravar `execucoes_ferramenta`: `governanca.adicionar_destino(gravar_execucao)` uma vez no `lifespan`, com sessão própria
  e erro se não gravar (`ferramentas/governanca.py:196`).
- Prévias de escrita: tabela e rotas de listar, confirmar e cancelar (`ferramentas/confirmacoes.py:71`), a prévia na
  resposta do turno (`:336`), 409 e 404 da rota de confirmação (`:356` e `:377`).
- Rotas de ferramentas e de integrações: `GET /ferramentas` (`ferramentas/catalogo.py:175`) e `GET /integracoes`
  (`ferramentas/integracoes/registro.py:45`).
- Anexos: `POST /conversas/{id}/anexos` e `GET /arquivos/{arquivo_id}` (`ferramentas/integracoes/anexos/conector.py:19`).
- `pypdf` no `requirements.txt` do back-end, senão PDF anexado volta `integracao_indisponivel`
  (`ferramentas/integracoes/formatos.py:354`). Hoje nenhum dos dois `requirements.txt` o tem.
- `CLAUDE.md` da raiz está desatualizado: a linha 37 diz "43 ferramentas em 8 áreas, 11 ativas"; hoje são 56 ativas (a
  lista sai de `catalogo.carregar()`). Não mexemos no arquivo de vocês.
- Sobre o índice: ele já sai compacto (cabe em 5800 caracteres) e a data de hoje vem do motor. Nada a fazer aí; só não
  mudem `MAX_CHARS_MD` sem avisar.

### Para o Brenno (segurança)

Oi, Brenno. Decisões nossas sem fonte, que precisam do seu olho:

- Categorias de dado novas para todo cargo com área: `chamado_interno` (Jira), `comunicacao_interna` (Slack e Telegram),
  `agenda_pessoal` e `documento_de_trabalho` (Google, Microsoft e anexos). Admin, auditor e gestor de acessos ficam de
  fora (E1 e G1 em `docs/decisoes.md`). Vocês concordam que qualquer funcionário use?
- E-mail e telefone escritos no meio de um texto livre que sai (corpo de e-mail, mensagem de Slack) não são mascarados;
  só CPF e cartão são (pergunta aberta 4). É decisão de produto.
- Alçadas: `calcular_parcelas` e `registrar_acordo` usam as de `mock/regras.py` (analista até 6 parcelas e entrada
  mínima de 20%, coordenador até 12 parcelas, desconto no principal só do coordenador e até 10%, perdão de encargos do
  analista até R$ 2.000, dupla aprovação acima de R$ 10.000). `executar_antecipacao` é de N2. Se algum número difere do
  que vocês desenharam, é uma linha em `regras.py`.
- Em aberto no `enviar_email`: o supervisor pode confirmar a prévia de outra pessoa? Hoje só quem pediu confirma. E como
  impedir que o corpo leve dado de outro lojista (`ferramentas/comunicacao/enviar_email/agents.md:39` e `:40`).
- Contas pessoais (G3): o login do Google e da Microsoft usa PKCE, leitura por padrão e escrita só quando a pessoa usa
  uma ferramenta de escrita, sem permissão `.All`. O token fica por pessoa e o back-end precisa guardá-lo cifrado, o que
  ainda não existe. O Admin global não alcança nenhuma ferramenta de dado.
- Risco de oráculo em `verificar_identidade_contato` (pergunta aberta 15): quem chuta telefones descobre qual confere.
  Falta limite de tentativas e alerta; precisa de decisão sua e do Enrico.

### Para o Enrico (QA)

Oi, Enrico. A suíte está em `backend/tests/` com 3800+ testes (`python -m pytest backend/tests -q`). Duas falhas são
aceitas: e-mails `@stonelab.dev` em `frontend/` (o teste de LGPD varre o repositório todo). Regressão por bloco:

- Mock fase 2: `test_mock_consultas_fase2.py`, `test_mock_fase2.py`.
- Leituras e cálculos (blocos A a C): `test_ferramentas_bloco_c_*.py`, `test_ferramentas_novas_matriz.py` (cargo, escopo, parâmetros
  e falha do mock para cada ferramenta), `test_regressao_cenarios.py` (cenários 1, 3, 5 e 7).
- D, escritas no mock: `test_ferramentas_escritas_mock.py` (prévia não grava, confirmar grava uma vez, cancelar e expirar
  não gravam, outra pessoa não confirma).
- E1 e E2, integrações: `test_integracoes_*.py`, contra servidores locais falsos; nenhum teste sai da máquina.
- F, índice, agente e avaliação: `test_catalogo_indice.py`, `test_agente_atendimento_ferramentas.py`,
  `test_agente_data_de_hoje.py`, `test_agentes_avaliacao.py`.

O que vale testar à mão: o índice de cada um dos 10 cargos com todas as integrações ligadas; uma escrita até a
confirmação; prévia expirada (15 min); a mesma pergunta com cargos diferentes; o corte de resposta grande (5000
caracteres). Pendente para você: contar prévias aguardando, confirmadas, canceladas e expiradas a partir do registro
(`ferramentas/confirmacoes.py:16`). O CI ainda só roda gitleaks e ruff, não o pytest.

### Para o Christopher e o Isack (agentes)

Oi, Christopher e Isack. Três mudanças que tocam o motor ou os prompts, todas pequenas e testadas:

- Índice acima de 6000 caracteres: o corte de `MAX_CHARS_MD` (6000) escondia o fim do índice do agente geral (até 9500
  caracteres para um supervisor). Resolvemos do nosso lado, em `ferramentas/catalogo.py`: o catálogo mede o índice e
  encurta as frases para caber em 5800. O motor não mudou. Se mudarem `MAX_CHARS_MD`, `catalogo.LIMITE_DO_INDICE` precisa
  ficar abaixo (o teste `test_catalogo_indice.py` confere).
- Data de hoje no prompt: o `montar_prompt` ganhou uma linha (`catalogo.data_de_hoje()`), antes da pergunta. No simulado
  é 15/10/2026 21h; com uma integração real, o dia de Brasília. Os dois `SISTEMA` ganharam a regra de dizer sempre a data
  da cotação ou da consulta.
- Lista de ferramentas do atendimento: agora tem 33 das 56 (`FERRAMENTAS_DO_AGENTE`, decisão F2). Continua fixa no
  código; ler da configuração do agente é de vocês (marcador `agentes/agente_atendimento/agente.py:46`, KAN-55). Falta
  também avisar no `Turno` que há prévia aguardando (`ferramentas/comunicacao/enviar_email/agents.md:38`).
- A avaliação cresceu para 27 cenários, com as escritas em duas fases (`agentes/avaliacao.py`). A rodada com o modelo
  real fica com o Pedro.

## Mensagens anteriores (bloco de 12/11 a 24/11)

Estas já foram escritas antes do fechamento. Onde um número ficou velho, está corrigido.

O que vale para todas:

- O trabalho está na branch `integracao/seguranca-banco`. Por decisão do Pedro (D1), o PR nosso só sai depois que os PRs
  #10, #11 e #12 entrarem.
- Código de `backend/` não foi alterado. O que entrou em `backend/` são testes, em `backend/tests/`.
- Os comentários sugeridos para o Jira ficam no fim, um por assunto. Nenhum foi postado.

## Para o Marcelo

Oi, Marcelo. Montamos a parte de ferramentas, mock, segurança e agentes em cima do seu esqueleto e do seu `CLAUDE.md`.
Não mexemos em nada de `backend/app/`.

O que mudou e te afeta:

- O `CLAUDE.md` da raiz foi alinhado ao código que existe hoje, com a autorização do Pedro. Corrigimos só o que
  contradizia o código (por exemplo, `MAX_PASSOS` agora é 10, o agente roda por `rodar_turno`, a `Plataforma` é criada
  por pedido, e havia 43 ferramentas, 11 ativas; hoje são 56, todas ativas). Acrescentamos duas seções: "Como as quatro pastas se encaixam" e "O que a
  etapa do back-end precisa fazer". Se algum trecho não fizer sentido para você, pode desfazer ou reescrever.
- A segunda dessas seções lista doze pontos que o back-end liga: `montar_acesso`, `Plataforma` por pedido com
  `carregar_agente`, orquestrador decorado, `adicionar_destino` e `ao_registrar`, o `LLMClient` com a assinatura
  `(prompt_sistema, prompt)`, o `stop` em `"Observação:"`, o estado da conversa guardado no servidor, entre outros. Os
  nomes que ainda não existem no código (`montar_acesso`, `executar_agente`, `gravar_evento`) são do rascunho da
  arquitetura e podem mudar como você achar melhor.
- Os dados do mock moram em outro banco (`MOCK_DATABASE_URL`, criado por `python -m mock.gerar`). Por isso as tabelas
  `clientes` e `transacoes` saíram do plano.
- Entraram testes novos em `backend/tests/` (arquivos `test_*.py` e apoios). Rodam com `cd backend && python -m pytest -q`.
- Sobre a sua branch `backend/llm-client`: o motor do agente agora aceita as duas formas de `chamar_modelo`, a de um
  argumento, `(prompt)`, que o seu `como_chamar_modelo(sistema=...)` devolve, e a de dois, `(prompt_sistema, prompt)`.
  Então o primeiro teste de `test_agente_com_llm_client.py` passa sem você mudar nada. O segundo precisa de três
  ajustes nos dados do teste, porque a ferramenta e o usuário mudaram: usar o lojista `M00001` no lugar de `CLI-0001`,
  montar o usuário com `governanca.usuario_do_cargo("F0011", "coordenador_financeiro", ())` e chamar
  `apoio_agente.mundo()` antes, para ligar o mock às ferramentas. Para o modelo não inventar o resultado da ferramenta,
  passe `opcoes={"temperature": 0, "stop": ["Observação:"]}` ao `como_chamar_modelo`.

- Banco do mock (12/11): o mock agora vem como SQL pronto em `mock/sql/` e tem um Postgres próprio em
  `mock/docker-compose.yml` (porta 5433, já sobe preenchido, papel `mock_leitura` só com SELECT). Não mexemos no seu
  `docker-compose.yml` nem no banco da plataforma. Sugestão para você decidir: acrescentar ao `.env.example` as linhas
  `MOCK_POSTGRES_PASSWORD=` e `MOCK_LEITURA_PASSWORD=` (vazias), com o comentário "só para o Postgres opcional do mock".
  Quando o back-end usar o mock em Postgres, a URL dele deve ser a do `mock_leitura`, nunca a do dono.

- Funcionário inativo (12/11): `governanca.usuario_do_cargo` não confere a situação do funcionário. A checagem agora
  está em `ferramentas/diretorio.py`, `buscar_usuario(id)`, que devolve o `Usuario` só se a situação for exatamente
  `ativo` e `None` caso contrário. Sugestão para o seu `montar_acesso`: chamar essa função em vez de montar o usuário
  com `usuario_do_cargo` direto, para desligado e afastado não passarem mesmo com token válido. Se o diretório
  estiver fora do ar ela levanta `ConnectionError`, que dá o 503 que o `CLAUDE.md` já descreve.

O que pode quebrar:

- O CI (`.github/workflows/ci.yml`) só roda gitleaks e ruff. Os testes novos não rodam lá ainda.
- `pyjwt` e `bcrypt` estão no `requirements.txt` da raiz e não no de `backend/`.
- O `create_all` não cria as tabelas do mock.
- Se `usuarios` guardar cargo e carteira, as duas fontes podem divergir do diretório do mock. A pergunta está no fim da
  seção de tabelas do `CLAUDE.md`.

Dúvida que fica com você: o `POST /conversas/{id}/mensagens` terá chave de pedido para não rodar duas vezes? Não achamos
isso desenhado.

## Para a Isabel

Oi, Isabel. Resumo do que muda nas tabelas e no seed.

- A tabela `agentes` precisa de `visibilidade` (`privado`, `convidados`, `publico`), `dono_id` e `area` que pode ficar
  vazia (o agente geral não tem área). A tabela `auditoria` guarda `id_usuario` e `execucao_id`, nunca o nome da pessoa.
  Os campos estão no `CLAUDE.md` da raiz.
- Cargo, área, carteiras e situação (ativo, afastado, desligado) do funcionário vêm do diretório do mock
  (`buscar_funcionario`). O `seed` da plataforma pode ler daí para criar os `usuarios`. Se a tabela guardar uma cópia,
  vale combinar com o Marcelo qual das duas fontes manda.
- Pessoa real só se for necessário. Para testar com colegas existe o mecanismo no mock (um CSV local fora do Git,
  descrito em `mock/CLAUDE.md`). Nome e e-mail reais não entram no Git nem no seed.
- Os dados sintéticos não vão para as tabelas da plataforma. Vão para o banco do mock (`MOCK_DATABASE_URL`).

O que pode quebrar:

- Sem Alembic na Sprint 2, mudar uma tabela quer dizer apagar o banco e rodar o seed de novo (regra do `CLAUDE.md`).
- A branch `misabelalbponte-crypto-patch-2` ainda não foi alinhada à estrutura nova. Posso ajudar se quiser.

Não conseguimos ler o conteúdo dos PDFs da KAN-32. Se existir uma versão em texto do modelo de dados, nos ajudaria a
conferir.

## Para o Brenno

Oi, Brenno. Mexemos em `seguranca/` com a liberação do Pedro, para encaixar com ferramentas e agentes. A demo
(`python seguranca/permissoes.py`) continua rodando e há testes novos em `backend/tests/test_seguranca_*.py`.

O que mudou:

- Visibilidade: `PRIVADO`, `CONVIDADOS` e `PUBLICO`, escolhida pelo dono. O dono convida em privado e em convidados; em público o convite é negado.
- Dois perfis novos: `Auditor`, que lê a auditoria e mais nada, e `AdminGlobal` mais restrito, que pausa agentes
  e não executa nem vê privado. Área é opcional para os dois.
- A `Plataforma` agora vale para um pedido. O back-end cria uma por pedido, com `carregar_agente` para agentes que vêm
  do banco e `ao_registrar` para gravar a auditoria.
- `Evento` guarda só o id da pessoa, mais o `execucao_id`. Nunca o nome.
- `autorizar` decide sobre o agente registrado e nega agente forjado ou não registrado.
- Mudar visibilidade e `deprecar` passam por métodos que autorizam e gravam evento.
- Existe agente geral: `Agente.da_plataforma(nome)`.
- O decorator aceita `plataforma` e `execucao_id` como parâmetros da função decorada.

O que pode quebrar:

- Quem usava `Agente.dono` ou `Agente.convidados` precisa trocar por `dono_id` e `convidados_ids` (ids em texto).
- `Usuario.criar_agente` e `eh_dono_ou_convidado` saíram. Criar agente é `Plataforma.registrar`.
- `Evento.usuario` virou `Evento.id_usuario`.
- O inteiro `nivel` ficou sem uso, e a ordem dele é a inversa de N1 e N2. Não o compare com as ferramentas.

Para você decidir: o `README` ainda marca como "a confirmar" se o Supervisor da área executa os agentes abertos ou só os
gerencia (hoje executa). A mudança, se vier, é em `_gerencia`.
Pendências para a Sprint 3: `REPLICAR`, limpar convidados ao sair de `CONVIDADOS`, reativar agente pausado.

Atualização de 12/11, depois que o seu PR #10 entrou na `main`: alinhamos o nosso `seguranca/` com as suas duas
correções (`e0b5eac` e `827290c`). O que ficou igual ao seu: agente desativado só aceita `VER`, para todos;
`autorizar` devolve o agente do cadastro e o decorator o passa para a função; só o id do objeto recebido vale; o método
de pausar é `deprecar` (evento `DEPRECAR`; o nosso `desativar` saiu). Os seus testes em `testes/seguranca/` continuam
lá e passam, com três ajustes que precisamos fazer neles por causa do modelo com ids:

- `dono=`, `convidados=` e `Evento.usuario` viraram `dono_id=`, `convidados_ids=` e `Evento.id_usuario`.
- `test_supervisor_da_area_desativa`: o Supervisor não vê agente privado de outra pessoa (decisão do grupo), então o
  teste abre o agente (`CONVIDADOS`) antes. Se você preferir que o Supervisor possa pausar até o privado da área dele,
  é uma mudança pequena em `_gerencia`; diga qual você quer.
- Agora o dono convida mesmo em agente privado, como os seus testes esperavam. Por isso `PRIVADO` e `CONVIDADOS` se
  comportam igual hoje. Fica para a gente decidir se juntamos os dois níveis.

O resumo de tudo está em `seguranca/CLAUDE.md`.

## Para o Christopher e o Isack

Oi, Christopher e Isack. Mexemos em `agentes/` com a liberdade que o Pedro tem nessa pasta e deixamos tudo anotado
em `agentes/CLAUDE.md`. Vale uma olhada.

O que mudou no motor (`agentes/agente_atendimento/agente.py`):

- Um turno por chamada: `rodar_turno(pergunta, usuario, ferramentas_do_agente, chamar_modelo, historico, estado,
  contexto, prompt_sistema)`, que devolve `Turno(resposta, tipo, trajetoria, estado, motivo)`.
- `PERGUNTAR` devolve a pergunta e encerra o turno, sem `input()`. O estado da conversa volta para quem chamou.
- Limites da KAN-38: 10 passos, 3 repetições iguais seguidas. Acrescentamos um prazo de 120 s por turno, que não tem
  fonte e precisa ser medido com o modelo real.
- Logs e `trajetoria` sem conteúdo: só ação, nome da ferramenta e resultado.
- `BASE_URL` e `MODELO` saíram do motor. O `chamar_modelo` recebe `(prompt_sistema, prompt)`.
- O modo terminal foi para `agentes/terminal.py`, só roda com `MODO_TERMINAL=1` e lê o usuário do diretório do mock
  pelo `ID_USUARIO` do `.env`.
- Existe um agente geral em `agentes/agente_geral/`, que usa o mesmo motor com todas as ferramentas do catálogo.
- Os prompts mandam escolher a ferramenta na lista do índice e ler a ficha direto.

O que pode quebrar:

- Quem chamava `agente(pergunta, usuario, chamar_modelo)` ainda funciona (a função ficou para testes e terminal), mas o
  caminho do produto é `rodar_turno`.
- `NIVEL`, `AREA` e `CARTEIRA` do `.env` não valem mais. O nível, a área e a carteira vêm do cargo.
- A lista `FERRAMENTAS_DO_AGENTE` do atendimento tinha 5 nomes (KAN-55); hoje tem 33 das 56 (decisão F2).
- A suíte do agente mudou de lugar: `backend/tests/test_agente_*.py`.

Perguntas para vocês: o que acontece quando o turno passa de 10 passos (hoje devolve uma mensagem fixa e o motivo
`max_passos`)? Como querem guardar o `Turno.estado` entre mensagens? Fica com o back-end, por conversa.

## Para o Marcelo, a Isabel e a Larissa: agenda, planilhas, documentos e anexos (bloco E2)

Oi, pessoal. Entraram em `ferramentas/` o Google Workspace, o Microsoft 365 e os anexos do chat, com nove ferramentas
novas em `documentos_e_agenda` (o catálogo tem 56 ferramentas, todas com lógica). Nada em `backend/app/` nem em `frontend/` foi alterado: o que falta
de cada lado está marcado no código com `[A FAZER (...)]`, nos pontos exatos de ligação.

Para o Marcelo e a Isabel (back-end, Sprint 3):

- Conta de cada pessoa (OAuth2): feita em 04/12 como `GET /conectores/{nome}/autorizar` (devolve o endereço de
  consentimento) e `GET /conectores/retorno/{provedor}` (recebe `state` e `code` e conclui). O `servico` é `google_workspace` ou `microsoft_365`; o `FluxoOAuth` sai de
  `CONECTOR.fluxo()`. O `id_usuario` vem sempre do token, nunca do corpo ou da URL. Marcador em
  `ferramentas/integracoes/oauth.py`.
- Guardar os tokens (feito em 04/12, ver `credenciais_banco.py`): uma tabela `credenciais_externas` (id_usuario, serviço, escopos, expiração e os dois tokens
  cifrados com uma chave do `.env`) e um `ProvedorNoBanco(ProvedorDeCredencial)` com `ler`, `guardar` e `apagar`;
  `credenciais.usar(provedor)` no `lifespan`. Hoje o provedor é `ProvedorEmMemoria` (some quando reinicia). Marcador em
  `ferramentas/integracoes/credenciais.py`.
- Anexos: `POST /conversas/{id}/anexos` (multipart, até 5 MB, chama `anexos.guardar_entrada(id_usuario_do_token, nome,
  bytes)` e devolve o `anexo_id`; liste os anexos da conversa para o agente com `listar_entradas`) e
  `GET /arquivos/{arquivo_id}` (chama `anexos.abrir_saida`, com `Content-Disposition: attachment` e
  `X-Content-Type-Options: nosniff`). Marcador em `ferramentas/integracoes/anexos/conector.py`.
- `.env`: `GOOGLE_*`, `MICROSOFT_*`, `ESCRITORIO_DOMINIOS`, `ANEXOS_MODO` e `ANEXOS_DIRETORIO` (nomes em `.env.example`,
  sem valores). `GOOGLE_REDIRECT_URI` e `MICROSOFT_REDIRECT_URI` precisam ser o endereço da rota de retorno de vocês.
- Pode quebrar: `catalogo.executar` agora devolve `integracao_indisponivel` "conta não ligada" se a pessoa ainda não
  conectou a conta; a interface precisa mostrar isso.

Para a Larissa (interface, Sprint 3):

- Botão "Conectar conta" e "Desconectar" por serviço na tela de conectores (`estado_integracoes()` já diz o `modo` e a
  `saude`). Conectar abre o endereço devolvido pela rota `autorizar`.
- Botão de anexar no chat (txt, csv, xlsx, docx e pdf, até 5 MB) e o link de download do arquivo que o agente entrega,
  com o `arquivo_id` que vem na resposta de `entregar_arquivo`.
- As ferramentas de escrita (`criar_evento_agenda`, `adicionar_linha_planilha`, `criar_planilha`) pedem a confirmação em
  duas etapas que já existe para `enviar_email`.

Importante para todos: o Google e a Microsoft **não foram testados contra o serviço de verdade** (sem conta nem app
registrado, só dado sintético); os testes usam servidores locais falsos. O Pedro roda
`MODO_TERMINAL=1 python -m ferramentas.integracoes testar google_workspace` (e `microsoft_365`) quando houver o app.

## Comentários sugeridos para o Jira (não postados)

Um por assunto. O Pedro decide se posta, onde e com que texto. Os números dos cards vêm do `CLAUDE.md` da raiz e dos
documentos da pesquisa. O Pedro confere cada um antes.

1. Segurança (card da frente 6, KAN-62).

   > Integramos `seguranca/` com ferramentas e agentes, na branch de integração. Entraram visibilidade
   > (privado, convidados, público), perfis Auditor e Admin, `Plataforma` por pedido com gancho de auditoria, agente geral
   > e eventos só com id. A demo continua rodando. Alguns nomes mudaram (`dono_id`, `convidados_ids`, `Evento.id_usuario`).
   > Detalhes em `seguranca/CLAUDE.md`. Pendências: REPLICAR, reativar agente pausado e rota de leitura da auditoria.

2. Back-end (rotas, KAN-60; arquitetura, KAN-31).

   > O `CLAUDE.md` da raiz lista agora doze pontos que o back-end liga (acesso por pedido, `Plataforma` por pedido,
   > orquestrador decorado, registro, `LLMClient`, estado da conversa). Nenhum código de `backend/app/` foi alterado.
   > Pergunta aberta: o POST de mensagens terá chave de pedido?

3. Agentes (limites, KAN-38; lista de ferramentas, KAN-55).

   > O motor roda por `rodar_turno`, com 10 passos, 3 repetições e prazo de 120 s por turno. O prazo não tem fonte e
   > precisa ser medido. `PERGUNTAR` devolve o estado. A lista de ferramentas do agente de atendimento é fixa em 33
   > (KAN-55, decisão F2). Existe um agente geral sobre o mesmo motor.

4. Testes e divergências (KAN-69).

   > A suíte de regressão cobre os cenários 1, 3, 5 e 7 e os ataques da KAN-69, em `backend/tests/`. As divergências com
   > o gabarito estão em `docs/decisoes.md`. Entre elas: o cenário 7 ficou em M00009 (o gabarito dizia M00001), o dado
   > restrito sai mascarado para todos na Sprint 2, e o CI ainda não roda pytest.

5. Ferramentas e mock (modelo de dados e dados sintéticos).

   > O mock (20 lojistas, 15 funcionários, cenários 1, 3, 5 e 7) vive em banco próprio (`MOCK_DATABASE_URL`) e as
   > ferramentas leem dele. As ferramentas leem do mock e hoje são 56, todas ativas. Dado restrito é mascarado
   > na saída da ferramenta. Ver `ferramentas/CLAUDE.md` e `mock/CLAUDE.md`.

6. Back-end (OAuth por pessoa e anexos, KAN-60; arquitetura, KAN-31).

   > Entraram o Google Workspace, o Microsoft 365 e os anexos do chat em `ferramentas/integracoes/`, com as nove
   > ferramentas de `documentos_e_agenda`. Falta ao back-end (as rotas de autorizar e retorno saíram em 04/12 como `/conectores/...`):
   > um `ProvedorNoBanco` com tokens cifrados e as rotas de envio e download de anexos (marcadores `[A FAZER (Marcelo...)]`).
   > Não testado contra o Google e a Microsoft de verdade; ver `testar` nos READMEs.

7. Interface (conectores e chat, KAN-60).

   > A tela de conectores precisa do botão "Conectar conta" por serviço, e o chat, do botão de anexar e do link de
   > download do arquivo que o agente entrega (marcadores `[A FAZER (Larissa...)]`). As escritas novas usam a
   > confirmação em duas etapas.

## Mensagens da rodada de achados (24/11)

Nada foi enviado. Textos curtos para o Pedro colar.

### Para a Larissa e o professor (interface)

Oi. Duas coisas do contrato (`frontend/CONTRATO_API.md`) que o código de ferramentas já exige:

1. U5: o cartão de confirmação precisa aceitar uma lista `confirmacoes[]` por turno. O agente pode montar mais de uma
   prévia no mesmo turno (por exemplo, abrir chamado e registrar nota). Se o contrato aceitar só uma, o agente deve
   encerrar o turno depois da primeira prévia (Christopher e Isack ajustam o prompt).
2. U6: faltam no contrato as telas do E2 (conectar conta Google e Microsoft, anexar arquivo no chat e baixar o arquivo
   que o agente entrega). Onde o §6.3 diz "as 41 ferramentas", o catálogo tem hoje 59. No §6.2, `entregar_arquivo` é
   a exceção: é escrita sem confirmação em duas fases, porque só gera um arquivo para a própria pessoa.

### Para o Marcelo e a Isabel (back-end)

As tabelas do mock mudaram (esquema 6: chave de idempotência, expiração de acordo, retirada). O back-end deve passar o id
da confirmação como chave (já é feito pelo `confirmacoes.confirmar`) e tratar `EfeitoIncerto` como "pode ter gravado:
confira antes de repetir". Perguntas H10 e H11 em `docs/decisoes.md` são suas.

### Para o Brenno

H4, H6 e H8 em `docs/decisoes.md` pedem a sua opinião: segregação de quem registra e executa antecipação, "contato
verificado" e a mensagem de erro que cita o argumento.

### Para o Enrico

A suíte passa com as duas falhas conhecidas (e-mails `@stonelab.dev` em `frontend/`). Há testes novos de idempotência,
alçada, chargeback e fila. A mensagem de limite excedido continua uniforme de propósito (H8).

### Para o Christopher e o Isack

`listar_meus_chamados` é candidata ao agente de atendimento (hoje fora, em `CANDIDATAS_AO_AGENTE`). As prévias novas
(`retirar_acordo`, `registrar_defesa_chargeback`) são de outros papéis e ficam fora. Decidam sobre U5 (uma prévia por
turno).

## E-mail para qualquer endereço, com mais proteções (06/12)

Nada foi enviado. Decisão K29 em `docs/decisoes.md`. Em resumo: o desvio `EMAIL_DESTINO_TESTE` saiu e o e-mail vai sempre ao destinatário da prévia. No lugar, a prévia diz
o que sai no texto (dados mascarados, lojistas citados, valor em reais), cada pessoa envia até 5 e-mails em 10 minutos (20 por dia) e, só quando o texto leva dado sensível, a
pessoa digita o endereço do destinatário em vez de marcar "Conferi o destinatário".

### Para o Marcelo e a Isabel (back-end)

Oi. Na rota `POST /conversas/{id}/confirmacoes/{cid}` entrou o campo opcional `endereco_digitado` (até 254 caracteres) em `Decisao`, e a checagem de conferência passou para
`confirmacoes.conferencia_que_falta`, que devolve o `422` com a mensagem certa. Sem `endereco_digitado` igual ao destinatário, quando a `Confirmacao` traz
`exige_endereco_digitado: true`, a rota responde 422 e a prévia continua. O teto de envios (`ferramentas/limite_de_envios.py`) fica em memória e zera quando a API reinicia; se
rodarem mais de um processo, cada um conta o seu. Se quiserem um teto compartilhado, ele cabe na mesma tabela da fila de prévias (KAN-60).

### Para a Larissa e o professor (interface)

Oi. O cartão de confirmação do chat ganhou um caso: quando a `Confirmacao` vem com `exige_endereco_digitado: true`, no lugar da caixa "Conferi o destinatário" aparece um campo
"Digite o endereço do destinatário", e o botão só habilita com o campo preenchido (quem confere é o back-end). `api.confirmarAcao` ganhou o 5º parâmetro `enderecoDigitado`. No mock
(`?mock=1`), peça "Envie por e-mail o cpf do titular para fulano@exemplo.example" para ver o cartão novo. Se preferirem outro visual, vale o contrato (4.9 e 6.2).

### Para o Brenno (segurança)

Oi. Peço revisão de três coisas: (1) o teto de 5 e-mails em 10 minutos e 20 por dia por pessoa (`limite_de_envios.py`) como defesa contra uma instrução escondida que faça o
assistente montar prévia atrás de prévia; (2) o gatilho de "digitar o endereço" (texto com dado mascarado, lojista citado ou leitura de terceiros nos últimos 30 minutos); (3) se o
e-mail para endereço de exemplo deve ser recusado em vez de só avisar (hoje avisa e deixa enviar, porque os contatos do mock são assim).

### Para o Enrico (QA)

Oi. Testes novos em `test_ferramentas_limite_de_envios.py`, `test_ferramentas_enviar_email.py` e `test_conectores_email.py` (seção K29). Teste manual: mandar o 6º e-mail em 10
minutos (a prévia deve ser recusada com "Nada foi enviado"), mandar para endereço digitado com um CPF no texto (pede o endereço de novo) e sem CPF (pede só a caixa).

## Jira: listar, buscar, atribuir e mudar a situação (07/12)

Nada foi postado nem enviado. São quatro ferramentas novas em `ferramentas/chamados_internos/`: `listar_meus_chamados_jira` (os chamados do próprio funcionário) e
`buscar_chamados_jira` (leitura), `atribuir_chamado_jira` e `mudar_situacao_chamado_jira` (escrita com prévia e confirmação, como `comentar_chamado_jira`). Todas usam a conta Jira
de quem pede, nunca uma conta compartilhada. Para atribuir, o conector passou a pedir o escopo `read:jira-user` (só para achar a pessoa pelo nome).

### Para o Marcelo e a Isabel (back-end)

Oi. Não entrou rota nova. `ESCRITA_COM_CONFIRMACAO` em `ferramentas/governanca.py` ganhou `atribuir_chamado_jira` e `mudar_situacao_chamado_jira`, e o cartão do Jira em
`ferramentas/integracoes/contas.py` agora lista 7 ferramentas (3 só com leitura, 7 com a escrita liberada). Um efeito colateral: como `read:jira-user` entrou nos escopos de escrita, quem já
tinha clicado em "permitir escrita" antes aparece com `escrita: false` até clicar de novo. A leitura continua funcionando.

### Para a Larissa e o professor (interface)

Oi. O catálogo do mock (`frontend/js/mock/ferramentas.js`) é gerado por `frontend/scripts/gerar_catalogo_mock.py`; ele precisa ser gerado de novo para aparecerem as 4 ferramentas.
O texto do cartão do Jira mudou ("Consulta e busca chamados e, se você permitir, abre, comenta, atribui e muda a situação, com o seu nome."). As duas prévias novas mostram a chave, o
resumo, o responsável atual e o novo (ou a situação atual e a nova) e avisam que a ação sai da plataforma e aparece no Jira com o nome da pessoa. Não mexi em nada do `frontend/`.

### Para o Brenno (segurança)

Oi. Peço revisão de quatro pontos: (1) a busca monta a JQL no servidor com listas fixas (projetos, situação, responsável) e reduz o texto livre do modelo a letras, dígitos e
espaço, então não há como injetar JQL; (2) para atribuir, a pessoa é achada só pelo nome e nunca por e-mail ou `accountId` vindos do modelo, nome ambíguo ou sem correspondência é recusado
e quem decide se a pessoa pode receber o chamado é o Jira; (3) o escopo `read:jira-user` dá acesso a e-mails no nível da API, mas o conector guarda só `accountId` e nome e nada disso chega ao
modelo; (4) o resumo dos chamados sai mascarado e dentro de `conteudo_de_terceiros`, como no `consultar_chamado_jira`.

### Para o Enrico (QA)

Oi. Foram 39 testes novos em `test_integracoes_jira.py` (agora 76), com o servidor Jira de teste estendido em `apoio_integracoes_externas.py`. Para as ferramentas novas passarem nas suas
listas, mexi em três arquivos que são seus ou compartilhados: duas entradas em `LIBERACOES_PERMITIDAS` (`test_ferramentas_campos_liberados.py`: `responsavel_atual` e `novo_responsavel` em
`atribuir_chamado_jira`, `situacao_atual` e `nova_situacao` em `mudar_situacao_chamado_jira`), quatro nomes em `BASTIDOR_INTERNO` (`test_agente_atendimento_ferramentas.py`) e as constantes dos
quatro nomes em `gabaritos.py`. Se preferirem outro desenho, me avisem que eu ajusto. Teste manual com conta real: atribuir um chamado a si mesmo e a um colega, ver "meus chamados",
buscar por palavra e mudar a situação.

### Para o Christopher e o Isack (agentes)

Oi. As quatro ferramentas ficam fora do agente de atendimento por enquanto (estão em `BASTIDOR_INTERNO`). Duas ideias de uso: um "meu dia" que junta `listar_meus_chamados_jira` com a agenda, e,
para o agente de monitoramento, abrir um chamado e atribuí-lo ao dono do agente quando um agente degradar. Se quiserem alguma delas no agente de vocês, é só escolher.

## Slack: ler, favoritar e criar canal (07/12)

Nada foi postado nem enviado. O Slack ganhou três ferramentas em `ferramentas/comunicacao/`: `ler_mensagens_slack` (leitura), `reagir_mensagem_slack` (escrita com prévia e confirmação; "favoritar" é a reação ⭐) e `criar_canal_slack`
(escrita com prévia e confirmação; canal público com o nome começando por `stonelab-`). Tudo é opcional e por pessoa: quem conecta o Slack continua só enviando, e marca no quadro de conexão se também permite ler e reagir ou criar canais.
As mensagens lidas são texto de colegas e saem dentro de `conteudo_de_terceiros`, sem ID de usuário do Slack (o autor vira `Pessoa 1`, `Pessoa 2` ou `Aplicativo`).

### Para o Marcelo e a Isabel (back-end)

Oi. `GET /conectores/{nome}/autorizar` ganhou o parâmetro `acessos` (chaves separadas por vírgula, como `ler_e_reagir,criar_canais`; chave desconhecida dá `422`) e o cartão do Slack em `GET /conectores` traz
`acessos_opcionais` e as ações `conectar_com_acessos` e `permitir_acessos`. O formato está em `frontend/CONTRATO_API.md`. `ESCRITA_COM_CONFIRMACAO` ganhou `reagir_mensagem_slack` e `criar_canal_slack`. O app do Slack precisa dos escopos
de usuário `channels:history`, `groups:history`, `reactions:write` e `channels:write` além do `chat:write`; quem já conectou continua só enviando até clicar em "Permitir mais acessos".

### Para a Larissa e o professor (interface)

Oi. O quadro "Conectar" (`dialogoConectar.js`) e o cartão (`conectores.js`) agora montam uma caixa por item de `acessos_opcionais` e o botão "Permitir mais acessos", com os acessos já dados marcados e travados. Não mexi em `js/mock/`:
o mock de `conectores` não devolve `acessos_opcionais`, então em modo de demonstração o Slack aparece como antes. Se quiserem a demonstração completa, falta gerar esse campo e as duas ações no mock, e as três ferramentas em `mock/ferramentas.js`.

### Para o Brenno (segurança)

Oi. Três pontos para olhar: (1) as mensagens lidas vão para o modelo como dado de terceiros, com menções trocadas por `@colega`, links reduzidos ao domínio, caracteres invisíveis removidos e corte em 500 caracteres; há uma mensagem de exemplo no modo simulado que tenta dar
ordens ao agente, para testar a defesa; (2) a prévia de reação mostra a mensagem só no cartão da pessoa (`campos_so_da_interface`), nunca ao modelo, e a referência que o modelo manipula é só de letras, sem o `ts` do Slack; (3) o canal criado é sempre público e com prefixo fixo, e
só o administrador o libera para o agente (`SLACK_CANAIS`), então o agente não ganha acesso a canal novo sozinho.

### Para o Enrico (QA)

Oi. Foram 40 testes novos em `test_integracoes_slack_leitura.py`, com o servidor Slack de teste estendido em `apoio_integracoes_externas.py`. Para as ferramentas novas passarem nas suas listas, mexi em dois arquivos que são seus ou compartilhados: três entradas em
`LIBERACOES_PERMITIDAS` (`test_ferramentas_campos_liberados.py`: `mensagem` e `reacao` em `reagir_mensagem_slack`, `visibilidade` e `id_do_canal` em `criar_canal_slack`, `referencia` em `ler_mensagens_slack`) e três nomes em `BASTIDOR_INTERNO`
(`test_agente_atendimento_ferramentas.py`). Se preferirem outro desenho, me avisem que eu ajusto. Teste manual com conta real: conectar marcando os dois acessos, ler o canal, favoritar uma mensagem e criar um canal `stonelab-teste`.

### Para o Christopher e o Isack (agentes)

Oi. As três ferramentas ficam fora do agente de atendimento por enquanto (estão em `BASTIDOR_INTERNO`). Uma ideia para o agente de monitoramento: ler o canal de plantão para achar o aviso de um agente que degradou e criar um canal `stonelab-incidente-...` para o time. Se quiserem alguma delas no
agente de vocês, é só escolher.

## Automações: agentes que rodam sozinhos (08/12)

Nada foi enviado nem commitado. A plataforma ganhou automações: o agente roda numa agenda (diária, dias úteis ou semanal, horário de Brasília), com o acesso de quem criou, e cada execução vira uma conversa marcada como automática. Sem ninguém olhando, escrita direta fica de fora e escrita em duas fases só gera a prévia, que espera a pessoa sem prazo. Três falhas seguidas ou perda de acesso pausam a automação. Não há aviso por Telegram, Slack nem e-mail: o alerta aparece só dentro da plataforma. O desenho está em `docs/automacoes-desenho.md` e o formato das rotas em `frontend/CONTRATO_API.md` (6.7).

### Para o Marcelo e a Isabel (back-end)

Oi. Para as automações entrarem sem duplicar código, mexi em arquivos que são de vocês. Cada um com o motivo:

- `backend/app/main.py`: liga o depósito das prévias, cria o agendador no `lifespan`, registra a rota nova e responde 422 quando uma automação é inválida.
- `backend/app/config.py` e `.env.example`: duas variáveis novas, `AUTOMACOES_LIGADAS` e `AUTOMACOES_INTERVALO_SEGUNDOS`, ambas opcionais.
- `backend/app/models.py`: tabelas `automacoes`, `automacao_execucoes` e `confirmacoes_pendentes`, e as colunas `origem` e `automacao_id` em `conversas`. Quem já tem banco precisa apagá-lo e rodar `python -m app.seed` de novo, porque não há Alembic.
- `backend/app/datas.py`: duas funções para tratar datas sem fuso vindas do SQLite como UTC e converter para Brasília; `iso` passou a usá-las.
- `backend/app/orquestrador.py`: a classe `UsoDoTurno`, que junta a gravação do uso do modelo para a rota de conversas e a automação usarem o mesmo código.
- `backend/app/rotas/conversas.py`: a lista e o detalhe trazem `origem`, `automacao_id` e `automacao_nome`; a rota de mensagens responde 409 se a conversa automática tem um cartão esperando; após cada resposta a execução da automação é atualizada. Tirei dali as funções de mensagem e de acesso ao agente para `mensagens.py` e `agentes_do_pedido.py`, sem mudar o comportamento.
- `backend/app/rotas/agentes.py`: passou a usar a classe `AgentesDoPedido`, a mesma que a automação usa.
- `backend/tests/conftest.py` e `backend/tests/apoio_ferramentas.py`: o primeiro desliga o agendador nos testes e importa as fixtures novas; o segundo desconecta o depósito de prévias entre testes.
- `backend/README.md`, `CLAUDE.md` da raiz e os comentários dos dois `docker-compose.yml`: seção de automações, e saiu o Raspberry Pi, que não é mais meta do projeto.

Módulos novos: `automacoes.py`, `agendador.py`, `agenda.py`, `interpretar_automacao.py`, `confirmacoes_banco.py`, `mensagens.py`, `agentes_do_pedido.py` e `rotas/automacoes.py`. Pontos de atenção: mantenham um único processo do uvicorn, porque o agendador roda dentro dele, e as prévias de automação só sobrevivem a um reinício se `CHAVE_CREDENCIAIS` estiver definida.

### Para a Larissa (interface)

Oi. A aba Automações entrou na interface, com o modo mock simulando as rotas novas. Mexi em arquivos que são seus:

- Novos: `js/telas/automacoes.js` (escolhe entre lista, formulário e detalhe), `automacoesLista.js`, `automacaoFormulario.js`, `automacaoDetalhe.js`, `automacaoPecas.js` e `js/mock/automacoes.js`.
- `js/app.js`: item "Automações" na barra lateral (escondido para Admin, Auditor e Gestor de Acessos), com um selo de pendências que se atualiza ao trocar de tela e a cada 60 s. No celular, o item ativo rola para a vista.
- `js/api.js`: oito funções das rotas `/automacoes`.
- `js/telas/chat.js`: faixa "Execução automática de…", selo "Automática" na lista e caixa de texto travada enquanto houver um cartão de confirmação esperando numa conversa automática. O cartão mostra "Sem prazo para decidir" quando `expira_em` vem nulo.
- `js/telas/painel.js` e `componentes.js`: cartão "Aguardando você" no Painel (`listaPendencias`).
- `js/icones.js` (cinco ícones), `js/mock/servidor.js` (rotas do mock) e `css/estilo.css`. Um ajuste de CSS (`.retorno-conector .icone { flex: none }`) também corrige o ícone esticado na tela Conectores.
- `CONTRATO_API.md` (seção 6.7, rotas 32 a 39, campos novos em 4.3, 4.4 e 4.9) e `README.md` (tirei a menção ao Raspberry Pi).

Na segunda versão (mesmo dia) a aba ficou no estilo das tarefas agendadas do Claude: lista em linhas curtas, detalhe com edição, sugestões por área, estado vazio com "Conversar para criar" e "Configurar manualmente", e a criação pelo chat (cartão `criar_automacao` e botão "Ver automação", que continua no histórico). Saíram custo, retorno e tempo economizado da automação. Arquivos a mais: `js/mock/dados.js` (agente geral `ag-geral`), `js/mock/permissoes.js`, `js/mock/motor.js` (pedido de automação no chat), `js/telas/painel.js` (selo "Da plataforma" no agente geral) e o parâmetro `?texto=` em `#/chat/novo/<agente>` (só preenche a caixa, não envia).

Uma decisão para você: no celular a barra lateral vira faixa horizontal e o selo pode ficar fora da tela. Deixar o contador sempre visível fica a seu critério.

### Para o Enrico (QA)

Oi. Foram seis arquivos de teste novos (`test_automacoes_*.py` e `test_confirmacoes_deposito.py`) e o apoio em `apoio_automacoes.py`. Os eventos de auditoria novos são `AUTOMACAO_CRIADA`, `AUTOMACAO_EDITADA`, `AUTOMACAO_ATIVADA`, `AUTOMACAO_PAUSADA_MANUAL`, `AUTOMACAO_PAUSADA_FALHAS_SEGUIDAS`, `AUTOMACAO_PAUSADA_SEM_ACESSO`, `AUTOMACAO_APAGADA` e `AUTOMACAO_EXECUTADA`; vale conferir se querem algum deles como alerta.

### Para o Brenno (segurança)

Oi. Três pontos para olhar: (1) o dono é conferido de novo a cada execução (`montar_acesso` e `executar_agente`), e quem perde o acesso tem a automação pausada e as prévias descartadas; (2) a instrução não aceita CPF, cartão, e-mail nem telefone, mas aceita o código do lojista, porque a carteira é conferida a cada chamada; (3) as prévias de automação ficam cifradas no banco com a mesma chave dos conectores e o conteúdo some ao confirmar, cancelar ou descartar. Os eventos novos de auditoria levam só ids.

## Automações, versão 2: criar pelo chat e sugestões (08/12)

Nada foi enviado nem commitado. A pessoa agora pede a automação conversando (ferramenta `criar_automacao`, com cartão de confirmação) e a tela traz sugestões por área (`GET /automacoes/sugestoes`). Saíram o custo, a projeção e o retorno em horas, com o campo `minutos_economizados`. Desenho em `docs/automacoes-desenho.md`.

### Para o Marcelo e a Isabel (back-end)

Oi. Mexi em arquivos que são de vocês: `backend/app/orquestrador.py` (a ferramenta entra em todo agente que não é o geral), `backend/app/main.py` (liga e desliga o ponto de encaixe no `lifespan`), `backend/app/models.py` (`automacoes.criada_por` entra, `automacoes.minutos_economizados` sai, `mensagens.automacao_id` entra: quem já tem banco apaga e roda o seed), `backend/app/rotas/conversas.py` (a confirmação devolve `automacao_id`, e toda mensagem do histórico o traz). O resto é novo: `automacoes_do_chat.py` e `sugestoes_automacao.py`. A criação pela tela e pela ferramenta passou a ser a mesma função, `automacoes.criar_automacao`.

### Para o Brenno (segurança)

Oi. A ferramenta `criar_automacao` só monta a prévia; quem cria é a confirmação, e a pessoa precisa poder executar o agente da conversa nas duas etapas. Uma automação nunca recebe a ferramenta. Dado pessoal no pedido é recusado com mensagem fixa e nada do texto vai para o log.

### Para o Enrico (QA)

Oi. Testes novos: `test_ferramentas_criar_automacao.py`, `test_automacoes_chat.py` e `test_automacoes_sugestoes.py`. Os de custo e retorno saíram junto com o código que testavam. Os gabaritos (`gabaritos.py`) ganharam a `criar_automacao` e a contagem de ferramentas passou a 68.

### Para o Pedro (ferramentas)

A ferramenta nova tem o ponto de encaixe `ferramentas/automacoes_da_plataforma.py`, no mesmo desenho do depósito de prévias: `ferramentas/` não importa o back-end.


## Automações, versão 3: execução única e listagens gerais (08/12)

Nada foi enviado nem commitado. Duas coisas entram no mesmo PR: a automação que roda uma vez só (`frequencia = "uma_vez"`, pedida pela tela ou pelo chat, como "daqui a 2 horas" ou "amanhã às 9h") e quatro ferramentas de visão geral da carteira.

### Para o Marcelo e a Isabel (back-end)

Oi. Mexi em arquivos que são de vocês: `backend/app/models.py` (coluna `automacoes.data_unica`: quem já tem banco apaga e roda o seed de novo), `backend/app/rotas/automacoes.py` (campo `data` no corpo e na saída) e `backend/app/agendador.py` (a reserva da execução única a encerra na mesma atualização condicional). O resto está em `agenda.py`, `automacoes.py`, `interpretar_automacao.py` e `automacoes_do_chat.py`. O formato novo está em `frontend/CONTRATO_API.md`, seção 6.7.

### Para a Larissa (interface)

Oi. Entrou a opção "Uma vez" no formulário de automação (com o campo de dia), os selos "Concluída" e "Não rodou" e o botão "Agendar de novo" no detalhe, no lugar de "Retomar" quando a execução única já acabou. Mexi em `automacaoPecas.js`, `automacaoFormulario.js`, `automacaoDetalhe.js` e no mock. O contrato (6.7) tem os campos `data` e `motivo_pausa` novos (`concluida`, `perdida`).

### Para o Christopher e o Isack (agentes)

Oi. `FERRAMENTAS_DO_AGENTE` do atendimento ganhou as quatro ferramentas novas: `listar_clientes`, `resumir_carteira`, `listar_chamados_abertos` e `listar_liquidacoes_com_falha`. Cada cargo só vê as que o nível, a área e a categoria de dado dele liberam. A ferramenta `criar_automacao` também aceita data e prazo no campo `quando`; a ficha (`agents.md`) foi atualizada.

### Para o Enrico (QA)

Oi. Testes novos: `test_ferramentas_carteira.py` (40) e `test_automacoes_uma_vez.py` (57). Os gabaritos por cargo (`gabaritos.py`) ganharam as ferramentas novas. O evento de auditoria novo é `AUTOMACAO_PAUSADA_PERDIDA`. Uma nota: `catalogo.FRASE_MINIMA` passou de 30 para 25 porque o índice dos cargos com mais ferramentas já está no limite de 5.800 caracteres.
