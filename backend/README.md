# Back-end

API FastAPI da plataforma. Pré-requisitos: Python 3.11+ e Docker Desktop.

## Primeira vez

1. Na raiz do repositório, copie `.env.example` para `.env` e preencha `POSTGRES_PASSWORD`
   e `DATABASE_URL` (com a mesma senha), `JWT_SEGREDO` (texto longo e aleatório, pelo menos 32 caracteres) e
   `SEED_SENHA_DEMO` (a senha das contas da demo). O `.env` nunca vai para o Git.
2. Suba o banco (na raiz):
   ```
   docker compose up -d
   ```
3. Instale as dependências (dentro de `backend/`, de preferência num ambiente virtual):
   ```
   python -m venv .venv
   .venv\Scripts\activate        # Windows
   source .venv/bin/activate     # Linux/Mac
   pip install -r requirements.txt
   ```
4. Crie as contas da demo (dentro de `backend/`). Elas vêm dos funcionários do mock (`F0001`…`F0015`, mais o
   `G0001` de gestão de acessos); o banco do mock é criado sozinho na primeira vez (ou por `python -m mock.gerar`):
   ```
   python -m app.seed
   ```
   O e-mail de cada conta é o do mock (ex.: `ana.lima@stonesim.example`). A tabela está na §7.1 de
   `frontend/CONTRATO_API.md`.

## Rodar

Dentro de `backend/`:
```
uvicorn app.main:app --reload
```
- http://127.0.0.1:8000/health → `{"status": "ok", "banco": "ok"}`
- http://127.0.0.1:8000/docs → documentação das rotas (contrato com a interface)
- `POST /auth/login` com `{"email", "senha"}` → `{"token", "tipo"}`; `GET /me` com `Authorization: Bearer <token>`
- Login por link: `POST /auth/link` com `{"email"}` e `POST /auth/link/entrar` com `{"token"}` (veja "Login por link" abaixo)

## Demonstração

O front servido pelo back-end tem duas formas de abrir:

| Endereço | O que mostra |
| --- | --- |
| http://127.0.0.1:8000/app/?mock=0 | A interface falando com a API real (forma recomendada na opção A do contrato) |
| http://127.0.0.1:8000/docs | As rotas, para chamar a API sem a interface |

Sem `?mock=0` o front abre em modo simulado. A escolha fica guardada no navegador; `?mock=1` volta ao simulado.
Qual das duas vai para a banca ainda precisa ser combinado com a Larissa.

### Tempo por turno

Um turno tem prazo total de 300 s (`SEGUNDOS_POR_TURNO`, em `agentes/`). Para trocar, preencha `TURNO_SEGUNDOS`
no `.env` (número maior que zero, até 1000) e reinicie o back-end. Vazio mantém o padrão.

- Com 45 a 50 s por chamada ao modelo, 300 s comportam cerca de 6 chamadas. Um turno com uma ferramenta usa 4 ou 5.
- No teste de 16/11, o cenário de três ferramentas levou perto de 8 minutos, acima do padrão.
- Aumentar o prazo não garante a tela: o navegador também desiste de um pedido sem resposta. Há relato de limite
  perto de [300 s no Chrome e 90 s no Firefox](https://dmitripavlutin.com/timeout-fetch-request/) (não medido
  aqui). Para a banca, prefira pedidos de uma ferramenta e ensaie no navegador que será usado.

## Auditoria, execuções e uso do modelo

| Tabela | Uma linha por | Se a gravação falhar |
| --- | --- | --- |
| `auditoria` | decisão de acesso da `Plataforma` | a ação é negada (403) |
| `execucoes_ferramenta` | registro de chamada de ferramenta (`governanca.CAMPOS_REGISTRO`) | a ferramenta não entrega a resposta |
| `uso_modelo` | resposta do modelo | o turno é interrompido (503) |

Nenhuma delas guarda argumento, dado de lojista, texto de conversa ou nome de pessoa. O `execucao_id` liga as três.
O uso é gravado a cada chamada, então fica registrado mesmo quando o turno termina em 504.

