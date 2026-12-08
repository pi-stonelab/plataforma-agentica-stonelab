# Estado final das ferramentas (24/11, com as atualizações de Conectores em 04/12 e do Jira em 07/12)

Frente 4 (Ferramentas e Integrações). Números tirados de `catalogo.carregar()`: 68 ferramentas em 8 áreas, todas
ativas (39 de leitura, 25 de escrita, 4 de cálculo). Das 25 escritas, 23 são em duas fases (prévia e confirmação) e duas gravam direto: `solicitar_ferramenta_ausente` e
`entregar_arquivo` (só gera um arquivo para a própria pessoa). Ativa quer dizer com lógica no `func.py`; as de integração externa só respondem com a integração
ligada no `.env`.

## Ferramentas por área

### atendimento (14)

- `abrir_chamado`: escrita com confirmação; integração crm; nível N1; áreas atendimento.
- `adicionar_nota_chamado`: escrita com confirmação; integração crm; nível N1; áreas atendimento.
- `atualizar_situacao_chamado`: escrita com confirmação; integração crm; nível N1; áreas atendimento.
- `buscar_clientes`: leitura; integração crm; nível N1; áreas atendimento, financeiro.
- `consultar_base_conhecimento`: leitura; integração crm; nível N1; áreas todas.
- `consultar_chamado`: leitura; integração crm; nível N1; áreas atendimento, financeiro.
- `consultar_cliente`: leitura; integração crm; nível N1; áreas atendimento, financeiro.
- `consultar_contatos_lojista`: leitura; integração crm; nível N1; áreas atendimento, financeiro.
- `consultar_historico_contato`: leitura; integração crm; nível N1; áreas atendimento, financeiro.
- `listar_chamados_cliente`: leitura; integração crm; nível N1; áreas atendimento, financeiro.
- `listar_meus_chamados`: leitura; integração crm; nível N1; áreas atendimento.
- `registrar_pedido_antecipacao`: escrita com confirmação; integração crm, sql; nível N1; áreas atendimento.
- `resumir_satisfacao`: leitura; integração crm; nível N1; áreas atendimento.
- `verificar_identidade_contato`: leitura; integração crm; nível N1; áreas atendimento, financeiro.

### chamados_internos (7)

- `abrir_chamado_jira`: escrita com confirmação; integração jira; nível N1; áreas todas.
- `atribuir_chamado_jira`: escrita com confirmação; integração jira; nível N1; áreas todas.
- `buscar_chamados_jira`: leitura; integração jira; nível N1; áreas todas.
- `comentar_chamado_jira`: escrita com confirmação; integração jira; nível N1; áreas todas.
- `consultar_chamado_jira`: leitura; integração jira; nível N1; áreas todas.
- `listar_meus_chamados_jira`: leitura; integração jira; nível N1; áreas todas.
- `mudar_situacao_chamado_jira`: escrita com confirmação; integração jira; nível N1; áreas todas.

### documentos_e_agenda (9)

- `adicionar_linha_planilha`: escrita com confirmação; integração google_workspace, microsoft_365; nível N1; áreas todas.
- `buscar_arquivos`: leitura; integração google_workspace, microsoft_365; nível N1; áreas todas.
- `criar_evento_agenda`: escrita com confirmação; integração google_workspace, microsoft_365; nível N1; áreas todas.
- `criar_planilha`: escrita com confirmação; integração google_workspace, microsoft_365; nível N1; áreas todas.
- `entregar_arquivo`: escrita; integração anexos; nível N1; áreas todas.
- `ler_arquivo_anexado`: leitura; integração anexos; nível N1; áreas todas.
- `ler_documento`: leitura; integração google_workspace, microsoft_365; nível N1; áreas todas.
- `ler_planilha`: leitura; integração google_workspace, microsoft_365; nível N1; áreas todas.
- `listar_eventos_agenda`: leitura; integração google_workspace, microsoft_365; nível N1; áreas todas.

### financeiro (18)

