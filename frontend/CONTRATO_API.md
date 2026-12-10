# Contrato da API: o que o back-end precisa entregar para a interface

Este documento é **tudo o que o back-end precisa saber** para a interface funcionar.
Não é preciso abrir nenhum arquivo `.js` do front: cada rota, campo, código de erro e regra de permissão está aqui.

- **Seção 1**: lista de todas as rotas, em uma tabela.
- **Seção 2**: convenções que valem para todas (login, erros, datas, dinheiro).
- **Seção 3**: como ligar o front ao back-end e testar.
- **Seção 4**: os objetos que se repetem (Agente, Mensagem, Passo...), definidos uma vez só.
- **Seções 5 e 6**: cada rota em detalhe (Sprint 2, depois Sprint 3; a 6.6 é a tela Conectores e a 6.7 é a tela Automações).
- **Seção 7**: dados de seed para a demo bater com o roteiro.
- **Seção 8**: o que ainda precisa ser combinado com as outras frentes.

> **Regra:** se o back-end precisar mudar um formato, mude **este arquivo e `frontend/js/api.js` no mesmo PR**.
> `api.js` é o único arquivo do front que chama o back-end (uma função por rota).

---

## 1. Todas as rotas

| # | Método e caminho | Sprint | Quem pode | Tela que usa |
| --- | --- | --- | --- | --- |
| 1 | `GET /health` | 2 | qualquer um, sem token | (diagnóstico) |
| 2 | `POST /auth/login` | 2 | qualquer um, sem token | (scripts e testes; a tela usa 2a e 2b) |
| 2a | `POST /auth/link` | 4 | qualquer um, sem token | Login (pedir o link por e-mail) |
| 2b | `POST /auth/link/entrar` | 4 | qualquer um, sem token | Login (volta do link do e-mail) |
| 3 | `GET /me` | 2 | logado | todas (barra lateral, faixa de gasto) |
| 4 | `GET /agentes` | 2 | logado | Painel, Chat |
| 5 | `GET /agentes/{id}` | 2 | quem pode `VER` o agente | Chat |
| 6 | `GET /conversas` | 2 | logado (só as próprias) | Painel, Chat |
| 7 | `POST /conversas` | 2 | quem pode `EXECUTAR` o agente | Chat |
| 8 | `GET /conversas/{id}` | 2 | dono da conversa | Chat |
| 9 | `POST /conversas/{id}/mensagens` | 2 (SSE na 3) | dono da conversa + `EXECUTAR` | Chat |
| 10 | `POST /conversas/{id}/confirmacoes/{confirmacao_id}` | 3 | dono da conversa + `EXECUTAR` | Chat |
| 11 | `GET /ferramentas` | 3 | todos menos `GestorDeAcessos` | Criação guiada |
| 12 | `POST /rascunhos` | 3 | quem usa ferramentas (não `AdminGlobal`, `Auditor` nem `GestorDeAcessos`) | Criação guiada |
| 13 | `GET /rascunhos/{id}` | 3 | dono do rascunho | Criação guiada |
| 14 | `POST /rascunhos/{id}/respostas` | 3 | dono do rascunho | Criação guiada |
| 15 | `POST /rascunhos/{id}/ajustes` | 3 | dono do rascunho | Criação guiada |
| 16 | `PATCH /rascunhos/{id}` | 3 | dono do rascunho | Criação guiada |
| 17 | `POST /rascunhos/{id}/simulacao` | 3 | dono do rascunho | Criação guiada |
| 18 | `POST /rascunhos/{id}/aprovar` | 3 | dono do rascunho | Criação guiada |
| 18a | `POST /agentes/{id}/edicao` | 3 | quem pode `EDITAR` o agente | Painel (botão Editar), Criação guiada |
| 18b | `POST /rascunhos/{id}/salvar` | 3 | dono do rascunho de edição | Criação guiada |
| 19 | `GET /monitoramento/resumo?dias=` | 3 | todos menos `GestorDeAcessos` | Monitoramento |
| 20 | `GET /monitoramento/uso-diario?dias=` | 3 | todos menos `GestorDeAcessos` | Monitoramento |
| 21 | `GET /monitoramento/agentes?dias=` | 3 | todos menos `GestorDeAcessos` | Monitoramento |
| 22 | `GET /monitoramento/alertas` | 3 | todos menos `GestorDeAcessos` | Monitoramento, Painel |
| 23 | `GET /auditoria` | 3 | só `Auditor` | (nenhuma ainda) |
| 24 | `GET /conectores` | 4 | todos menos `GestorDeAcessos` | Conectores |
| 25 | `GET /conectores/{nome}/autorizar?escrita=&leitura_de_emails=&acessos=` | 4 | `Colaborador` e `Supervisor` | Conectores |
| 26 | `GET /conectores/retorno/{provedor}` | 4 | sem token (quem chama é o navegador, vindo do serviço) | (volta do login no serviço) |
| 27 | `DELETE /conectores/{nome}` | 4 | `Colaborador` e `Supervisor` | Conectores |
| 28 | `POST /conectores/smtp` | 4 | `Colaborador` e `Supervisor` | Conectores |
| 29 | `PUT /conectores/preferencias` | 4 | `Colaborador` e `Supervisor` | Conectores |
| 30 | `POST /conectores/telegram/vincular` | 4 | `Colaborador` e `Supervisor` | Conectores |
| 31 | `POST /conectores/telegram/conferir` | 4 | `Colaborador` e `Supervisor` | Conectores |
| 32 | `GET /automacoes` | 4 | `Colaborador` e `Supervisor` (só as próprias) | Automações |
| 33 | `POST /automacoes` | 4 | `Colaborador` e `Supervisor` | Automações (nova) |
| 34 | `GET /automacoes/{id}` | 4 | dono da automação | Automações (detalhe e edição) |
| 35 | `PATCH /automacoes/{id}` | 4 | dono da automação | Automações (pausar, retomar, editar) |
| 36 | `DELETE /automacoes/{id}` | 4 | dono da automação | Automações |
| 37 | `POST /automacoes/{id}/rodar` | 4 | dono da automação | Automações (Rodar agora, Salvar e testar) |
| 38 | `GET /automacoes/pendencias` | 4 | `Colaborador` e `Supervisor` | Painel, barra lateral, Automações |
| 39 | `POST /automacoes/interpretar` | 4 | `Colaborador` e `Supervisor` | Automações (nova, "Descrever em uma frase") |
| 40 | `GET /automacoes/sugestoes` | 4 | `Colaborador` e `Supervisor` | Automações (lista e estado vazio) |
| 41 | `GET /acessos` | 4 | só `GestorDeAcessos` | Acessos |
| 41a | `POST /acessos` | 4 | só `GestorDeAcessos` | Acessos (Nova conta) |
| 42 | `PUT /acessos/{id}` | 4 | só `GestorDeAcessos`, nunca o próprio | Acessos (trocar perfil, devolver acesso) |
| 43 | `DELETE /acessos/{id}` | 4 | só `GestorDeAcessos`, nunca o próprio | Acessos (remover acesso) |

**Com as rotas 1 a 9, Login, Painel e Chat funcionam com o back-end real (demo da Sprint 2).**
A tela de Monitoramento mostra uma mensagem de erro enquanto as rotas dela não existirem (a Criação guiada já tem as suas).
O Painel tolera a falta de `/monitoramento/alertas`: sem ela, mostra "0 alertas".
A tela Automações mostra uma mensagem de erro enquanto as rotas 32 a 39 não existirem. A lista tolera a falta de `/automacoes/sugestoes`
(a rota 40): sem ela, esconde a seção de sugestões. O Painel e a barra lateral toleram a falta de `/automacoes/pendencias`: sem ela,
não mostram a caixa "Aguardando você" nem o contador.

---

## 2. Convenções (valem para todas as rotas)

| Item | Regra |
| --- | --- |
| Formato | JSON. O front envia `Content-Type: application/json` e `Accept: application/json` |
| Login | `Authorization: Bearer <token>` em todas as rotas, menos `/health`, `/auth/login`, `/auth/link` e `/auth/link/entrar` |
| Quem é a pessoa | **Sempre do token + banco.** O front nunca envia perfil, área, nível nem carteira, e o back-end não deve aceitar esses campos no corpo |
| Datas e horas | ISO 8601 com fuso: `2026-11-12T14:03:00-03:00` (o `Z` de UTC também serve) |
| Dias | `YYYY-MM-DD` no fuso de Brasília (o "hoje" do gráfico tem que bater com o relógio da pessoa) |
| Dinheiro | `number` em reais, duas casas (`16.42`). O preço por token é **simulado** (o modelo é local) |
| Frações | `number` entre 0 e 1 (`0.089` = 8,9%) |
| IDs | `string`, sem formato obrigatório. O seed sugerido usa prefixos (`u-`, `ag-`, `cv-`, `m-`, `rs-`, `cf-`, `al-`) só para facilitar a leitura |
| Texto | Todo texto devolvido é **texto puro**. O front nunca interpreta HTML nem Markdown. Quebras de linha (`\n`) aparecem como quebras |
| Idioma | Mensagens de erro em português: o front as mostra **direto para a pessoa** |

### Erros
Use o padrão do FastAPI (`HTTPException`). O front aceita as três formas:

```json
{ "detail": "Agente não encontrado." }
{ "detail": { "codigo": "limite_atingido", "mensagem": "Você atingiu o limite de gasto do mês." } }
{ "detail": [ { "loc": ["body", "texto"], "msg": "...", "type": "..." } ] }
```
A terceira é a que o pydantic gera sozinho no 422: o front junta os `msg`.
Use a segunda quando o front precisar reagir a um caso específico (hoje só `limite_atingido`).

| Código | Quando usar | O que o front faz |
| --- | --- | --- |
| `401` | Token ausente, inválido ou expirado. No login: e-mail ou senha errados | Volta para a tela de login (no login, só mostra a mensagem) |
| `403` | Logado, mas sem permissão (ex.: `AcessoNegado` do `seguranca`) | Mostra a mensagem |
| `404` | Não existe **ou a pessoa não pode ver**. Agente ou conversa de outra pessoa responde `404`, não `403`, para não revelar que existe | Mostra a mensagem |
| `409` | Conflito de estado (confirmação já decidida, ajustar rascunho sem ficha) | Mostra a mensagem |
| `422` | Validação (campo faltando, texto vazio ou longo demais) | Mostra a mensagem |
| `402` | Limite de gasto do mês atingido (Sprint 3), com `codigo: "limite_atingido"` | Mostra a mensagem |
| `504` | O modelo não respondeu a tempo | Mostra a mensagem e mantém o texto digitado |
| `503` | Serviço indisponível (ex.: não deu para registrar o uso do modelo) | Mostra a mensagem |
| `500` | Erro inesperado. **Nunca** devolva stack trace nem dados internos | Mostra "Erro interno no servidor." |

Sem `detail`, o front usa uma mensagem padrão por código.
Se o back-end estiver fora do ar, o front mostra "Não foi possível falar com o back-end. Ele está rodando?".

---

## 3. Como ligar o front ao back-end

O front tem um **modo mock** (padrão) que simula todas as rotas dentro do navegador.
Para usar o back-end real, abra o front com `?mock=0`. A escolha fica guardada no navegador; `?mock=1` volta para o mock.

Escolham uma das duas opções:

**Opção A: mesma origem (recomendada para a demo, dispensa CORS).** O FastAPI serve a pasta `frontend/`:
```python
# backend/app/main.py, DEPOIS de incluir as rotas
from pathlib import Path
from fastapi.staticfiles import StaticFiles

PASTA_FRONT = Path(__file__).resolve().parents[2] / "frontend"
app.mount("/app", StaticFiles(directory=PASTA_FRONT, html=True), name="frontend")
```
Abrir `http://localhost:8000/app/?mock=0`.

**Opção B: origens separadas.** Front com `python -m http.server 5500` (dentro de `frontend/`) e back-end em `:8000`.
Abrir `http://localhost:5500/?mock=0&api=http://localhost:8000`. O back-end precisa de CORS:
```python
from fastapi.middleware.cors import CORSMiddleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5500"],
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)
```

**Testar uma rota sem o front:** a página `/docs` do FastAPI, ou `curl`:
```bash
TOKEN=$(curl -s -X POST localhost:8000/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"carla@stonelab.test","senha":"stone123"}' | python -c 'import sys,json;print(json.load(sys.stdin)["token"])')
curl -s localhost:8000/agentes -H "Authorization: Bearer $TOKEN"
```

**Comparar com o mock:** abra o front em modo mock, aperte F12 → aba Console e rode
`(await import("./js/api.js")).api.agentes()`. Sai exatamente o JSON que o front espera daquela rota.

---

## 4. Objetos que se repetem

Na coluna "Obrig.", **sim** = o front quebra ou mostra errado sem o campo; **não** = opcional (pode faltar ou ser `null`).