`GET /auditoria` devolve a trilha só para o perfil `Auditor` (formato na §5.10 de `frontend/CONTRATO_API.md`).
Cada consulta também fica na auditoria.

## Rodar no Docker

Na raiz, com o `.env` preenchido:
```
docker compose --profile app up -d --build
docker compose --profile app exec backend python -m app.seed
```
- Sem `--profile app`, o Compose continua subindo só o banco.
- No contêiner, `DATABASE_URL` é montada pelo Compose com `POSTGRES_USER`, `POSTGRES_PASSWORD` e `POSTGRES_DB`.
  Use uma senha sem `@ : / ? # %` e sem `$`.
- O mock roda em SQLite no volume `dados_mock`. `MOCK_DATABASE_URL` e `MOCK_ESCRITA_DATABASE_URL` do `.env` são
  ignoradas no contêiner.
- Endereços e caminhos do `.env` valem de dentro do contêiner: `localhost` (ex.: `EMAIL_SMTP_HOST`) não é a sua máquina.
- A porta 8000 só atende a própria máquina. Para abrir de outro computador numa rede confiável, defina
  `API_BIND=0.0.0.0` no `.env` (a conexão é HTTP, sem criptografia).
- Mantenha um único processo do uvicorn: as prévias de escrita do chat ficam em memória e o agendador das automações roda no processo.
- Para parar: `docker compose --profile app down`.

## Automações

Agentes que rodam sozinhos numa agenda, com o acesso de quem os criou. Rotas em `app/rotas/automacoes.py`; o formato está em
`frontend/CONTRATO_API.md` (6.7) e o desenho em `docs/automacoes-desenho.md`.

| Variável | Para que serve |
| --- | --- |
| `AUTOMACOES_LIGADAS` | `false` desliga só o agendador (as rotas e o "rodar agora" seguem funcionando). Vazio: ligado. Os testes usam `false`. |
| `AUTOMACOES_INTERVALO_SEGUNDOS` | De quanto em quanto tempo o agendador procura automações vencidas. Vazio: 30. |
| `CHAVE_CREDENCIAIS` | Sem ela, as prévias de escrita geradas por automações ficam só em memória e se perdem se a API reiniciar. |

Tabelas novas, criadas ao subir: `automacoes`, `automacao_execucoes` e `confirmacoes_pendentes`. A tabela `conversas` ganhou as colunas
`origem` e `automacao_id`. Como não há Alembic, quem já tem banco apaga o banco e roda `python -m app.seed` de novo.

Mantenha um único processo do uvicorn (sem `--workers`): o agendador roda dentro dele. A reserva de cada execução é atômica,
mas a fila de prévias do chat é por processo. Na subida, o que ficou "rodando" de uma API que caiu vira "falhou" com motivo `reinicio`.

## Conectores (contas externas por pessoa)

Cada pessoa liga as próprias contas (Gmail, Google Agenda e Drive, Outlook, Calendário e OneDrive da Microsoft, Slack, Jira, SMTP próprio e Telegram)
na tela **Conectores**. As ferramentas passam a agir com o nome e o acesso dela. Rotas em `app/rotas/conectores.py`; o formato está em
`frontend/CONTRATO_API.md` (6.6).

| Variável | Para que serve |
| --- | --- |
| `CHAVE_CREDENCIAIS` | Chave Fernet que cifra tokens, a senha do SMTP e o chat do Telegram (tabela `credenciais_externas`). Sem ela as contas ficam só em memória e as rotas de conectar respondem 503. Perder a chave apaga as contas ligadas. |
| `FRONT_URL` | Endereço do front, para onde o retorno do login no serviço leva a pessoa (`<FRONT_URL>/#/conectores?conectado=<conta>`). Vazio: a mesma origem do back-end. |
| `GOOGLE_CLIENT_ID`, `MICROSOFT_CLIENT_ID`, `SLACK_CLIENT_ID`, `ATLASSIAN_CLIENT_ID` (e os `*_CLIENT_SECRET`, `*_REDIRECT_URI`) | O app da plataforma em cada serviço. Cada um só conecta de verdade depois de registrar o app (Google Cloud, Azure, Slack, Atlassian) com o endereço `<back-end>/conectores/retorno/<provedor>`. |
| `TELEGRAM_BOT_USUARIO` | O bot que recebe o vínculo de cada pessoa. |
| `EMAIL_SMTP_PERMITIR_LOCAL` | Só em desenvolvimento: deixa o SMTP próprio apontar para localhost. |