- `aprovar_acordo`: escrita com confirmação; integração sql; nível N2; áreas financeiro.
- `calcular_multa_atraso`: calculo; integração nenhuma; nível N1; áreas todas.
- `calcular_parcelas`: calculo; integração nenhuma; nível N1; áreas todas.
- `conferir_liquidacoes`: leitura; integração sql; nível N1; áreas atendimento, financeiro.
- `consultar_agenda_recebiveis`: leitura; integração sql; nível N1; áreas atendimento, financeiro.
- `consultar_liquidacoes_cliente`: leitura; integração sql; nível N1; áreas atendimento, financeiro.
- `consultar_saldo_agenda`: leitura; integração sql; nível N1; áreas atendimento, financeiro.
- `consultar_taxa_contestacao_cliente`: leitura; integração bigquery; nível N1; áreas atendimento, financeiro.
- `consultar_transacoes_cliente`: leitura; integração sql; nível N1; áreas atendimento, financeiro.
- `executar_antecipacao`: escrita com confirmação; integração crm, sql; nível N2; áreas atendimento, financeiro.
- `listar_acordos`: leitura; integração sql; nível N1; áreas financeiro.
- `listar_contestacoes_cliente`: leitura; integração sql; nível N1; áreas atendimento, financeiro.
- `listar_faturas_em_atraso`: leitura; integração sql; nível N1; áreas atendimento, financeiro.
- `registrar_acordo`: escrita com confirmação; integração sql; nível N1; áreas financeiro.
- `registrar_defesa_chargeback`: escrita com confirmação; integração sql; nível N1; áreas financeiro.
- `reprocessar_liquidacao`: escrita com confirmação; integração sql; nível N1; áreas financeiro.
- `retirar_acordo`: escrita com confirmação; integração sql; nível N1; áreas financeiro.
- `simular_antecipacao`: calculo; integração sql; nível N1; áreas atendimento, financeiro.

### dados_e_indicadores (8)

- `buscar_conjuntos_dados`: leitura; integração datahub; nível N1; áreas todas.
- `calcular_roi`: calculo; integração nenhuma; nível N1; áreas todas.
- `consultar_esquema_conjunto`: leitura; integração datahub; nível N1; áreas todas.
- `consultar_linhagem_conjunto`: leitura; integração datahub; nível N1; áreas todas.
- `consultar_responsavel_conjunto`: leitura; integração datahub; nível N1; áreas todas.
- `consultar_taxa_contestacao_mensal`: leitura; integração bigquery; nível N2; áreas financeiro.
- `resumir_receita_periodo`: leitura; integração bigquery; nível N1; áreas financeiro.
- `resumir_volume_chamados`: leitura; integração bigquery; nível N2; áreas atendimento.

### comunicacao (8)

- `buscar_emails`: leitura; integração email_leitura; nível N1; áreas atendimento, financeiro.
- `buscar_emails_gmail`: leitura; integração google_workspace (só com a permissão de ler a caixa); nível N1; áreas todas.
- `criar_canal_slack`: escrita com confirmação; integração slack (só com a permissão de criar canais); nível N1; áreas todas.
- `enviar_aviso_telegram`: escrita com confirmação; integração telegram; nível N1; áreas todas.
- `enviar_email`: escrita com confirmação; integração email; nível N1; áreas atendimento, financeiro.
- `enviar_mensagem_slack`: escrita com confirmação; integração slack; nível N1; áreas todas.
- `ler_mensagens_slack`: leitura; integração slack (só com a permissão de ler); conteúdo de terceiros; nível N1; áreas todas.
- `reagir_mensagem_slack`: escrita com confirmação; integração slack (só com a permissão de ler e reagir); nível N1; áreas todas.

### consultas_publicas (2)

- `consultar_cotacao_moeda`: leitura; integração apis_publicas; nível N1; áreas todas.
- `consultar_endereco_cep`: leitura; integração apis_publicas; nível N1; áreas todas.

### plataforma (2)

- `criar_automacao`: escrita com confirmação; integração nenhuma; nível N1; áreas todas.
- `solicitar_ferramenta_ausente`: escrita; integração nenhuma; nível N1; áreas todas.