### 4.1 `Usuario` (resposta de `GET /me`)
```json
{
  "id": "u-carla",
  "nome": "Carla Souza",
  "email": "carla@stonelab.test",
  "perfil": "Colaborador",
  "area": "AtendimentoCliente",
  "areas_extras": [],
  "carteira": ["CLI-0001", "CLI-0002", "CLI-0003"],
  "uso_mes": { "gasto": 57.5, "limite": 70.0 }
}
```
| Campo | Tipo | Obrig. | Observação |
| --- | --- | --- | --- |
| `id`, `nome`, `email` | string | sim | `nome` aparece na barra lateral; as iniciais viram o avatar |
| `perfil` | `"AdminGlobal"` \| `"Supervisor"` \| `"Colaborador"` \| `"GestorDeAcessos"` \| `"Auditor"` | sim | Nomes das classes de `seguranca/`. Define o menu: o `GestorDeAcessos` não vê Chat, Criação nem Monitoramento. O back-end real também devolve `"Auditor"` (cargo `auditor_compliance`), que não usa agentes nem ferramentas |
| `area` | `"Financeiro"` \| `"AtendimentoCliente"` \| `null` | sim | No back-end real vem do cargo do mock: `null` para `AdminGlobal` e `Auditor`, que não têm área |
| `areas_extras` | string[] | não | Áreas extras do Supervisor |
| `carteira` | string[] | não | No back-end real, os **nomes das carteiras** do time do funcionário (ex.: `["varejo"]`); lista vazia para quem vê todos os lojistas ou nenhum. O front só exibe; quem barra é o executor |
| `uso_mes` | `{gasto: number, limite: number}` | não | Soma do `uso_modelo` da pessoa no mês corrente (Brasília) + limite do perfil. **Vem `null` para quem não tem limite** (`AdminGlobal`, `Auditor`, `GestorDeAcessos`) e some o medidor. A faixa de aviso aparece em `gasto/limite >= 0.8`. O limite vem de `LIMITE_GASTO_COLABORADOR` e `LIMITE_GASTO_SUPERVISOR` (R$ 70 e R$ 85, estimados pelo grupo; 0 desliga) e **só avisa: o back-end não bloqueia em 100%** |

### 4.2 `Agente` (itens de `GET /agentes`, `GET /agentes/{id}`, resposta de aprovar rascunho)
```json
{
  "id": "ag-atendimento",
  "nome": "Assistente de Atendimento",
  "objetivo": "Tira dúvidas sobre clientes, transações, multas e endereços durante o atendimento.",
  "area": "AtendimentoCliente",
  "dono": { "id": "u-bruno", "nome": "Bruno Martins" },
  "ferramentas": ["consultar_cliente", "consultar_transacoes_cliente", "calcular_multa_atraso"],
  "ativo": true,
  "criado_em": "2026-10-28T14:00:00-03:00",
  "relacao": "convidado",
  "acoes": ["VER", "EXECUTAR"]
}
```
| Campo | Tipo | Obrig. | Observação |
| --- | --- | --- | --- |
| `id`, `nome`, `objetivo` | string | sim | |
| `area` | string \| `null` | sim | `null` no agente geral da plataforma (`id` `ag-geral`), que não é de nenhuma área |
| `dono` | `{id, nome}` | sim | O agente geral tem `dono: { "id": "plataforma", "nome": "Plataforma" }`. O front o reconhece por esse `id` e mostra "Da plataforma" no cartão do Painel |
| `ferramentas` | string[] | sim | Nomes do catálogo (`ferramentas/`) |
| `ativo` | boolean | sim | `false` = deprecado: o cartão fica cinza e só permite consultar |
| `criado_em` | data-hora | sim | |
| `relacao` | `"dono"` \| `"admin"` \| `"supervisor"` \| `"convidado"` | sim | Selo do cartão. Regra: dono se `agente.dono == usuario.id`; senão admin se `AdminGlobal`; senão supervisor se `Supervisor` e o agente é da área (ou `areas_extras`) dele; senão convidado |
| `acoes` | string[] | sim | Cada `Acao` (`VER`, `EXECUTAR`, `EDITAR`, `CONVIDAR`, `DEPRECAR`) para a qual `usuario.pode(acao, agente)` é verdade. **O botão "Conversar" só aparece com `EXECUTAR`.** Agente desativado só tem `VER` |

### 4.3 `ResumoConversa` (itens de `GET /conversas`)
```json
{
  "id": "cv-123",
  "agente": { "id": "ag-atendimento", "nome": "Assistente de Atendimento" },
  "titulo": "Qual a situação do cliente CLI-0002?",
  "origem": "chat",
  "automacao_id": null,
  "automacao_nome": null,
  "criada_em": "2026-11-12T10:00:00-03:00",
  "atualizada_em": "2026-11-12T10:01:09-03:00"
}
```
- `titulo`: primeiros 60 caracteres da primeira mensagem da pessoa. `null` enquanto a conversa está vazia (o front mostra "Nova conversa"). Em conversa de automação, é o que o back-end gravou ("<nome> · dd/mm HH:MM").
- `origem` (`"chat"` \| `"automacao"`, padrão `"chat"`): conversa aberta pela pessoa ou por uma execução de automação (6.7). Com `"automacao"`, a lista mostra o selo "Automática".
- `automacao_id` e `automacao_nome` (`string` ou `null`): a automação que abriu a conversa, para o link "Ver automação" e o texto da faixa no topo. Ficam `null` no chat e também numa conversa automática cuja automação foi apagada (o vínculo some, a conversa continua no histórico; a faixa então mostra só "Execução automática", sem o link).
- `atualizada_em`: hora da última mensagem (igual a `criada_em` se estiver vazia). A lista sai **da mais recente para a mais antiga** por este campo.

### 4.4 `Conversa` (resposta de `GET /conversas/{id}` e `POST /conversas`)
```json
{
  "id": "cv-123",
  "agente": {
    "id": "ag-atendimento",
    "nome": "Assistente de Atendimento",
    "objetivo": "Tira dúvidas sobre clientes...",
    "ferramentas": ["consultar_cliente", "calcular_multa_atraso"],
    "ativo": true,
    "pode_executar": true
  },
  "origem": "chat",
  "automacao_id": null,
  "automacao_nome": null,
  "criada_em": "2026-11-12T10:00:00-03:00",
  "mensagens": [ /* MensagemUsuario e MensagemAgente, da mais antiga para a mais nova */ ]
}
```
- `origem`, `automacao_id` e `automacao_nome`: os mesmos de 4.3. Em conversa automática o front mostra a faixa "Execução automática de <nome>" e, enquanto houver prévia (4.9) pendente ou pergunta (`tipo: "pergunta"`) sem resposta na última mensagem do agente, orienta a pessoa (a prévia bloqueia a caixa de texto; a pergunta não).
- `agente.pode_executar` = `usuario.pode(Acao.EXECUTAR, agente)` **agora**. Com `false` (convite removido, agente desativado), a caixa de texto fica desligada mas o histórico continua visível.
- `agente.ferramentas` vira sugestões de pergunta na conversa vazia.

### 4.5 `MensagemUsuario` e `MensagemAgente` (itens de `Conversa.mensagens`)
```json
{ "id": "m-1", "autor": "usuario", "texto": "Qual a situação do cliente CLI-0002?", "criada_em": "2026-11-12T10:00:00-03:00" }
```
```json
{
  "id": "m-2",
  "autor": "agente",
  "texto": "Mercearia Horizonte (CLI-0002), varejo, Rio de Janeiro/RJ. Cliente ativo...",
  "tipo": "final",
  "trajetoria": [ /* Passo */ ],
  "uso": { /* Uso */ },
  "confirmacao": null,
  "criada_em": "2026-11-12T10:00:09-03:00"
}
```
| Campo | Tipo | Obrig. | Observação |
| --- | --- | --- | --- |
| `autor` | `"usuario"` \| `"agente"` | sim | |
| `texto` | string | sim | Texto puro |
| `tipo` | ver abaixo | só no agente | Ausente ou `null` é tratado como `"final"` |
| `trajetoria` | `Passo[]` | não | Lista vazia ou ausente esconde o "Como cheguei nessa resposta" |
| `uso` | `Uso` | não | Mostrado em letra pequena embaixo da mensagem |
| `confirmacao` | `Confirmacao` \| null | não | Só quando `tipo` é `"confirmacao"` (Sprint 3) |

Valores de `tipo`:
| `tipo` | Quando | Como aparece |
| --- | --- | --- |
| `final` | O agente respondeu (`FINAL`) | Balão normal |
| `pergunta` | O agente usou `PERGUNTAR`. **O turno termina aqui.** A próxima mensagem da pessoa é a resposta | Etiqueta "O agente precisa de uma informação" |
| `bloqueio` (Sprint 3) | Barrado pelas travas da Frente 6 (injeção de instrução, troca de conta bancária) | Balão vermelho com escudo |
| `confirmacao` (Sprint 3) | Ferramenta de escrita aguardando a pessoa | Cartão com os campos e os botões Confirmar / Cancelar |

### 4.6 `RespostaAgente` (resposta de `POST /conversas/{id}/mensagens` e da confirmação)
É a mensagem do agente recém-criada, mas com o texto no campo **`resposta`** em vez de `texto`:
```json
{
  "id": "m-9",
  "resposta": "Para uma fatura de R$ 1.250,00 com 15 dias de atraso:\n• Multa (2%): R$ 25,00\n• Juros (1% ao mês): R$ 6,25\n• Total: R$ 1.281,25",
  "tipo": "final",
  "trajetoria": [ /* Passo */ ],
  "uso": { /* Uso */ },
  "confirmacao": null,
  "criada_em": "2026-11-12T21:06:00-03:00"
}
```
Depois, em `GET /conversas/{id}`, essa mesma mensagem volta como `MensagemAgente` (com `autor: "agente"` e `texto`).
Toda mensagem (aqui, no histórico de `GET /conversas/{id}` e na resposta da confirmação) traz `automacao_id` (`string` ou `null`): a automação criada pelo cartão `criar_automacao` daquela resposta (6.2). Não confundir com o `automacao_id` da conversa (4.3), que é a automação que abriu a conversa.

### 4.7 `Passo` (itens de `trajetoria`, o rastro da KAN-60)
Um objeto por passo do agente (no máximo 8):
```json
{
  "passo": 4,
  "acao": "USAR",
  "alvo": "calcular_multa_atraso",
  "resumo": "'calcular_multa_atraso' executada: sucesso",
  "status": "ok",
  "tipo_erro": null,
  "pensamento": "Vou conferir os parâmetros antes de usar."
}
```
| Campo | Tipo | Obrig. | Observação |
| --- | --- | --- | --- |
| `passo` | inteiro | sim | Começa em 1 |
| `acao` | `"LER"` \| `"USAR"` \| `"PERGUNTAR"` \| `"FINAL"` (Sprint 3: `"BLOQUEIO"` \| `"CONFIRMAR"`) | sim | |
| `alvo` | string | não | Caminho lido (`atendimento/consultar_cliente`) ou ferramenta usada. Vazio no índice e no `FINAL` |
| `resumo` | string | sim | Uma linha. **Nunca** coloque argumentos com dados de cliente nem o resultado da ferramenta aqui |
| `status` | `"ok"` \| `"erro"` \| `"bloqueado"` | sim | `bloqueado` (permissão negada ou trava) aparece em vermelho com cadeado |
| `tipo_erro` | string \| null | não | Os 7 tipos de `ferramentas/base.py` (`parametro_invalido`, `permissao_negada`, `nao_encontrado`, `ferramenta_inexistente`, `ferramenta_inativa`, `integracao_indisponivel`, `erro_interno`) ou `"guardrail"` para as travas da Frente 6 |
| `pensamento` | string | não | O texto de `PENSAMENTO:` do modelo |

**Compatibilidade com o que existe hoje:** o `agente.py` devolve strings no formato
`"Passo 4: USAR -> 'calcular_multa_atraso' executada: sucesso"`. O front também aceita isso
(ele extrai número, ação e resumo da string), então **a Sprint 2 pode sair com strings**.
Uma string com "permissao_negada", "bloqueado" ou "não liberado" vira `status: "bloqueado"`; uma com "erro", "inválid", "invalido" ou "indisponivel" vira `status: "erro"`.

### 4.8 `Uso` (custo de uma resposta)
```json
{ "chamadas_modelo": 5, "tokens_entrada": 7400, "tokens_saida": 410, "latencia_ms": 4300, "custo": 0.078 }
```
Todos inteiros, menos `custo` (reais, simulado). São os mesmos números gravados em `uso_modelo` (somados no turno).