Saíram `JIRA_EMAIL`, `JIRA_TOKEN` e `SLACK_TOKEN`: Jira e Slack agora usam a conta de cada pessoa. Tabelas novas, criadas ao subir:
`credenciais_externas`, `pedidos_oauth` e `preferencias_de_envio`. O Gmail só envia fora do modo de teste depois da revisão do Google
(em modo de teste vale para até 100 contas cadastradas).

Como rodar sem serviços de fora: sem `*_CLIENT_ID` a integração fica "não configurada" (ou simulada, se `*_MODO=simulado`) e a tela mostra isso.
Teste de ponta a ponta: suba o back-end, abra `/app/?mock=0`, entre numa conta e abra Conectores.

## Login por link

A tela de login pede só o e-mail e manda um link de acesso (magic link). Regras e motivos em `app/link_de_acesso.py`.

| Variável | Para que serve |
| --- | --- |
| `LINK_DE_ACESSO_URL` | Endereço da interface que vai no e-mail, sem `#`. Padrão: `http://127.0.0.1:8000/app/?mock=0`. Nunca sai do cabeçalho Host do pedido. |
| `LINK_DE_ACESSO_MINUTOS` | Validade do link (1 a 60). Padrão: 15. |
| `GESTOR_INICIAL_EMAIL` | E-mail do primeiro Gestor de acessos (G0001). Vazio: o endereço da demo. Banco já semeado: rode o seed de novo. |
| `LINK_DE_ACESSO_NO_TERMINAL` | `1` mostra no terminal do uvicorn o link dos endereços de exemplo (`.example`, `.test`), como as contas da demo. Endereço real continua recebendo por e-mail. **Só na sua máquina ou na da demonstração**: quem lê o terminal entra nessas contas. |

O e-mail sai pelo SMTP da plataforma (`EMAIL_SMTP_*` e `EMAIL_REMETENTE`, lidos do `.env` também rodando o `uvicorn` direto). As contas da demo são `@stonesim.example` e não recebem e-mail de verdade:
para testar, use `LINK_DE_ACESSO_NO_TERMINAL=1`, peça o link na tela e abra o endereço que aparecer no terminal.

Demonstração com e-mail de verdade (o gestor cria a conta de alguém e a pessoa recebe o link):
1. No `.env`: `EMAIL_SMTP_*` e `EMAIL_REMETENTE` preenchidos (veja o `.env.example`), `GESTOR_INICIAL_EMAIL` com o e-mail
   real do gestor e, se quiser usar também as contas da demo, `LINK_DE_ACESSO_NO_TERMINAL=1`.
2. `python -m app.seed` (num banco já semeado, ele só troca o e-mail do gestor) e suba o back-end.
3. O gestor pede o link com o e-mail dele, entra, cria em Acessos a conta de cada pessoa com o e-mail real dela, e cada
   pessoa entra pelo link que chega na caixa dela.

O link aponta para `LINK_DE_ACESSO_URL` (padrão `http://127.0.0.1:8000/app/?mock=0`): ele só abre no computador que roda o
back-end. Para abrir em outro aparelho, use um endereço que ele alcance.

## Testes

Dentro de `backend/` (não precisam do Docker, usam SQLite em memória):
```
pytest
```
O CI roda o mesmo comando em todo PR para a `main` (job `testes`).

## Banco do zero

Sem Alembic na Sprint 2: tabela nova é criada ao subir; mudou uma tabela que já existe, apague o banco e suba de
novo. Isso também apaga a auditoria.
```
docker compose down -v
docker compose up -d
```