Quem usa: o agente geral lista todas as que o cargo alcança; o agente de atendimento tem lista fixa de 33. Ficam fora
dele os indicadores gerenciais, o dicionário de dados, os avisos internos (Jira, Slack, Telegram), a conta pessoal
(agenda, planilhas, documentos), as de outro papel (`aprovar_acordo`, `reprocessar_liquidacao`, `retirar_acordo`,
`registrar_defesa_chargeback`) e `listar_meus_chamados`, que aguarda decisão do Christopher e do Isack.

## Como rodar
- Suíte (Python 3.11): `cd backend && python -m pytest -q -p no:cacheprovider`. Em 04/12: 4216 passados, 22 pulados, 1 xfail, em cerca de 4 minutos.
- Lint: `ruff check .` na raiz (sem avisos em 04/12).
- Integração: `python -m ferramentas.integracoes testar <serviço>` (por exemplo `jira`, `slack`, `telegram`, `email`,
  `google_workspace`, `microsoft_365`, `sql`). Em modo simulado, o teste responde sem rede.
- Mundo do mock: `python -m mock.gerar`; `python -m mock.exportar` regenera `mock/sql/*` (inclui os privilégios de
  escrita de `03_papeis.sh`, que vêm de `PRIVILEGIOS_DE_ESCRITA`).

## O que o Pedro preenche no `.env` (nomes; nunca os valores)
- Modelo: `CF_ACCESS_CLIENT_ID`, `CF_ACCESS_CLIENT_SECRET`, `LLM_URL`, `LLM_MODELO` (do back-end e do terminal).
- Banco: `MOCK_DATABASE_URL` e `MOCK_ESCRITA_DATABASE_URL` (usuário só com os privilégios de escrita do mock).
- Conectores (novo): `CHAVE_CREDENCIAIS` (chave Fernet que cifra as contas; gerar com o comando do `.env.example`) e `FRONT_URL`
  (para onde o login no serviço devolve a pessoa).
- E-mail da plataforma: `EMAIL_SMTP_*`, `EMAIL_REMETENTE`; leitura: `EMAIL_IMAP_*`. `EMAIL_SMTP_PERMITIR_LOCAL=1` só em desenvolvimento.
- Jira: `JIRA_MODO`, `JIRA_URL`, `JIRA_PROJETOS`, `JIRA_TIPOS` e o app Atlassian (`ATLASSIAN_CLIENT_ID`, `ATLASSIAN_CLIENT_SECRET`,
  `ATLASSIAN_REDIRECT_URI`). Saíram `JIRA_EMAIL` e `JIRA_TOKEN`.
- Slack: `SLACK_CANAIS` e o app (`SLACK_CLIENT_ID`, `SLACK_CLIENT_SECRET`, `SLACK_REDIRECT_URI`). Saiu `SLACK_TOKEN`.
  Telegram: `TELEGRAM_TOKEN`, `TELEGRAM_BOT_USUARIO`, `TELEGRAM_CHATS`.