### 4.9 `Confirmacao` (Sprint 3)
```json
{
  "id": "cf-77",
  "ferramenta": "enviar_email",
  "titulo": "Enviar e-mail",
  "campos": [
    { "rotulo": "Para (endereço digitado)", "valor": "contador@escritorio.example" },
    { "rotulo": "Enviado por", "valor": "Conta da plataforma (plataforma@stonelab.test)" },
    { "rotulo": "Assunto", "valor": "Resumo semanal de receita" },
    { "rotulo": "Mensagem", "valor": "Olá, time..." }
  ],
  "situacao": "pendente",
  "expira_em": "2026-11-12T21:21:00-03:00",
  "destinatario_externo": true,
  "exige_endereco_digitado": false,
  "aviso": "O destinatário é um endereço digitado, que não está no cadastro de clientes nem de funcionários. Confira o endereço antes de confirmar..."
}
```
- `campos` é só para mostrar. **Os argumentos reais ficam guardados no back-end**, ligados ao `id`: o front nunca os reenvia.
- `expira_em` (ISO 8601 ou `null`): até quando a prévia vale. Com texto, o cartão mostra "Vale até HH:MM". Com `null`, mostra "Sem prazo para decidir": é o caso das prévias de automação, que esperam a pessoa sem vencer. Sem o campo, o cartão não mostra nada sobre prazo.
- `destinatario_externo` (`bool`, padrão `false`): `true` quando o e-mail vai para um endereço digitado. O cartão mostra o `aviso` em destaque e só habilita "Confirmar e executar" depois de a pessoa marcar "Conferi o destinatário".
- `exige_endereco_digitado` (`bool`, padrão `false`): `true` quando o texto leva dado sensível (ou o assistente leu conteúdo de terceiros há pouco). No lugar da caixa, o cartão mostra um campo "Digite o endereço do destinatário" e só habilita "Confirmar e executar" com o campo preenchido; quem confere o endereço é o back-end. Sempre vem junto de `destinatario_externo: true`.
- `aviso` (texto ou `null`): orientação para mostrar acima dos campos. Em `enviar_email`, o campo "Enviado por" diz de qual conta o e-mail sai (a escolha da pessoa em Conectores).
- Rótulo do botão de confirmar: "Confirmar e criar" quando `ferramenta` é `criar_automacao`; "Enviar" nas três de envio (`enviar_email`, `enviar_mensagem_slack`, `enviar_aviso_telegram`); nas demais, "Confirmar e executar".
- `situacao`: `"pendente"` \| `"aprovada"` \| `"cancelada"`. Depois da decisão, o back-end atualiza a mensagem original, para o histórico (`GET /conversas/{id}`) mostrar "Confirmado por você" ou "Cancelado" no lugar dos botões.

### 4.10 `Ferramenta` (itens de `GET /ferramentas` e de `Ficha.ferramentas`)
```json
{
  "nome": "consultar_transacoes_cliente",
  "area": "financeiro",
  "descricao": "Lista as transações mais recentes de um cliente, com filtro opcional por período.",
  "acesso": "leitura",
  "sensibilidade": "sigilosa",
  "status": "ativa",
  "integracoes": ["sql"],
  "liberada": true,
  "motivo": null
}
```
- Os campos vêm da ficha da ferramenta (`ferramentas/base.py`). `descricao` é a primeira frase útil do `agents.md` (sem os textos `[preencher...]`).
- `liberada` / `motivo` = `governanca.motivo_bloqueio(ferramenta, usuario_camada2)`. Com `liberada: false`, a ferramenta aparece desabilitada e o `motivo` é mostrado ao lado ("Nível insuficiente.", "Área não permitida.").
- `integracoes` é opcional dentro da `Ficha`.

---

## 5. Sprint 2: rotas da demo (KAN-60)

### 5.1 `GET /health`
Sem token. Saída `200`: `{ "status": "ok" }`.

### 5.2 `POST /auth/login`
Sem token.
```json
{ "email": "carla@stonelab.test", "senha": "stone123" }
```
Saída `200`: `{ "token": "eyJhbGciOi...", "tipo": "bearer" }`.
- O front guarda o token no `sessionStorage` (some ao fechar a aba) e logo depois chama `GET /me`.
- Compare o e-mail sem diferenciar maiúsculas e ignorando espaços nas pontas.
- Erro `401`: `{"detail": "E-mail ou senha inválidos."}`. **A mesma mensagem** para e-mail inexistente e senha errada.
- Validade do token: sugestão de 8 horas. Ao expirar, qualquer rota responde `401` e o front volta ao login.

### 5.2a `POST /auth/link` (login por link)
Sem token. A tela de login pede só o e-mail; a pessoa entra pelo link que chega na caixa dela.
```json
{ "email": "ana.lima@stonesim.example" }
```
Saída `202`: `{ "mensagem": "Se o e-mail estiver cadastrado, você vai receber um link de acesso.", "validade_minutos": 15 }`.
- **A mesma resposta** (texto e tempo) para e-mail cadastrado, inexistente ou de funcionário inativo: o trabalho roda depois da resposta.
- O link é `LINK_DE_ACESSO_URL` + `#/login?token=<token>`. Vale 15 minutos (`LINK_DE_ACESSO_MINUTOS`) e uma vez só.
- No máximo 3 links valendo por pessoa; passou disso, o pedido é ignorado em silêncio (mesma resposta `202`).
- O front espera 60 s antes de deixar reenviar.

### 5.2b `POST /auth/link/entrar`
Sem token. O front chama quando abre `#/login?token=...`, e logo tira o token da barra de endereço (`history.replaceState`).
```json
{ "token": "msMhvxzGmbcXN..." }
```
Saída `200`: `{ "token": "eyJhbGciOi...", "tipo": "bearer" }`, o mesmo de 5.2. Depois o front chama `GET /me`.
- Usar o link apaga os outros links da mesma pessoa.
- Erro `401`: `{"detail": "Este link venceu ou já foi usado. Peça um novo."}`. **A mesma mensagem** para link vencido, já usado,
  inventado ou de funcionário desligado depois do pedido. O front mostra a tela "Este link não vale mais".
- Erro `503`: diretório de funcionários fora do ar. O link **continua valendo**; o front oferece "Tentar de novo".

### 5.3 `GET /me`
Saída `200`: um `Usuario` (4.1). Sem `uso_mes` na Sprint 2 está tudo bem.

### 5.4 `GET /agentes`
Saída `200`: `Agente[]` (4.2) com **todos os agentes que a pessoa pode `VER`**, incluindo os desativados.
- `AdminGlobal`: todos. `Supervisor`: os da(s) área(s) dele + onde foi convidado. `Colaborador`: os que criou + onde foi convidado. `GestorDeAcessos`: `[]`.
- Ordem: tanto faz (o front não reordena; sugestão: ativos primeiro, depois por nome).

### 5.5 `GET /agentes/{id}`
Saída `200`: um `Agente`. Erro `404` (`"Agente não encontrado."`) se não existe **ou** a pessoa não pode `VER`.

### 5.6 `GET /conversas`
Saída `200`: `ResumoConversa[]` (4.3), **só as da pessoa logada**, da mais recente para a mais antiga.

### 5.7 `POST /conversas`
```json
{ "agente_id": "ag-atendimento" }
```
Saída `201` (ou `200`): uma `Conversa` (4.4) com `mensagens: []`.
- **Primeira checagem de permissão:** `@exige_permissao(Acao.EXECUTAR)`.
- Erros: `404` se o agente não existe ou a pessoa não pode vê-lo; `403` se pode ver mas não executar
  (ex.: `"Este agente foi desativado e só pode ser consultado."`).

### 5.8 `GET /conversas/{id}`
Saída `200`: uma `Conversa` (4.4) com todas as mensagens, da mais antiga para a mais nova.
Erro `404` se a conversa não existe ou é de outra pessoa (inclusive para o admin: conversa é privada).

### 5.9 `POST /conversas/{id}/mensagens`
```json
{ "texto": "Calcule a multa de R$ 1.250,00 com 15 dias de atraso" }
```
Saída `200`: uma `RespostaAgente` (4.6).

O que o back-end faz, em ordem:
1. Confere se a conversa é da pessoa (`404`) e se ela ainda pode `EXECUTAR` o agente (`403`).
2. Valida `texto`: sem espaços nas pontas, de 1 a 2.000 caracteres (`422`: `"Escreva uma mensagem."` / `"Mensagem muito longa (máximo 2.000 caracteres)."`).
3. (Sprint 3) Confere o limite de gasto: `402` com `{"detail": {"codigo": "limite_atingido", "mensagem": "Você atingiu o limite de gasto do mês. Peça aprovação ao seu gestor para continuar."}}`. Sugestão: o `AdminGlobal` não tem limite.
4. Grava a mensagem da pessoa. Se a conversa não tem `titulo`, usa os primeiros 60 caracteres desse texto.
5. Monta os dois `Usuario` (camadas 1 e 2) e chama o agente com as ferramentas do agente **e o histórico da conversa**.
   Se a mensagem anterior do agente foi `tipo: "pergunta"`, esta mensagem é a resposta a ela.
6. Grava a resposta (`texto`, `tipo`, `trajetoria` em JSONB), as execuções (via `governanca.adicionar_destino`) e o `uso_modelo`.
7. Atualiza `atualizada_em` da conversa e responde.

Erros: `403`, `404`, `422`, `402` (Sprint 3), `503` (uso do modelo não registrado), `504` (`"O modelo não respondeu. Tente de novo."`).
**Uma falha de ferramenta não é erro HTTP:** o agente responde normalmente (`200`) explicando o que deu errado,
e o passo aparece na `trajetoria` com `status: "erro"`.

**Tempo de resposta:** o front espera sem limite, mostrando "pensando". Com o Qwen remoto, uma resposta pode levar dezenas de segundos.
Coloque um timeout no `LLMClient` e devolva `504` se estourar.

### 5.10 `GET /auditoria`
Só o perfil `Auditor`; os outros recebem `403` (`"Acesso negado."`). A própria consulta, permitida ou negada, entra na
trilha com a ação `LER_AUDITORIA`.

Parâmetros opcionais: `id_usuario`, `execucao_id`, `permitido` (`true`/`false`), `limite` (1 a 200, padrão 50) e
`antes_de` (o `id` do último item recebido, para a página seguinte). Valor inválido: `422`.

Saída `200`, do evento mais recente para o mais antigo:
```json
[
  {
    "id": 42,
    "quando": "2026-11-25T15:10:00-03:00",
    "id_usuario": "F0001",
    "acao": "EXECUTAR",
    "alvo": "ag-atendimento",
    "permitido": true,
    "execucao_id": "3f2b9c0e8d1a4f6b9a7c5e2d1b0a9f88"
  }
]
```
`execucao_id` pode ser `null` (ex.: abrir conversa). Nunca há nome de pessoa nem conteúdo.

---

## 6. Sprint 3

### 6.1 Streaming (SSE): mesma rota `POST /conversas/{id}/mensagens`
O front só usa SSE quando aberto com `?sse=1`. Sem isso, espera a resposta inteira (Sprint 2).

Pedido: mesmo corpo, com o cabeçalho `Accept: text/event-stream`. Resposta `200` com `Content-Type: text/event-stream` e eventos separados por linha em branco:
```
event: passo
data: {"passo": 1, "acao": "LER", "alvo": "", "resumo": "índice lido", "status": "ok", "tipo_erro": null}

event: passo
data: {"passo": 2, "acao": "LER", "alvo": "atendimento", "resumo": "'atendimento' lido", "status": "ok", "tipo_erro": null}

event: mensagem
data: {"id": "m-9", "resposta": "...", "tipo": "final", "trajetoria": [...], "uso": {...}, "confirmacao": null, "criada_em": "..."}
```
- `passo`: um `Passo` (4.7) assim que ele acontece. O front mostra os passos ao vivo.
- `mensagem`: a `RespostaAgente` completa (4.6). **Precisa ser o último evento.** Sem ele, o front mostra "A resposta do agente veio incompleta."
- Erro no meio: `event: erro` com `data: {"status": 504, "mensagem": "O modelo não respondeu."}` (pode ter `"codigo"`).
- Cada `data:` em **uma linha só** (JSON sem quebras de linha; `json.dumps` já faz assim).
- Erros antes de começar (`401`, `403`, `404`, `402`, `422`) voltam como resposta HTTP normal, com JSON, sem stream.
- Implementação sugerida: `StreamingResponse` com uma fila; o agente chama um callback a cada passo (o ajuste "`print` vira callback" pedido à Frente 3).

### 6.2 Confirmação de ferramentas de escrita
Quando o agente pede uma ferramenta com `acesso = "escrita"` (menos `solicitar_ferramenta_ausente`), o back-end **não executa**.
Ele guarda os argumentos e responde a mensagem com `tipo: "confirmacao"` e uma `Confirmacao` (4.9) com `situacao: "pendente"`.
O último passo da trajetória é `acao: "CONFIRMAR"`.

#### `POST /conversas/{id}/confirmacoes/{confirmacao_id}`
```json
{ "aprovar": true, "destinatario_conferido": true }
```
- `destinatario_conferido` (`bool`, padrão `false`) é obrigatório quando a `Confirmacao` tem `destinatario_externo: true` e `aprovar` é `true`. Sem ele a resposta é `422` e a prévia continua valendo.
- `endereco_digitado` (`string`, até 254 caracteres, opcional): quando a `Confirmacao` tem `exige_endereco_digitado: true`, ele **substitui** `destinatario_conferido`: precisa ser o endereço do destinatário (não diferencia maiúscula nem espaço nas pontas). Se não confere, `422` e a prévia continua valendo. Exemplo: `{ "aprovar": true, "endereco_digitado": "contador@escritorio.example" }`.
- `true`: executa a ferramenta pelo `catalogo.executar` (que **confere a permissão de novo**) com os argumentos guardados. `false`: não executa nada.
- Muda a `situacao` da confirmação para `"aprovada"` ou `"cancelada"` na mensagem original.
- Saída `200`: uma `RespostaAgente` (4.6) **nova**, com o resultado (`"E-mail enviado para ..."` ou `"Envio cancelado. Nada foi enviado."`) e `confirmacao: null`. O front a acrescenta ao fim da conversa.
- `automacao_id` (`string` ou `null`), só na resposta da confirmação: o id da automação, quando a ação confirmada foi `criar_automacao` e deu certo (6.7). Nas outras ações, e quando a pessoa cancela, vem `null`. Com id, o front mostra o botão "Ver automação" abaixo da resposta, que abre `#/automacoes/<id>`. Com `null`, não mostra o botão. O id fica gravado na mensagem de resultado, então o botão continua no histórico (`GET /conversas/{id}`); se a automação for apagada, o campo volta `null`.
- Erros: `404` (`"Confirmação não encontrada."`), `409` (`"Esta ação já foi confirmada ou cancelada."`), `403` se perdeu acesso ao agente, `422` se faltou `destinatario_conferido` num e-mail para endereço digitado, ou se o `endereco_digitado` não confere. Um e-mail pode ser barrado também pelo teto de envios (5 em 10 minutos, 20 por dia por pessoa): a resposta traz `Nada foi enviado.` e a prévia continua na fila.