- Google: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`. Microsoft: `MICROSOFT_CLIENT_ID`, o segredo, o tenant e
  `MICROSOFT_REDIRECT_URI` (ver `.env.example`). Cada serviço só conecta de verdade depois de registrar o app (Google Cloud, Azure,
  Slack, Atlassian) com o endereço `<back-end>/conectores/retorno/<provedor>`.
- Cada serviço tem um `*_MODO` (`simulado` ou `real`); sem credencial fica simulado.

## O que mudou em Conectores (04/12)
- E-mail: `enviar_email` sai pela forma que cada pessoa escolheu (conta da plataforma, SMTP próprio, Gmail ou Outlook). Aceita contato do lojista,
  colega (`id_funcionario`) ou endereço digitado; o digitado só se confirma depois de a pessoa conferir (`destinatario_conferido`, ou digitando o endereço se o texto leva dado sensível). A prévia diz de qual conta sai e o que vai no texto; há teto de 5 e-mails em 10 minutos por pessoa (K29).
- Slack e Jira agem com a conta de cada pessoa (OAuth), e as listas de canais e projetos do `.env` continuam valendo. Sem conta ligada a resposta é "conecte sua conta em Conectores".
- Jira (07/12): quatro ferramentas novas, `listar_meus_chamados_jira`, `buscar_chamados_jira`, `atribuir_chamado_jira` e
  `mudar_situacao_chamado_jira`. O cartão passa a pedir o escopo `read:jira-user` junto da escrita (é ele que deixa achar
  quem pode receber um chamado), então quem já tinha a escrita ligada precisa tocar em "permitir escrita" de novo.
- Telegram: o bot é da plataforma; cada pessoa vincula o próprio chat por link e código de 10 minutos.
- Google e Microsoft: um cartão por serviço (Gmail, Agenda, Drive, Outlook, Calendário, OneDrive), com consentimento por partes.
- Tela: `#/conectores`. Rotas e formato em `frontend/CONTRATO_API.md` (6.6); decisões K1 a K22 em `docs/decisoes.md`.
- Como rodar: no mock do front, abra a conta da Carla e vá a Conectores. Com o back-end, defina `CHAVE_CREDENCIAIS` e `FRONT_URL`, suba (`uvicorn app.main:app`) e abra `/app/?mock=0`.
  Sem o app de um serviço registrado, o cartão dele mostra "Ainda não configurado pela plataforma". Nada foi testado contra Google, Microsoft, Slack ou Atlassian de verdade.
- Cuidados: o Gmail exige revisão do Google para enviar fora do modo de teste (até 100 contas cadastradas em modo de teste); perder a `CHAVE_CREDENCIAIS` apaga as contas ligadas.

## O que é real e o que é simulado
- Real: ViaCEP e PTAX do Banco Central (APIs públicas); o SQL do mock (SQLite ou Postgres); a lógica de máscara,
  permissão, confirmação, idempotência e registro.
- Simulado (ou real só com credencial): Jira, Slack, Telegram, e-mail, Google Workspace, Microsoft 365 e anexos. Em
  modo simulado, a mensagem "sai" para uma caixa de saída em memória (`integracoes/simuladas.py`).
- Sintético: todo dado de lojista, funcionário, chamado, acordo e chargeback. "Hoje" é 15/10/2026.

## Dependências de outras frentes (marcadores `[A FAZER (...)]`, de `python -m ferramentas.pendencias`)
- Marcelo e Isabel (back-end): `ferramentas/catalogo.py:175` (rota `GET /ferramentas`), `ferramentas/governanca.py:198`
  (`adicionar_destino` no `lifespan`), `ferramentas/confirmacoes.py:89, 359, 385, 406` (tabela de pedidos, chamada
  depois do turno e rota de confirmação com 409), `integracoes/anexos/conector.py:21` (upload), `integracoes/formatos.py:365` (`pypdf` no
  `requirements.txt` do back-end).
- Larissa (interface): `anexos/conector.py:26` (anexar e baixar no chat) e `confirmacoes.py:324` (aviso de demonstração). A tela Conectores e o cartão de
  revisão do e-mail saíram em 04/12.
- Christopher e Isack (agentes): `agentes/agente_atendimento/agente.py:46` (lista vinda da configuração, KAN-55) e
  `enviar_email/agents.md:38` (avisar no `Turno` que há prévia).
- Enrico (QA): `confirmacoes.py:16` (contar pedidos por estado, KAN-38).

## Riscos e perguntas abertas
- Perguntas H1 a H16 em `docs/decisoes.md` (alçada, segregação, 15 funcionários, dupla aprovação acima de R$ 10 mil).
- Contrato da interface (`frontend/CONTRATO_API.md`) sem `confirmacoes[]` e sem as telas de anexo (U5 e U6, em
  `docs/mensagens-para-o-grupo.md`); a tela de conectar conta saiu em 04/12.
- A confirmação pode devolver `EfeitoIncerto` (falha depois do commit): o back-end precisa dizer "pode ter sido feito".
- Pedidos em memória: sem a tabela do back-end, reiniciar o servidor perde as prévias pendentes.
- Os limites (10 passos, 120 s por turno) ainda não foram medidos com o modelo real.