### 6.3 `GET /ferramentas`
Saída `200`: `Ferramenta[]` (4.10) com o **catálogo inteiro** (hoje 59, inclusive planejadas e inativas; o mock do front ainda tem a cópia antiga, de 41), cada uma marcada para a pessoa logada.
Erro `403` para `GestorDeAcessos` (`"Seu perfil não usa ferramentas."`).
Usado no seletor "Adicionar ferramentas" da criação guiada.

### 6.4 Criação guiada de agentes (quatro passos: descrever, proposta, testar, publicar)
A pessoa descreve o problema em linguagem comum e a plataforma devolve **o agente pronto**: nome, objetivo, um roteiro de trabalho em linguagem comum (`instrucoes`) e as ferramentas, cada uma com o motivo de ter entrado. Ela edita o que quiser, testa o rascunho de verdade e escolhe quem pode usar.
Um **rascunho** guarda o progresso. É da pessoa que o criou (os outros recebem `404`). Quem escreve a proposta é o modelo; se ele falhar, as regras do catálogo escrevem uma proposta mais simples, no mesmo formato. Perfis que não usam ferramentas (`AdminGlobal`, `Auditor`, `GestorDeAcessos`) recebem `403` em todas as rotas abaixo.

#### Objeto `Rascunho`
```json
{
  "id": "rs_3f9a1c0d2b7e4a65",
  "etapa": "proposta",
  "descricao": "Antes de ligar para um lojista, quero ver o cadastro e os chamados dele...",
  "area": "AtendimentoCliente",
  "perguntas": [],
  "respostas": {},
  "conversa": [],
  "ficha": { /* Ficha */ },
  "mensagem": "Montei o agente. Leia o roteiro, ajuste o que quiser e teste antes de criar.",
  "testado": false,
  "agente_id": null,
  "edicao_de": null,
  "criado_em": "2026-12-08T15:00:00-03:00"
}
```
| Campo | Observação |
| --- | --- |
| `etapa` | `"proposta"` (aberto, sempre com `ficha`) → `"aprovado"` (virou agente; só leitura, qualquer outra rota de escrita responde `409`) |
| `conversa` | Os ajustes em conversa, do mais antigo ao mais novo: `[{"autor": "pessoa" \| "plataforma", "texto": "..."}]`. Cada `POST .../ajustes` acrescenta a fala da pessoa e a resposta da plataforma. Guarda as últimas 20 mensagens; nunca tem dado pessoal (o texto passa pela mesma checagem de CPF, cartão, e-mail e telefone) |
| `edicao_de` | `null` num rascunho que cria agente novo. Num rascunho de edição: `{"agente_id", "nome", "visibilidade": "privado" \| "convidados" \| "publico", "versao", "automacoes_suas", "mudancas": [...]}`. `versao` é a que o agente tem agora (0 se ele nunca foi editado e não tem histórico); `automacoes_suas` conta só as automações ativas da própria pessoa com este agente; `mudancas` lista, em frases, o que muda se a edição for salva agora (`nome trocado para "X"`, `objetivo reescrito`, `X entrou na ficha`, `X saiu da ficha`, `roteiro reescrito`) e vem vazia enquanto nada mudou |
| `perguntas` | Quase sempre `[]`. O modelo só pergunta quando falta algo que muda a escolha das ferramentas (no máximo 2). Depois de respondidas, volta a `[]` |
| `respostas` | `{id_pergunta: valor}`, acumulando o que já foi respondido |
| `ficha` | Sempre presente: a proposta já nasce pronta, mesmo com pergunta pendente |
| `mensagem` | Texto do assistente no topo (o que foi montado, o que mudou depois de um ajuste, o que ficou de fora). Pode ser `null` |
| `testado` | `true` depois de uma simulação **da ficha de agora**. Qualquer mudança na ficha volta para `false` |
| `agente_id` | Preenchido quando `etapa` vira `"aprovado"` |

#### Objeto `Pergunta`
```json
{
  "id": "alvo",
  "texto": "O agente atende lojistas de qual porte?",
  "multipla": false,
  "opcoes": [
    { "valor": "pme", "rotulo": "Pequenas e médias" },
    { "valor": "chave", "rotulo": "Contas-chave" }
  ],
  "sugestao": null
}
```
- `multipla: true` → caixas de marcar, e a resposta é uma **lista** de `valor`. `false` → botões de opção, e a resposta é **um** `valor` (string). Só perguntas de múltipla escolha, de 2 a 6 opções.
- `sugestao`: o que já vem marcado (lista se `multipla`, string se não; pode ser `null`).

#### Objeto `Ficha`
```json
{
  "nome": "Assistente de Cadastro",
  "objetivo": "Consultar o cadastro do lojista e listar os chamados dele.",
  "area": "AtendimentoCliente",
  "instrucoes": "1. Peça o código do lojista.\n2. Consulte o cadastro.\n3. Liste os chamados e responda curto.",
  "ferramentas": [ /* Ferramenta (4.10) + "por_que" */ ],
  "removidas": [
    { "nome": "listar_faturas_em_atraso", "descricao": "Lista as faturas em atraso.", "motivo": "O seu cargo não usa dados financeiros." }
  ],
  "risco": "medio",
  "usos_mes_estimados": 50,
  "custo_estimado_mes": 2.75,
  "economia_horas_mes": 13,
  "permissoes": {
    "ok": true,
    "avisos": [
      { "nivel": "info", "texto": "Usa dados pessoais ou sigilosos: CPF, cartão e dados bancários são mascarados antes de chegar ao modelo." }
    ]
  }
}
```
| Campo | Regra |
| --- | --- |
| `instrucoes` | O roteiro do agente: texto puro, de 3 a 7 passos numerados, até 2.000 caracteres. É o "workflow" que a pessoa edita. **Não dá permissão a nada**: o catálogo confere o cargo de quem usa o agente a cada chamada, e as regras da plataforma vêm depois do roteiro no prompt |
| `ferramentas` | Objetos completos (4.10) mais `por_que` (uma frase do motivo de a ferramenta ter entrado, ou `null`). Sempre termina com `solicitar_ferramenta_ausente` |
| `removidas` | Até 3 ferramentas que combinavam com a descrição, mas que o cargo da pessoa não usa. `motivo` está em português simples. Só informa: não entra na ficha |
| `risco` | `"alto"` se tem ferramenta de escrita (a `solicitar_ferramenta_ausente` não conta); senão `"medio"` se tem sensibilidade `pessoal` ou `sigilosa`; senão `"baixo"` |
| `usos_mes_estimados` | Começa em 50. A pessoa muda na tela de publicar (de 1 a 1.000) |
| `custo_estimado_mes` | `usos × custo de um uso`. Um uso tem 4 + número de ferramentas (sem a `solicitar_ferramenta_ausente`) passos, no máximo o teto do motor (`MAX_PASSOS`, 50; com as 20 ferramentas que a ficha aceita são 24), e cada passo gasta 3.100 tokens (medido com o Qwen3 em 08/12), dos quais 100 são de saída (estimativa). Entrada e saída são cobradas pelo seu preço, o de `registro.custo_simulado` (`criacao_de_agentes.custo_por_uso`) |
| `economia_horas_mes` | `usos × 15 minutos ÷ 60`, arredondado |
| `permissoes.avisos[].nivel` | `"erro"`: ferramenta não liberada para a pessoa. `"aviso"`: ferramenta `planejada` ou `inativa`. `"info"`: escrita pede confirmação; dados sensíveis são mascarados |
| `permissoes.ok` | `true` só se **todas** as ferramentas estão `liberada`. Com `false`, o front bloqueia "Criar agente" |

Todo texto que a pessoa escreve (descrição, nome, objetivo, roteiro, ajuste, exemplo) é conferido: CPF, cartão, e-mail e telefone dão `422`. O código de lojista (`M00001`) pode.

#### Rotas da criação guiada
Todas devolvem o `Rascunho` atualizado, menos `simulacao` e `aprovar`.

| Rota e corpo | Passo | O que faz | Erros |
| --- | --- | --- | --- |
| `POST /rascunhos` `{"descricao": "..."}` | 1 | Cria o rascunho (`201`) com a proposta pronta. Mínimo de 15 e máximo de 2.000 caracteres | `422`; `403` para quem não usa ferramentas |
| `GET /rascunhos/{id}` | | Retoma um rascunho (o id fica na URL do front: `#/criar/rs_3f9a...`) | `404` |
| `POST /rascunhos/{id}/respostas` `{"respostas": {"alvo": "pme"}}` | 2 | Junta as respostas e escreve a proposta de novo com elas. `perguntas` volta a `[]` | `404`; `409` se já virou agente; `422` com opção que não existe na pergunta |
| `POST /rascunhos/{id}/ajustes` `{"texto": "sempre pergunte o código do lojista"}` | 2 | Ajuste em linguagem simples, em conversa. Devolve a ficha nova, a `conversa` com mais uma troca e a `mensagem` (a última fala da plataforma): o que mudou (a frase do modelo e, depois, `Mudou: ...` com o que de fato mudou na ficha), ou uma pergunta quando o pedido é só uma reclamação ("ficou ruim"), com a ficha igual. O modelo recebe as últimas 6 mensagens, para "não, o outro" fazer sentido. Até 500 caracteres | `404`; `409`; `422` |
| `PATCH /rascunhos/{id}` `{"ficha": {"nome": "...", "objetivo": "...", "instrucoes": "...", "ferramentas": ["consultar_cliente"], "usos_mes_estimados": 80}}` | 2 e 4 | Edição direta pela tela. Todos os campos são opcionais; `ferramentas` é uma lista de **nomes** e substitui a lista inteira (a `solicitar_ferramenta_ausente` é mantida). Ferramenta nova tem que existir e estar liberada para a pessoa | `404`; `409`; `422` |
| `POST /rascunhos/{id}/simulacao` `{"exemplo": "Veja o cadastro do lojista M00001"}` | 3 | Roda o rascunho de verdade, com o roteiro, as ferramentas da ficha e as permissões de quem criou. **Só leitura e cálculo: ferramentas de escrita não executam.** Marca `testado: true`. Deixa o evento `SIMULAR` na auditoria e o uso em `uso_modelo` | `404`; `409`; `422`; `503` se o registro falhar; `504` se o modelo não responder |
| `POST /rascunhos/{id}/aprovar` `{"visibilidade": "privado"}` | 4 | Cria o agente (`201`): dono = quem criou, área = a da pessoa, `ativo: true`. Grava a versão 1 em `agente_historico` e o evento `CRIAR` na auditoria. `visibilidade`: `"privado"` (padrão) ou `"publico"` (todos os funcionários das duas áreas). Convidados virão com a rota de convites | `404`; `409` se `"publico"` sem `testado: true` ou se já virou agente; `403` se `permissoes.ok` for falso; `422` com outra `visibilidade` |

#### Editar um agente que já existe
O mesmo rascunho serve: a pessoa abre uma edição, muda a ficha (cartões do roteiro, ferramentas, conversa), testa com a `simulacao` e salva. O agente só muda em `salvar`; até lá o rascunho é uma cópia de trabalho. `ajustes`, `PATCH` e `simulacao` funcionam como na criação. `etapa` fica `"proposta"` até salvar e vira `"aprovado"` depois (`agente_id` = o agente editado).

| Rota e corpo | O que faz | Erros |
| --- | --- | --- |
| `POST /agentes/{id}/edicao` | Abre uma edição (`201`) e devolve o `Rascunho` com a ficha atual do agente e `edicao_de` preenchido. Não muda nada no agente. O agente de exemplo, sem roteiro, abre com o roteiro vazio. A lista `acoes` de `GET /agentes` diz se o botão Editar aparece (`"EDITAR"`) | `404` (não existe ou a pessoa não o vê); `403` (vê, mas não edita; perfil sem ferramentas); `409` agente desativado |
| `POST /rascunhos/{id}/salvar` | Grava a versão nova (`200`) e devolve o `Agente` (4.2). Escreve nome, objetivo, roteiro e ferramentas, grava a linha em `agente_historico` (`versao` = a de partida + 1, `motivo` `"edicao"`) e o evento `EDITAR` na auditoria. Dono e visibilidade não mudam. Agente `convidados` ou `publico` só salva se `testado: true` | `404`; `403` (sem `EDITAR`, ou ferramenta da ficha que o cargo não usa); `409` (rascunho de agente novo, edição já salva, agente desativado, agente editado por outra pessoa depois que a edição abriu, agente aberto sem teste); `422` (nome, objetivo ou roteiro vazio; nada mudou) |

`POST /rascunhos/{id}/aprovar` num rascunho de edição responde `409` ("Use Salvar nova versão"). Duas edições abertas do mesmo agente: a primeira a salvar vence e a outra recebe `409` e abre de novo. Quem tem automação com o agente não precisa fazer nada: a próxima execução já usa o roteiro novo.

Saída da `simulacao`:
```json
{ "resposta": "...", "tipo": "final", "trajetoria": [ /* Passo */ ], "uso": { /* Uso */ }, "simulacao": true }
```
Saída do `aprovar`: o `Agente` criado (4.2). O front mostra "Conversar agora", que abre uma conversa com ele (`POST /conversas`). O roteiro (`instrucoes`) **não** aparece no `Agente`: só quem cria o agente o vê, no rascunho.

Tabelas: `rascunhos` (JSONB para `perguntas`, `respostas`, `conversa` e `ficha`; `agente_origem_id` e `agente_versao_base` quando é uma edição), `agente_historico` (uma linha por versão do agente) e a coluna `agentes.instrucoes`. O roteiro entra no prompt do agente tanto no chat quanto nas automações.

### 6.5 Monitoramento
O **escopo** é decidido pelo back-end a partir do perfil:
| Perfil | `escopo` | `rotulo_escopo` | O que entra |
| --- | --- | --- | --- |
| `Colaborador` | `"pessoal"` | `"Seu uso"` | Só o uso da própria pessoa |
| `Supervisor` | `"area"` | `"Agentes da sua área"` | Uso dos agentes da(s) área(s) dele, por qualquer pessoa |
| `AdminGlobal` | `"plataforma"` | `"Toda a plataforma"` | Tudo |
| `Auditor` | `"pessoal"` | `"Seu uso"` | Não usa agentes: a tela vem zerada |
| `GestorDeAcessos` | | | `403` em todas as rotas de monitoramento |

As três primeiras rotas aceitam `?dias=7` ou `?dias=30` (padrão 30). O período vai de hoje (inclusive) até `dias - 1` dias atrás.
Fontes: `uso_modelo` (tokens, latência, custo), `execucoes_ferramenta` e `mensagens` (execuções e erros) e `automacoes` (pausas). Tudo é calculado na hora, sem tabela própria (`eventos_erro` ficou para a Sprint 3), então os números crescem sozinhos com o uso. Os dias são os de Brasília.
**Uma execução = uma mensagem respondida pelo agente.** Ela conta como erro se alguma ferramenta falhou (`tipo_erro` diferente de `null` e de `permissao_negada`) ou se o modelo não respondeu (`motivo = "modelo_indisponivel"`). Os outros limites do turno (`max_passos`, `repeticao`, `tempo`) são alertas de aviso, não erro.
**Privacidade:** só contagens, tempos, tokens e nomes de agente. Nunca texto de conversa, argumento de ferramenta nem dado de lojista. O uso de um agente privado de outra pessoa entra nos **totais** do `Supervisor` e do `AdminGlobal`, mas o agente só aparece **com nome** em `/agentes` e `/alertas` se a pessoa pode `VER` esse agente.

#### `GET /monitoramento/resumo`
```json
{
  "escopo": "pessoal",
  "rotulo_escopo": "Seu uso",
  "dias": 30,
  "gasto_mes": 57.5,
  "limite_mes": 70.0,
  "custo_periodo": 154.4,
  "execucoes": 437,
  "erros": 39,
  "taxa_erro": 0.089,
  "chamadas_modelo": 2137,
  "tokens_entrada": 2900000,
  "tokens_saida": 184081,
  "latencia_media_ms": 1124,
  "aviso_custo": "Valores aproximados: o modelo roda em servidor próprio, então o custo é simulado (R$ 5 por milhão de tokens de entrada e R$ 25 por milhão de saída) a partir dos tokens que o servidor informa em cada chamada."
}
```
- `gasto_mes` e `limite_mes` são **sempre da pessoa** (o limite é por pessoa, no mês corrente). O resto é do escopo e do período. `limite_mes` é `null` para quem não tem limite.
- **O custo é uma aproximação.** O modelo é local, então não há cobrança: `custo = tokens_entrada × R$ 5 ÷ 1.000.000 + tokens_saida × R$ 25 ÷ 1.000.000`, com a saída 5 vezes mais cara que a entrada, como no mercado (os preços são os de lista do Haiku 4.5, a R$ 5 por dólar; motivos em `docs/monitoramento-custo-dos-tokens.md`). Os tokens vêm do servidor do modelo (`prompt_eval_count` e `eval_count`). `aviso_custo` traz o texto que a tela mostra perto dos valores (a tela tem um texto de reserva se ele faltar).
- Valores em R$ com até 4 casas: uma conversa custa frações de centavo. A tela mostra 4 casas abaixo de R$ 1.
- `taxa_erro = erros / execucoes` (0 se não houve execução). `latencia_media_ms` = média por chamada ao modelo.

#### `GET /monitoramento/uso-diario`
**Exatamente um item por dia do período, inclusive dias sem uso (com zeros)**, do mais antigo ao mais novo:
```json
[
  { "dia": "2026-11-11", "custo": 0, "execucoes": 0, "erros": 0, "tokens": 0 },
  { "dia": "2026-11-12", "custo": 1.89, "execucoes": 17, "erros": 2, "tokens": 98000 }
]
```
`tokens` = entrada + saída. O gráfico usa `custo`; a tabela alternativa mostra todos os campos.

#### `GET /monitoramento/agentes`
Um item por agente com uso no período, do mais usado ao menos usado:
```json
[
  {
    "agente_id": "ag-atendimento",
    "nome": "Assistente de Atendimento",
    "area": "AtendimentoCliente",
    "ativo": true,
    "execucoes": 636,
    "taxa_sucesso": 0.94,
    "latencia_media_ms": 1100,
    "tokens": 3100000,
    "custo": 31.2,
    "ultimo_uso": "2026-11-12",
    "saude": "saudavel"
  }
]
```
`saude`: `"inativo"` se o agente está desativado; senão `"critico"` se a taxa de erro passa de 15%, `"atencao"` se passa de 6%, e `"saudavel"` nos outros casos.

#### `GET /monitoramento/alertas`
Sem `?dias`. Lista de alertas ativos, os mais graves e recentes primeiro. **Falhas repetidas viram um alerta só**, com `ocorrencias` somando
(conteúdo pedido pela QA no slide 41: agente, falha, etapa, horário, o que fazer).
```json
[
  {
    "id": "al-1",
    "nivel": "erro",
    "agente": { "id": "ag-cobranca", "nome": "Cobrança e Multas" },
    "falha": "integracao_indisponivel em consultar_transacoes_cliente (core de pagamentos fora do ar)",
    "etapa": "Passo 4: USAR consultar_transacoes_cliente",
    "quando": "2026-11-12T09:41:00-03:00",
    "ocorrencias": 3,
    "o_que_fazer": "Aguardar o core voltar. O agente avisou o usuário e seguiu com o restante do pedido."
  },
  {
    "id": "al-limite",
    "nivel": "aviso",
    "agente": null,
    "falha": "Gasto do mês em 82% do seu limite",
    "etapa": "Limite de gasto",
    "quando": "2026-11-12T10:00:00-03:00",
    "ocorrencias": 1,
    "o_que_fazer": "Acompanhe o gasto até o fim do mês. Nesta versão o limite é só um aviso: nada é bloqueado."
  }
]
```
- `nivel`: `"erro"` \| `"aviso"` \| `"info"`.
- `agente: null` para alertas da própria conta: gasto do mês (`"aviso"` a partir de 80%, `"erro"` em 100%, `id: "al-limite"`) e automação pausada por falhas seguidas, perda de acesso ou agenda perdida.
- De onde vêm: falha de ferramenta (`erro` para `integracao_indisponivel` e `erro_interno`, `aviso` para ferramenta inativa, inexistente ou parâmetro inválido, `info` para `nao_encontrado`), turno que terminou em limite (`modelo_indisponivel` é `erro`; `tempo`, `max_passos` e `repeticao` são `aviso`), automação pausada e limite de gasto. `permissao_negada` nunca vira alerta.
- Janela: as falhas das últimas 24 horas; o limite de gasto e as automações pausadas mostram o estado de agora. No máximo 50 alertas, os mais graves e recentes primeiro.
- Quem vê: `Colaborador` → alertas dos agentes **que criou** + os da própria conta; `Supervisor` → os agentes da área que ele pode ver e os que criou; `AdminGlobal` → os agentes que pode ver (nunca um privado de outra pessoa).
- O Painel também chama esta rota (para o contador de alertas), mas funciona sem ela.

### 6.6 Conectores (as contas de cada pessoa)
A tela **Conectores** (`#/conectores`) mostra as contas externas que cada pessoa liga (cada uma com o próprio token, cifrado no
servidor), o estado das integrações da plataforma e os sistemas da Stone simulados. **Token, senha e chat nunca saem do
back-end:** as respostas só trazem o nome da conta (e-mail ou rótulo), a data e o que a conta permite.

Regras de perfil: `GestorDeAcessos` recebe `403` em tudo. `AdminGlobal` e `Auditor` veem só `plataforma` e `internos` (e as demais rotas
respondem `403`). `Colaborador` e `Supervisor` ligam as próprias contas. Sem a chave de cifra no servidor (`armazenamento_ativo: false`),
as rotas de ligar respondem `503` e os cartões vêm sem ações.

#### `GET /conectores`
```json
{
  "armazenamento_ativo": true,
  "suas_contas": [
    {
      "nome": "google_agenda",
      "rotulo": "Google Agenda",
      "descricao": "Lê a sua agenda e, se você permitir, cria eventos.",
      "estado": "conectado",
      "conta": "carla@stonelab.test",
      "desde": "2026-12-02T14:05:00+00:00",
      "acesso": { "leitura": true, "escrita": false },
      "saude": "ok",
      "acoes": ["permitir_escrita", "desconectar"],
      "ferramentas": [{ "nome": "listar_eventos_agenda", "descricao": "...", "liberada": true }],
      "ferramentas_liberadas": 1
    }
  ],
  "plataforma": [
    { "nome": "apis_publicas", "rotulo": "APIs públicas (CEP e câmbio)", "estado": "conectado", "modo": "real", "saude": "sem_chamadas",
      "servicos": [{ "nome": "viacep", "saude": "sem_chamadas" }], "ferramentas": [], "ferramentas_liberadas": 0 }
  ],
  "internos": [ { "nome": "crm", "rotulo": "CRM de atendimento", "estado": "conectado", "modo": "simulado", "saude": "ok", "servicos": [], "ferramentas": [], "ferramentas_liberadas": 0 } ],
  "envio_de_email": {
    "preferencia": "plataforma",
    "opcoes": [ { "valor": "plataforma", "rotulo": "Conta da plataforma", "pronta": true }, { "valor": "gmail", "rotulo": "Gmail", "pronta": false } ]
  }
}
```
- `provedores_smtp` (só para quem liga contas): `[{ "id": "gmail", "nome": "Gmail", "dominios": ["gmail.com", "googlemail.com"], "aviso": null }]`. A tela reconhece o domínio do e-mail por ela e mostra o passo a passo da senha de app do `id`; `aviso` preenchido (Outlook e Hotmail) é o que dizer à pessoa em vez de pedir a senha. Nunca traz servidor nem porta.
- `suas_contas` vem na ordem fixa `gmail`, `google_agenda`, `google_drive`, `outlook`, `microsoft_calendario`, `onedrive`, `slack`, `jira`, `smtp_proprio`, `telegram` (um cartão por serviço, não por provedor). Vazia para `AdminGlobal` e `Auditor`, que também não recebem `envio_de_email`.
- `estado`: `"conectado"` \| `"disponivel"` (dá para conectar) \| `"nao_configurado"` (a plataforma ainda não liberou o serviço: mostrar "Ainda não configurado pela plataforma", sem botão).
- `acoes` (o que a tela pode oferecer agora): `conectar`, `conectar_com_escrita`, `conectar_com_leitura_de_emails` (só o Gmail), `permitir_escrita`, `permitir_leitura_de_emails` (só o Gmail), `conectar_com_acessos` e `permitir_acessos` (só o Slack, ver `acessos_opcionais`), `desconectar`, `configurar` (SMTP), `vincular` (Telegram). Quando vem alguma das ações `conectar_com_...` junto de `conectar`, a tela abre um quadro com uma caixa desmarcada para cada uma ("Também permitir criar e editar", "Também permitir ler meus e-mails") antes de chamar `GET /conectores/{nome}/autorizar?escrita=true|false&leitura_de_emails=true|false`. Vazia quando não há o que fazer (serviço em modo de demonstração, sem armazenamento).
- `acesso`: o que a conta permite. Cartões só de envio (Outlook, Slack, SMTP, Telegram) têm apenas `escrita`. O Gmail também tem `leitura: true` quando a pessoa permitiu ler a caixa de entrada; sem isso, a ferramenta `buscar_emails_gmail` não aparece como liberada.
- `acessos_opcionais` (só nos cartões que têm, hoje o Slack): `[{ "chave": "ler_e_reagir", "rotulo": "Também permitir ler e reagir às mensagens dos canais liberados", "dica": "...", "permitido": false }]`, na ordem `ler_e_reagir`, `criar_canais`. `rotulo` é o texto da caixa; `permitido` diz se a pessoa já deu esse acesso. `conectar_com_acessos` (junto de `conectar`) abre o quadro com uma caixa por acesso; `permitir_acessos` aparece no cartão conectado que ainda não tem todos e abre o mesmo quadro com os já permitidos marcados e travados. Quem tem `ler_e_reagir` passa a ter `acesso.leitura: true`. `ferramentas[].liberada` fica `false` nas ferramentas de um acesso que a pessoa não deu.
- `saude` de integração: `ok`, `sem_chamadas`, `pausada`, `indisponivel`, `configuracao_invalida` ou `desligada`. `null` no SMTP próprio, que é da pessoa.
- `ferramentas[].liberada`: a ferramenta passa na governança **e** a conta da pessoa permite (as de escrita pedem o acesso de escrita). Em cartão não conectado nenhuma está liberada.
- `plataforma` traz as integrações que ninguém liga (e-mail da plataforma, leitura de e-mail, APIs públicas); `internos`, os sistemas simulados da Stone. As duas listas são só para leitura.

#### `GET /conectores/{nome}/autorizar?escrita=true|false&leitura_de_emails=true|false&acessos=chave1,chave2`
Saída `200`: `{ "url": "https://..." }`, o endereço da tela de consentimento do serviço. O front faz `location.assign(url)`.
`escrita=true` soma os acessos de escrita do cartão e `leitura_de_emails=true`, o de ler a caixa de entrada (só o Gmail); os dois valem `false` por padrão. `acessos` é a lista, separada por vírgula, das `chave` de `acessos_opcionais` que a pessoa marcou (só letras minúsculas e `_`, até 120 caracteres; vazio por padrão). Reconectar para somar um acesso mantém os que a pessoa já tinha. Erros: `404` (conta que não existe ou que não usa OAuth), `403` (perfil), `422` (o cartão não tem esse acesso, por exemplo `leitura_de_emails=true` ou uma chave desconhecida em `acessos` no Slack),
`503` (sem chave de cifra, ou serviço ainda não liberado pela plataforma), `409` (serviço em modo de demonstração, ou já conectado com esse acesso).

#### `GET /conectores/retorno/{provedor}` (sem Bearer)
Para onde Google, Microsoft, Slack e Atlassian devolvem a pessoa (`provedor`: `google_workspace`, `microsoft_365`, `slack`, `jira`). A pessoa vem do `state`
(aleatório, uso único, 10 minutos). A resposta é sempre um `302` para `FRONT_URL/#/conectores?conectado=<conta>` ou `?erro=<código>`;
só o nome da conta ou o código vão na URL. Códigos: `pedido_invalido`, `recusado`, `erro_do_provedor`, `autorizacao_recusada`,
`configuracao`, `servico_indisponivel`, `indisponivel`, `site_nao_encontrado`. O front lê a query do hash, mostra o aviso e limpa a URL.

#### `DELETE /conectores/{nome}`
Saída `200`: `{ "nome": "google_agenda", "estado": "disponivel" }`. Tira só os acessos deste cartão; sendo o último do provedor, revoga e esquece a conta toda.
Erros: `404`, `403`, `409` (`"Esta conta não está conectada."`), `503`.

#### `POST /conectores/smtp`
```json
{ "usuario": "<e-mail de um provedor conhecido>", "senha": "<senha de app>" }
```
Com o e-mail de um provedor conhecido (Gmail, Yahoo, iCloud), só `usuario` e `senha` bastam: o servidor, a porta e a segurança vêm do domínio. Para outro domínio, o corpo leva também `host`, `porta` e `seguranca` (os três juntos):
```json
{ "host": "smtp.empresa.example", "porta": 587, "seguranca": "starttls", "usuario": "carla@stonelab.test", "senha": "<senha de app>", "remetente": "" }
```
`seguranca`: `starttls` \| `ssl`. `remetente` é opcional (padrão: o `usuario`). A senha do Gmail pode vir em blocos com espaços (como o Google a mostra): o back-end tira os espaços. O back-end testa o login sem enviar nada e guarda os dados cifrados.
Saída `200`: `{ "nome": "smtp_proprio", "estado": "conectado", "conta": "carla@stonelab.test" }`. **A senha nunca volta** e não vai a log nem a mensagem de erro.
Erros: `422` (dados inválidos; domínio fora da lista e sem servidor informado; Outlook/Hotmail, que a Microsoft não aceita mais com senha, nem a de app, no SMTP: a mensagem manda usar o conector Outlook; servidor de rede privada; porta fora de 465/587/2525), `429` (mais de 5 tentativas em 10 minutos), `502` (o servidor não respondeu), `503`.

#### `PUT /conectores/preferencias`
Corpo `{ "envio_de_email": "plataforma" | "smtp_proprio" | "gmail" | "outlook" }`. Saída `200`: o objeto `envio_de_email` de `GET /conectores`.
`409` se a forma ainda não está pronta (conta não conectada). O back-end nunca troca a forma em silêncio: com a forma escolhida sem conta,
o `enviar_email` recusa e diz para a pessoa conectar a conta ou escolher outra.

#### `POST /conectores/telegram/vincular` e `POST /conectores/telegram/conferir`
`vincular` → `{ "link": "https://t.me/<bot>?start=<código>", "expira_em": "..." }` (vale 10 minutos; `409` se já vinculado).
`conferir` → `{ "vinculado": true, "conta": "...", "aviso": null }`; sem o código no bot ainda, `vinculado: false` e `aviso` com a orientação.

---

### 6.7 Automações (agentes que rodam sozinhos, na agenda da pessoa)
A tela **Automações** (`#/automacoes`) guarda pedidos que um agente executa sozinho, num horário. Cada execução abre uma conversa
(`origem: "automacao"`, 4.3) com as permissões de quem criou. Sem a pessoa olhando, o agente só lê e prepara: envio ou alteração
vira prévia (4.9) **sem prazo**, e pergunta fica esperando. Tudo o que espera a pessoa aparece em "Aguardando você", sem vencer.

Telas e caminhos do front (todos com hash):
- `#/automacoes`: a lista (uma linha por automação, só nome, resumo e situação), a caixa "Aguardando você", a faixa das pausadas por problema e as sugestões. Sem nenhuma automação, o estado vazio mostra duas saídas: "Conversar para criar" e "Configurar manualmente". O botão "Nova automação" tem as mesmas duas.
- `#/automacoes/<id>`: o detalhe (resumo, instrução, agenda, saúde, histórico, Rodar agora, pausar e retomar, Editar, Apagar). `?salva=1` mostra o aviso "Automação salva" depois de criar ou editar.
- `#/automacoes/nova`: o formulário. `?sugestao=<id>` abre o formulário já preenchido com uma sugestão (o front busca a lista em `GET /automacoes/sugestoes` e procura o `id`). O atalho "Descrever em uma frase" usa `POST /automacoes/interpretar`.
- `#/automacoes/<id>/editar`: o mesmo formulário, com os valores da automação.
- "Conversar para criar" abre `#/chat/novo/<id do agente geral>?texto=Quero criar uma automação: `: uma conversa nova com o agente geral e a caixa de texto já preenchida, **sem enviar**. O parâmetro `texto` é só do front, não existe na API. O agente geral é o que tem `dono.id == "plataforma"` em `GET /agentes` (4.2: `area: null`). Sem ele na lista, o front usa o primeiro agente ativo que a pessoa pode executar (`criar_automacao` vale em qualquer conversa); sem nenhum, mostra o aviso "Você ainda não pode usar nenhum agente...".

Regras de perfil: só quem usa ferramentas (`Colaborador` e `Supervisor`). `AdminGlobal`, `Auditor` e `GestorDeAcessos` recebem `403`
em todas as rotas e não veem o item no menu. A automação é sempre da pessoa do token: a de outra pessoa responde `404`. O limite é de
10 automações ativas por pessoa (`422` ao criar ou reativar a 11ª). Três execuções que falham em sequência pausam a automação.
Horas e dias valem no fuso de Brasília.

#### Objeto `Automacao`
```json
{
  "id": "au_01", "nome": "Cobrança de segunda", "agente_id": "ag-cobranca", "agente_nome": "Cobrança e Multas",
  "instrucao": "Liste as faturas em atraso da minha carteira e some o valor devido.",
  "frequencia": "semanal", "dias_semana": [0], "hora": "09:00", "data": null,
  "agenda_texto": "Toda segunda às 09:00",
  "ativa": true, "motivo_pausa": null, "falhas_seguidas": 0,
  "proxima_execucao": "2026-12-14T09:00:00-03:00",
  "ultima_execucao": { "id": "ae_07", "situacao": "concluida", "inicio": "2026-12-07T09:00:00-03:00", "conversa_id": "cv-81" },
  "pendencias": 0,
  "criada_por": "tela",
  "envio": {
    "sozinho": false, "liberar_texto_de_terceiros": false,
    "resumo": "Na sua fila, para você enviar, por e-mail para p***@gmail.com",
    "destinos": [{ "ferramenta": "enviar_email", "destino_exibido": "p***@gmail.com" }]
  },
  "criada_em": "2026-11-23T15:10:00-03:00"
}
```
- `frequencia`: `"diaria"` \| `"dias_uteis"` \| `"semanal"` \| `"uma_vez"`. `dias_semana`: números de 0 (segunda) a 6 (domingo); só vale em `"semanal"` (ao menos um dia) e vem `[]` nas outras. `hora`: `"HH:MM"`. `data`: `"AAAA-MM-DD"` (dia no horário de Brasília), obrigatória em `"uma_vez"` e `null` nas outras.
- **Execução única (`"uma_vez"`)**: roda uma vez, na `data` e `hora`, e não se repete. Na criação ou ao ativar, o horário precisa estar ao menos 1 minuto à frente (`422` com a mensagem em português se não estiver). Ao rodar, a automação fica `ativa: false` com `motivo_pausa: "concluida"`. Se a API estava fora do ar no horário, ela ainda roda até 24 horas depois; passando disso, fica `ativa: false` com `motivo_pausa: "perdida"` e não roda. Nenhum dos dois é falha nem vira faixa na lista; o detalhe troca "Retomar" por "Agendar de novo" (abre a edição, com outra data). Não há aviso novo: o resultado fica no histórico e no selo da automação.
- `agenda_texto`: a agenda em português, pronta para mostrar ("Todo dia às 09:00", "Dias úteis às 08:30", "Toda segunda e quinta às 09:00"). O front também monta esse texto enquanto a pessoa edita o formulário, com a mesma regra; se os dois divergirem, vale o do back-end depois de salvar.
- `ativa` e `motivo_pausa`: com `ativa: false`, `motivo_pausa` é `"manual"` (a pessoa pausou), `"falhas_seguidas"` ou `"sem_acesso"` (perdeu o acesso ao agente), ou, só na execução única, `"concluida"` ou `"perdida"`. Os dois do meio viram faixa vermelha na lista. Com `ativa: true`, é `null`.
- `proxima_execucao`: ISO 8601 com `-03:00`, ou `null` se pausada.
- `ultima_execucao`: `null` se nunca rodou. `situacao` como em `ExecucaoAutomacao`.
- `pendencias`: quantas execuções esperam resposta ou decisão da pessoa (inclui a da `ultima_execucao`, se for o caso).
- `criada_por`: `"tela"` (formulário) ou `"chat"` (ferramenta `criar_automacao`, abaixo). Com `"chat"`, a lista escreve "Criada pelo chat" na linha de resumo e o detalhe mostra o selo.
- `envio`: para onde o resultado vai, ou `null` (a automação só deixa o resultado numa conversa). Até 10 destinos por automação, de formas diferentes ou da mesma forma (dois e-mails, dois canais do Slack), sem repetir nenhum. Cada destino recebe uma mensagem por execução.
  `destinos[].ferramenta` é `"enviar_email"`, `"enviar_mensagem_slack"` ou `"enviar_aviso_telegram"`. `destino_exibido` é o que a tela mostra: o e-mail **sempre mascarado**
  (a API nunca devolve o endereço inteiro, nem na lista, nem no detalhe). Em Slack e Telegram vem também `destino`, o apelido do canal ou chat, para o formulário marcar a escolha.
  `sozinho: false` deixa cada envio na caixa "Aguardando você" para a pessoa conferir e enviar; `true` envia sem ninguém, só nas execuções da agenda e só para os destinos fixados (no máximo uma mensagem por destino).
  `liberar_texto_de_terceiros` só vale com `sozinho: true`. `resumo` é a frase pronta para a tela.
- Custo, retorno e tempo economizado **não existem** na automação (`custo`, `retorno` e `minutos_economizados` saíram; o Monitoramento cuida de custo). O front não mostra nem envia nenhum dos três.

#### Objeto `ExecucaoAutomacao`
```json
{
  "id": "ae_07", "automacao_id": "au_01", "conversa_id": "cv-81",
  "origem": "agenda", "situacao": "concluida", "motivo": null,
  "inicio": "2026-12-07T09:00:00-03:00", "fim": "2026-12-07T09:00:08-03:00"
}
```
- `origem`: `"agenda"` \| `"manual"` (Rodar agora).
- `situacao`: `"rodando"`, `"concluida"`, `"sem_novidades"` (o agente respondeu que não havia nada a relatar), `"aguardando_voce"` (pergunta ou prévia esperando), `"falhou"` ou `"negada"` (sem acesso na hora de rodar).
- `motivo` (ou `null`): por que falhou ou foi negada. O front traduz `max_passos`, `repeticao`, `tempo`, `modelo_indisponivel`, `erro_interno`, `reinicio`, `sem_acesso`, `diretorio_indisponivel`, `registro_de_uso` e `previa_perdida`; valor desconhecido aparece sem texto.
- `fim`: `null` enquanto `rodando` ou `aguardando_voce`. `conversa_id` pode ser `null` se a execução falhou antes de abrir a conversa.

#### `GET /automacoes`
Saída `200`: `Automacao[]` da pessoa logada, sem `execucoes`. A tela mostra na ordem recebida: sugerimos da criada há menos tempo para a mais antiga. Cada linha mostra o nome, o resumo (agenda, agente e, se for o caso, "Criada pelo chat") e uma situação, calculada no front: pausada, rodando, aguardando você (`pendencias > 0` ou última execução em `aguardando_voce`), falhou na última execução ou ativa, nessa ordem de prioridade. As pausadas por problema também aparecem numa faixa no topo, e o que espera a pessoa na caixa "Aguardando você" (a partir de `GET /automacoes/pendencias`).

#### `POST /automacoes`
```json
{
  "nome": "Cobrança de segunda", "agente_id": "ag-cobranca",
  "instrucao": "Liste as faturas em atraso da minha carteira e some o valor devido.",
  "frequencia": "semanal", "dias_semana": [0], "hora": "09:00",
  "envio": {
    "sozinho": false, "liberar_texto_de_terceiros": false,
    "destinos": [{ "ferramenta": "enviar_email", "destino": "voce@exemplo.example" }]
  }
}
```
`envio` é opcional. No e-mail, `destino` é o endereço digitado; em Slack e Telegram, o `destino` de `GET /automacoes/destinos`. Dados do envio inválidos, destino repetido ou mais de 10 destinos: `422`.
Execução única: `"frequencia": "uma_vez", "dias_semana": [], "hora": "14:30", "data": "2026-12-15"`.
Saída `201`: a `Automacao` criada (`ativa: true`, `criada_por: "tela"`). `ativa` também é aceito (padrão `true`).
- Erros: `404` se a pessoa não vê o agente (ou ele não existe); `403` se vê, mas não pode executar; `422` com mensagem em português para nome vazio ou com mais de 80 caracteres, instrução vazia ou com mais de 1000, agenda inválida, limite de 10 ativas e **dado pessoal** na instrução (CPF, cartão, e-mail ou telefone; o código do lojista, como `M00001`, pode).

#### `GET /automacoes/{id}`
Saída `200`: a `Automacao` mais `execucoes: ExecucaoAutomacao[]`, as 20 últimas, da mais recente para a mais antiga. `404` se não existe ou é de outra pessoa.
A tela de detalhe consulta esta rota a cada poucos segundos enquanto a `ultima_execucao` está `"rodando"`, até terminar.

#### `PATCH /automacoes/{id}`
Corpo parcial: só os campos que a pessoa mudou (`nome`, `agente_id`, `instrucao`, `frequencia`, `dias_semana`, `hora`, `data`, `ativa`, `envio`).
`envio: null` apaga o envio. Para trocar só o modo (fila ou sozinho) sem digitar o e-mail de novo, o front manda o destino do e-mail sem `destino` e com `manter`, a posição dele na lista que a API devolveu (`{"ferramenta": "enviar_email", "manter": 0}`): a API mantém o endereço guardado nessa posição. Sem `manter`, vale o único e-mail guardado; havendo dois ou mais, o destino sem valor é recusado (`422`). O front **não reenvia** o `agente_id` se ele não mudou, para não revalidar um agente que a pessoa já não pode usar.
`dias_semana: []` com `frequencia` diferente de `"semanal"` é válido. Saída `200`: a `Automacao` (sem `execucoes`; o front mantém o histórico que já tinha).
- Reativar (`ativa: true`) zera `falhas_seguidas` e `motivo_pausa` e recalcula `proxima_execucao`. Pausar (`ativa: false`) grava `motivo_pausa: "manual"`.
- Mudar o `agente_id` ou a `instrucao` vale a partir da próxima execução.
- Mesmos erros do `POST`, mais `404`.

#### `DELETE /automacoes/{id}`
Saída `204`. Descarta as prévias pendentes das execuções dela. As conversas já geradas continuam no Chat da pessoa. `404` se não existe ou é de outra pessoa.

#### `POST /automacoes/{id}/rodar`
Sem corpo. Saída `202`: uma `ExecucaoAutomacao` com `situacao: "rodando"` e `origem: "manual"`. O resultado sai depois, e a tela acompanha com `GET /automacoes/{id}`.
Funciona também com a automação pausada (serve para testar antes de ativar).

#### `GET /automacoes/pendencias`
```json
{
  "total": 1,
  "itens": [
    {
      "automacao_id": "au_02", "automacao_nome": "Multas de segunda", "execucao_id": "ae_11", "conversa_id": "cv-84",
      "tipo": "pergunta", "desde": "2026-12-07T09:00:08-03:00", "confirmacao": null
    }
  ]
}
```
- `tipo`: `"pergunta"` (o agente precisa de uma informação) ou `"confirmacao"` (prévia esperando decisão). A ordem é da mais antiga para a mais nova. Sem prazo para nenhuma.
- `confirmacao`: com `tipo: "confirmacao"`, o cartão da prévia (`Confirmacao`, §4.9) no estado de agora. A caixa "Aguardando você" de Automações o desenha ali mesmo, com Enviar e Cancelar
  (`POST /conversas/{conversa_id}/confirmacoes/{id}`, a mesma rota do chat), sem abrir a conversa. Com `tipo: "pergunta"` vem `null`. O Painel continua mostrando só a linha.
- O contador da barra lateral é laranja: é o aviso de que há algo esperando a pessoa.
- A barra lateral consulta esta rota a cada minuto e a cada troca de tela para mostrar o contador no item Automações (9+ acima de nove). O Painel mostra as três primeiras.

#### `GET /automacoes/destinos`
```json
{
  "enviar_mensagem_slack": [{ "destino": "financeiro", "rotulo": "#financeiro" }],
  "enviar_aviso_telegram": [{ "destino": "eu", "rotulo": "Meu chat" }, { "destino": "plantao", "rotulo": "plantao" }],
  "prontidao": {
    "enviar_email": { "pronto": false, "forma": "Conta da plataforma" },
    "enviar_mensagem_slack": { "pronto": true },
    "enviar_aviso_telegram": { "pronto": true }
  }
}
```
Os canais do Slack e os chats do Telegram que a plataforma libera, para o formulário oferecer como destino do envio. Nunca traz o código do canal nem o número do chat.
`prontidao` diz se cada forma já funciona para a pessoa: e-mail (`forma` é a conta que ela escolheu em Conectores), Slack (conta ligada) e Telegram (chat vinculado). Com `pronto: false` o formulário mostra um aviso com o link para Conectores, sem impedir de salvar, porque sem a conta ligada a prévia nem é montada e a execução falha.
`eu` (o próprio chat) só aparece para quem já vinculou o Telegram. Precisa ser declarada **antes** de `GET /automacoes/{id}`. `403` para perfil sem ferramentas. Em modo mock a rota não existe: o formulário trata a falha e esconde as listas.

#### `GET /automacoes/sugestoes`
Pedidos prontos para a pessoa começar, de 3 a 6, conforme a área do cargo e os agentes que ela executa. Não grava nada. Precisa ser declarada **antes** de `GET /automacoes/{id}`, senão `sugestoes` é lida como um id.
```json
[
  {
    "id": "faturas-vencidas", "titulo": "Faturas vencidas",
    "descricao": "Toda segunda, a lista das faturas em atraso da sua carteira e o valor devido.",
    "nome": "Faturas vencidas da carteira",
    "instrucao": "Liste as faturas em atraso da minha carteira e some o valor devido.",
    "frequencia": "semanal", "dias_semana": [0], "hora": "09:00",
    "agente_id": "ag-cobranca", "agente_nome": "Cobrança e Multas"
  }
]
```
- `titulo` e `descricao` são o texto do cartão; `nome`, `instrucao`, `frequencia`, `dias_semana`, `hora` e `agente_id` preenchem o formulário quando a pessoa clica ("O formulário abre já preenchido"). `agente_nome` aparece no rodapé do cartão, junto da agenda. Sugestão cujo agente a pessoa não executa traz o agente geral.
- `id` é estável (texto curto): vai na rota `#/automacoes/nova?sugestao=<id>`.
- O front esconde a sugestão cujo `nome` é igual ao de uma automação que a pessoa já tem. Se a rota falhar, a lista esconde a seção e continua funcionando.
- Sem dado pessoal em nenhum texto.

#### Criar automação pelo chat (ferramenta `criar_automacao`)
Não é uma rota: é uma ferramenta de escrita em duas fases, disponível em toda conversa de chat (nunca dentro de uma automação). O agente pede, o back-end monta a prévia e a pessoa confirma no cartão de sempre (4.9, com `expira_em: null`).
- Campos da prévia, nesta ordem: `Nome`, `Agente`, `Quando` (a agenda em português), `O que faz` e, só se o agente deduziu parte da agenda, `Deduzi`. Com dedução, o `aviso` é "Confira a agenda: eu deduzi parte dela.". Sem a agenda, o agente faz uma pergunta (`tipo: "pergunta"`).
- Ao confirmar, a resposta de `POST /conversas/{id}/confirmacoes/{cid}` (6.2) traz o texto `Pronto. A automação "<nome>" vai rodar <agenda em minúsculas>. Ela aparece em Automações.` e `automacao_id`. A automação nasce com `criada_por: "chat"` e roda com o agente da conversa.
- O botão do cartão diz "Confirmar e criar" e, depois, a resposta mostra "Ver automação".

#### `POST /automacoes/interpretar`
Lê uma frase e devolve uma sugestão para o formulário. Não grava nada.
```json
{ "frase": "Toda segunda às 9h, liste as faturas em atraso da minha carteira e some o valor devido." }
```
Saída `200`:
```json
{
  "sugestao": {
    "nome": "Faturas em atraso da carteira", "agente_id": "ag-cobranca",
    "instrucao": "Liste as faturas em atraso da minha carteira e some o valor devido.",
    "frequencia": "semanal", "dias_semana": [0], "hora": "09:00", "data": null
  },
  "entendimento": "Entendi assim: toda segunda às 09:00, o agente Cobrança e Multas recebe este pedido: Liste as faturas em atraso da minha carteira e some o valor devido.",
  "deducoes": [],
  "confianca": "alta"
}
```
- `frase`: até 500 caracteres, sem dado pessoal (`422`, mesma mensagem do `POST /automacoes`).
- `entendimento`: o texto que o front mostra em "Entendi assim". O front tira o prefixo `Entendi assim:` e põe a primeira letra em maiúscula.
- Uma frase com data ou prazo ("amanhã às 9h", "daqui a 2 horas", "dia 15/12 às 8h", "próxima segunda às 10h") vira `frequencia: "uma_vez"` com `data`, desde que não peça repetição ("toda segunda"). Dia solto, como "hoje" ou "dia 20", só conta com horário na frase, para não confundir com o assunto ("chamados de hoje"). Sem horário, 09:00 (dedução).
- `deducoes`: o que a frase não dizia e o back-end escolheu, em frases curtas ("você não disse o horário: usei 09:00"). Cada uma aparece marcada como "deduzido".
- `confianca`: `"alta"` ou `"baixa"` (duas deduções ou mais). Com `"baixa"`, o quadro "Entendi assim" ganha o destaque de dúvida.
- A pessoa sempre confere e ajusta antes de salvar: a sugestão nunca cria a automação sozinha.

### 6.8 Gestão de acessos (tela Acessos, só o `GestorDeAcessos`)
O gestor atribui e remove o perfil de cada pessoa e cria contas novas. A regra é a do `seguranca/` (`Plataforma.atribuir_role` e
`remover_role`): só o gestor, nunca o próprio perfil, e cada tentativa vai para a auditoria (`ATRIBUIR_ROLE:<perfil>` ou
`REMOVER_ROLE`, com o id da pessoa) **antes** da mudança. O perfil é lido do banco a cada pedido, então a mudança vale no
pedido seguinte da pessoa, sem sair e entrar. O acesso a dados (carteira, N1/N2) continua vindo do cargo.
Outros perfis recebem `403` com `{"detail": "Acesso negado."}` nas três rotas.

#### Objeto `PessoaComAcesso`
```json
{ "id": "F0001", "nome": "Ana Lima", "email": "ana.lima@stonesim.example", "perfil": "Colaborador",
  "area": "AtendimentoCliente", "situacao": "ativo",
  "perfis_possiveis": ["Colaborador", "Supervisor", "Auditor", "AdminGlobal", "GestorDeAcessos"], "voce": false }
```
- `perfil`: `null` quando a pessoa está **sem acesso** (não entra até receber um perfil).
- `area`: do cargo no diretório (ou da conta, para quem não tem cargo). `null` para Admin e Auditor.
- `situacao`: `ativo` ou `inativo` (desligado ou afastado no diretório: não entra, seja qual for o perfil).
- `perfis_possiveis`: os perfis que servem para a pessoa, na ordem da tela. `Colaborador` e `Supervisor` precisam de cargo
  no diretório e de área; quem não tem (auditor, admin, a conta `G0001`) só recebe `Auditor`, `AdminGlobal` e `GestorDeAcessos`.
- `voce`: `true` só na linha do próprio gestor. A tela não oferece mudar o próprio perfil.

#### `GET /acessos`
Saída `200`: `{ "pessoas": [PessoaComAcesso, ...], "perfis_para_conta_nova": ["Auditor", "AdminGlobal", "GestorDeAcessos"] }`,
em ordem de nome. `503` se o diretório estiver fora do ar.

#### `POST /acessos` (conta nova)
Entrada: `{ "nome": "Paula Nova", "email": "paula.nova@stonesim.example", "perfil": "Auditor" }`. Saída `201`: o `PessoaComAcesso`
da conta criada (id `C` + 10 letras e números).
- A conta nasce **sem cargo** no diretório: só recebe os perfis de `perfis_para_conta_nova` (os que não usam ferramentas).
- Ninguém define senha: a senha é aleatória e desconhecida. A pessoa entra pelo link de acesso (5.2a).
- A criação vai para a auditoria (`CRIAR_CONTA:<perfil>`, com o id novo) antes de a conta existir. As contas da demo (seed) não mudam.
- `409` `{"detail": "Já existe uma conta com este e-mail."}` (sem diferenciar maiúsculas); `422` nome, e-mail ou perfil que não serve
  (o `detail` diz qual).

#### `PUT /acessos/{id}`
Entrada: `{ "perfil": "Supervisor" }`. Também devolve o acesso a quem estava sem. Saída `200`: o `PessoaComAcesso` atualizado.
- Mesmo perfil que já tem: `200` sem mudança e sem evento na auditoria.
- Sair de `Supervisor` apaga as áreas extras da pessoa.
- `403` `{"detail": "Você não pode alterar o próprio perfil."}`; `404` pessoa que não existe; `422` perfil desconhecido ou que
  não serve para a pessoa (o `detail` diz o motivo).

#### `DELETE /acessos/{id}`
Remove o acesso: o perfil fica vazio e a pessoa recebe `401` no pedido seguinte (login também). Agentes e conversas ficam
guardados. Saída `200`: o `PessoaComAcesso` com `perfil: null`.
- `403` próprio perfil (mesma mensagem do `PUT`); `404` pessoa que não existe; `409` `{"detail": "Esta pessoa já está sem acesso."}`.

---

## 7. Dados de seed para a demo

### 7.1 Back-end real: contas vindas do diretório do mock
Decidido em 25/11: o back-end **não** usa as contas inventadas do 7.2. Cada conta é um funcionário do mock
(`mock/gerar.py`), porque é dele que saem cargo, nível N1/N2, carteiras e situação, e só assim as quatro checagens
de acesso rodam com dados reais. O seed (`cd backend && python -m app.seed --senha <senha>`) cria uma conta por
funcionário, com o nome e o e-mail sintéticos do mock (`<nome>.<sobrenome>@stonesim.example`), mais uma conta de
`GestorDeAcessos`, que não tem cargo no mock. A senha da demo fica no `.env` (`SEED_SENHA_DEMO`), fora do Git.
Lojistas são `M00001` a `M00020` (não `CLI-0001`).

| id | Cargo (mock) | Perfil | Área | Carteira | Uso na demo |
| --- | --- | --- | --- | --- | --- |
| `F0001` | atendente_n1 | Colaborador | AtendimentoCliente | varejo | Lojista de fora da carteira (ex.: `M00005`) é **negado** |
| `F0002`, `F0003`, `F0005` | especialista_n2 | Colaborador | AtendimentoCliente | do time | N2 só vê a carteira do time |
| `F0004` | atendente_n1 | Colaborador | AtendimentoCliente | pme | |
| `F0006` | supervisor_atendimento | Supervisor | AtendimentoCliente | todas | |
| `F0007` | analista_ouvidoria | Colaborador | AtendimentoCliente | todas | |
| `F0008`, `F0009`, `F0010` | analistas do financeiro | Colaborador | Financeiro | todas | |
| `F0011` | coordenador_financeiro | Supervisor | Financeiro | todas | |
| `F0012` | auditor_compliance | Auditor | | | Não usa agentes |
| `F0013` | admin_plataforma | AdminGlobal | | | Vê agentes, não executa |
| `F0014`, `F0015` | desligado e afastada | | | | Login **negado** mesmo com a senha certa |
| `G0001` | (sem cargo) | GestorDeAcessos | AtendimentoCliente | | Não vê agentes nem ferramentas |

Os agentes da demo no back-end real entram com o seed de agentes (KAN-60), usando os nomes atuais do catálogo.

### 7.2 Modo mock do front
O roteiro da demo em modo mock (`frontend/README.md`) usa estas contas e agentes, que existem só no navegador.
Senha de todas: `stone123` (dado sintético, só para a demo). A tela de login usa o link (5.2a e 5.2b): no mock não há e-mail, e
o botão "Abrir o e-mail da demonstração" faz o papel de abrir o link que chegou.

| id | Nome | E-mail | Perfil | Área | Carteira | Limite/mês |
| --- | --- | --- | --- | --- | --- | --- |
| `u-ana` | Ana Ribeiro | ana@stonelab.test | AdminGlobal | Financeiro | | R$ 50 |
| `u-bruno` | Bruno Martins | bruno@stonelab.test | Supervisor | AtendimentoCliente | | R$ 85 |
| `u-fernanda` | Fernanda Costa | fernanda@stonelab.test | Supervisor | Financeiro | | R$ 85 |
| `u-carla` | Carla Souza | carla@stonelab.test | Colaborador | AtendimentoCliente | CLI-0001, CLI-0002, CLI-0003 | R$ 70 |
| `u-diego` | Diego Alves | diego@stonelab.test | Colaborador | Financeiro | CLI-0004, CLI-0005, CLI-0007 | R$ 70 |
| `u-gabriela` | Gabriela Lima | gabriela@stonelab.test | GestorDeAcessos | AtendimentoCliente | | |

| id | Nome | Área | Dono | Convidados | Ferramentas | Ativo |
| --- | --- | --- | --- | --- | --- | --- |
| `ag-geral` | Assistente Geral | (nenhuma) | plataforma | todos (público) | as 5 ativas do `ag-atendimento` e `enviar_email` (`criar_automacao` entra em toda conversa de chat, de qualquer agente, sem estar nesta lista) | sim |
| `ag-atendimento` | Assistente de Atendimento | AtendimentoCliente | u-bruno | u-carla | as 5 ativas (`consultar_cliente`, `consultar_transacoes_cliente`, `calcular_multa_atraso`, `consultar_endereco_cep`, `solicitar_ferramenta_ausente`) | sim |
| `ag-cobranca` | Cobrança e Multas | Financeiro | u-diego | | `consultar_cliente`, `consultar_transacoes_cliente`, `calcular_multa_atraso`, `listar_faturas_em_atraso`, `solicitar_ferramenta_ausente` | sim |
| `ag-chamados` | Resumo de Chamados | AtendimentoCliente | u-carla | | `consultar_cliente`, `listar_tickets_cliente`, `consultar_ticket`, `solicitar_ferramenta_ausente` | sim |
| `ag-relatorio` | Relatório Semanal Financeiro | Financeiro | u-fernanda | u-diego | `resumir_receita_periodo`, `consultar_transacoes_cliente`, `enviar_email`, `solicitar_ferramenta_ausente` | sim |
| `ag-conciliacao` | Conciliação de Transações (v1) | Financeiro | u-ana | | `consultar_transacoes_cliente` | **não** |

Objetivos dos agentes, na mesma ordem (o do `ag-geral` é "Responde dúvidas usando as ferramentas que o seu cargo libera."):
1. "Tira dúvidas sobre clientes, transações, multas e endereços durante o atendimento."
2. "Calcula multa e juros de faturas em atraso e consulta o histórico do lojista."
3. "Resume os chamados abertos de um cliente antes do contato."
4. "Monta o resumo semanal de receita e envia por e-mail ao time."
5. "Versão antiga da conciliação. Substituída pelo Relatório Semanal."

Observações:
- Clientes e transações são os de `ferramentas/dados_sinteticos.py`.
- No mock, `enviar_email` funciona (para demonstrar a confirmação). No back-end real ela continua `planejada` até a Sprint 3.
- No mock, **Conectores** parte com a Carla (`u-carla`) já ligada ao Google Agenda (só leitura), ao Google Drive e a um SMTP próprio (`smtp.stonelab.test`); o Jira aparece como "não configurado". "Conectar" liga a conta na hora e volta para `#/conectores?conectado=<conta>`; o SMTP aceita os provedores conhecidos (Gmail, Yahoo e iCloud) sem falar com ninguém e, com servidor informado, só `.test` ou `.example`; o Telegram vincula na segunda conferência. Pedir "envie o resumo por e-mail para contador@escritorio.example" mostra a confirmação de destinatário externo.
- No mock, a Gabriela (`GestorDeAcessos`) troca e remove o perfil das outras contas e cria contas novas na tela **Acessos**. As trocas e
  as contas novas ficam no navegador e somem em "Reiniciar demo". Conta nova entra digitando o e-mail na tela de login. Quem fica sem acesso não entra mais na demo.
- No mock, o `CLI-0007` simula o core de pagamentos fora do ar (`integracao_indisponivel`), para mostrar um alerta.
- No mock, **Automações** parte assim: a Carla tem "Multas de segunda" (com uma pergunta esperando resposta), "Chamados abertos da manhã" e "Liquidações que falharam" (pausada depois de 3 falhas, com a faixa vermelha); o Diego tem "Resumo da semana por e-mail" (uma prévia de e-mail esperando confirmação, sem prazo, que bloqueia a caixa de texto da conversa), "Cobrança de segunda" e "Contestações perto do prazo" (pausada por ele); a Fernanda tem "Relatório de sexta"; o Bruno não tem nenhuma (mostra o estado vazio com as duas saídas e as sugestões); Ana e Gabriela não veem a tela. "Rodar agora" cria uma execução "rodando" que termina cerca de 5 segundos depois, com uma conversa gerada pelo motor do mock (pedir multa sem valor vira pergunta; agente com `enviar_email` vira prévia). Não há agendador: a próxima execução só é calculada. A leitura da frase usa regras simples (dias, horas e o agente com mais palavras em comum) e escreve as deduções.
- No mock, as **sugestões** vêm da área da pessoa (Financeiro: faturas vencidas, contestações perto do prazo, liquidações que falharam e, só para o Supervisor, resumo da semana; Atendimento: chamados parados, resumo dos chamados da semana, lojistas sem contato recente) e somem quando a pessoa já tem uma automação com o mesmo nome.
- No mock, **criar pelo chat** funciona em qualquer agente: um pedido com agenda ("Quero criar uma automação: toda segunda às 9h, liste as faturas em atraso da minha carteira") vira o cartão "Criar automação" e, ao confirmar, a automação aparece na lista com "Criada pelo chat" e o botão "Ver automação" leva até ela. Um pedido sem horário vira uma pergunta ("Quando a automação deve rodar?"), e sem o que fazer, a pergunta é "O que o agente deve fazer nessa agenda?". A resposta continua o mesmo pedido: o mock junta a mensagem original com o que a resposta pediu, tira a parte da agenda e dá o nome a partir do trecho mais novo (a resposta só com a agenda mantém o pedido original). A confirmação devolve `automacao_id` e o mock grava `criada_por: "chat"`.

---

## 8. Para combinar com o grupo

| # | Assunto | Com quem | Impacto no front |
| --- | --- | --- | --- |
| 1 | Trajetória como objeto (4.7) em vez de string | Frente 3 | Nenhum: o front aceita os dois. Com objeto, aparecem `pensamento` e o status exato |
| 2 | `PERGUNTAR` sem `input()` e histórico por parâmetro | Frente 3 | **Sem isso, `tipo: "pergunta"` não funciona** |
| 3 | Correspondência perfil → nível de ferramenta | Brenno e Pedro | `liberada` e `motivo` de `/ferramentas` e da ficha |
| 4 | Valor do limite de gasto por perfil e o que acontece em 100% | Milene | O front já trata `402 limite_atingido` e o aviso em 80%. Hoje o back-end só **avisa** (80% e 100%) e nunca devolve `402`; os valores são provisórios (`LIMITE_GASTO_COLABORADOR=20`, `LIMITE_GASTO_SUPERVISOR=40`) |
| 5 | `uso_mes` em `/me` já na Sprint 2 | Back-end | **Feito.** Liga o aviso de 80% em todas as telas |
| 6 | Tela do `GestorDeAcessos` (atribuir e remover perfis) | PO e Interface | **Feito** (6.8): tela Acessos, no menu só do gestor; o Painel do gestor leva até ela |
| 7 | Eventos que viram alerta (`eventos_erro`) | Enrico | Os alertas já saem do que a plataforma grava (lista em 6.5). Enrico confirma se falta algum evento |
| 8 | Mensagem enviada numa conversa automática com prévia pendente | Back-end | O front bloqueia a caixa de texto; sugerimos recusar com `409` e mensagem fixa, para o bloqueio valer também fora da interface |
