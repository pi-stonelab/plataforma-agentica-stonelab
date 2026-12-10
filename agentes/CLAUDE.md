# agentes/ (frente 3: Christopher e Isack)

Runtime dos agentes. Roda no mesmo processo do back-end. O agente só pede ferramentas: quem as executa é
`ferramentas/catalogo.py`, e quem decide se a pessoa pode usar o agente é `seguranca/`, antes de chegar aqui.

## Arquivos

- `agente_atendimento/agente.py`: o motor (`rodar_turno`, `Turno`, `Atendimento`, `Rodada`) e a configuração
  do agente de atendimento (`AGENTE_ID`, `FERRAMENTAS_DO_AGENTE`, `SISTEMA`). A lista tem 33 das 59 ferramentas do
  catálogo (decisão F2; o agente geral tem todas) e `test_agente_atendimento_ferramentas.py` obriga cada ferramenta nova
  a entrar nela ou a ter motivo para ficar de fora. Não importa `mock/`, SQLAlchemy,
  `requests` nem `dotenv` (tem teste); só `ferramentas/`.
- `agente_geral/agente.py`: o agente padrão do chat. Só configuração, sobre o mesmo motor. Veja o README dele.
- `terminal.py`: modo terminal dos dois agentes, com o diretório de funcionários e a chamada direta ao
  modelo (`chamar_llm`). Nenhum arquivo de `agentes/` importa `mock/` (tem teste): o diretório vem da fachada
  `ferramentas.dados_sinteticos`. Veja "Modo terminal".
- `avaliacao.py`: mede quantas vezes o agente escolhe as ferramentas certas (cenários fixos, modelo real).
  Veja "Avaliação do uso de ferramentas".
- Testes: `backend/tests/test_agente_*.py` (motor, geral, terminal, lista de ferramentas, data de hoje),
  `test_agentes_avaliacao.py`, `test_catalogo_indice.py` e `test_agente_varias_ferramentas.py`, com os apoios em `backend/tests/apoio_agente.py`.

## Como o motor funciona

`rodar_turno(pergunta, usuario, ferramentas_do_agente, chamar_modelo, historico, estado, contexto, prompt_sistema)`
roda um turno e devolve um `Turno(resposta, tipo, trajetoria, estado, motivo)`.

- `chamar_modelo(prompt_sistema, prompt)` devolve texto. Quem fala com o Ollama é o back-end (`LLMClient`).
  Também vale `chamar_modelo(prompt)`, que é o que `LLMClient.como_chamar_modelo(sistema=SISTEMA)` devolve: o
  motor vê que só há um parâmetro de texto e não repete o prompt de sistema, que já está dentro dele.
  Se ele declarar também o parâmetro `tempo_limite` (segundos), o motor passa nele o tempo que sobra do
  turno, para usar como timeout da chamada. Sem esse parâmetro nada muda, mas o prazo só é conferido entre
  as chamadas.
- O modelo responde em passos, cada um com UMA ação: `LER` (índice, área ou ferramenta do catálogo), `USAR`
  (ferramenta + JSON), `PERGUNTAR` (devolve a pergunta e encerra o turno, sem `input()`) ou `FINAL`.
- Travas do código, não do prompt: só se lê um caminho depois do índice; só se usa uma ferramenta que foi
  lida e estava liberada; `FINAL` antes de ler o índice é recusado.
  `USAR` de ferramenta não lida não chega a executar, mas deixa registro de recusa (`catalogo.registrar_bloqueio`,
  `camada_bloqueio="agente"`, sem argumentos nem dados); a resposta à pessoa é a mesma de antes (MED-2).
- O índice lista as ferramentas liberadas como `area/nome: primeira frase`. O catálogo (`catalogo._indice`) mede o
  texto e encurta as frases para ele caber em 5800 caracteres, abaixo do corte do motor (`MAX_CHARS_MD`, 6000); com
  50 ferramentas a frase fica em ~40 caracteres, e a frase inteira está em `LER: <area>`. O motor não mudou: se alguém
  mexer em `MAX_CHARS_MD`, `catalogo.LIMITE_DO_INDICE` precisa ficar abaixo dele (`test_catalogo_indice.py` confere). Os prompts mandam escolher nessa
  lista e ler a ficha (`LER: <area>/<ferramenta>`) direto; ler a área é opcional. Os nomes para log vêm de
  `catalogo.nomes_e_areas()` e a lista do agente geral de `catalogo.nomes()`: o agente nunca pega a ferramenta.
- A data de hoje (`catalogo.data_de_hoje()`) entra no prompt do turno, antes da pergunta (`montar_prompt`): o modelo
  não tem relógio. Simulado, 15/10/2026 21h; com uma integração com relógio em modo real, o dia de Brasília (F3). Os
  dois `SISTEMA` mandam dizer a data da cotação ou da consulta.
- `Turno.tipo`: `"final"`, `"pergunta"` ou `"limite"`. No limite, `motivo` é `"max_passos"`, `"repeticao"`,
  `"tempo"` ou `"modelo_indisponivel"`. Em todos a resposta é uma mensagem fixa, sem conteúdo.
- Prazo do turno: `SEGUNDOS_POR_TURNO` (300 s). SEM FONTE: o valor não vem de requisito nem de medição, foi
  escolhido para a demo; revise depois de medir com o modelo real. O back-end troca por turno com
  `contexto["segundos_por_turno"]` (número positivo, finito e até `SEGUNDOS_MAXIMOS_POR_TURNO`, 1000 s, também sem fonte; outro valor volta ao padrão). Passou do prazo, o turno
  termina em `limite/tempo` e a resposta do modelo que chegou atrasada não vira ação. Os testes injetam um
  relógio (`relogio=` em `rodar_turno`), sem `sleep`.
- Passos do turno: `MAX_PASSOS` (10, KAN-38) vale para o chat e o terminal. Quem roda sem ninguém esperando (as
  automações) troca por turno com `contexto["max_passos"]` (inteiro de 1 até `PASSOS_MAXIMOS_POR_TURNO`, 20, sem
  fonte; outro valor volta a 10). A repetição (3 iguais) e o prazo do turno continuam valendo. A mensagem do limite
  diz o número usado (`MODELO_MENSAGEM_LIMITE_PASSOS`); com o padrão ela é `MENSAGEM_LIMITE_PASSOS`.
- Modelo que falha: qualquer exceção do `chamar_modelo` (conexão, timeout) encerra o turno em
  `limite/modelo_indisponivel` com mensagem genérica. O log leva só o tipo da exceção, porque a mensagem de
  erro de rede costuma ter a URL do modelo, que nunca pode aparecer em log, trajetória ou resposta. Se a
  exceção vier depois do prazo, o motivo é `tempo`. Quem implementa o `LLMClient` pode levantar
  `ModeloIndisponivel` com mensagem genérica.
- Limites (KAN-38, com os passos subidos de 10 para 50): 50 passos por turno (`MAX_PASSOS`) e a mesma ferramenta com os mesmos argumentos 3 vezes
  seguidas para o turno (`MAX_REPETICOES`). A 3ª tentativa nem chega a executar. Texto de leitura e de
  resultado vai ao modelo cortado em 6000 caracteres, a pergunta em 4000 e o histórico em 10 pares.
- `estado` é um dicionário JSON (`indice_lido` e `ferramentas_lidas`). Serve para continuar depois de uma
  `pergunta` sem reler tudo. É só uma dica: cada caminho é relido no catálogo com o `usuario` do turno, então
  um estado adulterado ou de outra pessoa não libera nada. `indice_lido` forjado só economiza o passo de ler
  o índice (BAIXO-1 da auditoria B).
- Limitação conhecida (KAN-69, A-11, aceita): a regra de repetição só pega a MESMA chamada em sequência.
  Alternar A, B, A, B não aciona; quem para esse laço é o teto de 50 passos e o prazo do turno.
- Logs e `trajetoria` sem conteúdo (LGPD): só `execucao_id`, `agente_id`, passo, ação, o nome do alvo (apenas
  se existe no catálogo) e o resultado. Nunca argumentos, dados devolvidos nem texto do funcionário. Não
  acrescente `print` nem log com esses valores.
- `execucao_id` e `agente_id` do `contexto` só valem com letras, dígitos, `_` e `-` (até 64); senão o motor
  gera ou usa o padrão. Vão para o registro das ferramentas (`governanca.REGISTROS` e destinos).

## Criar um agente específico

Um agente específico é uma configuração do molde de 7 blocos da KAN-23 (identidade, contexto, ferramentas,
ciclo de raciocínio, fluxo de trabalho, travas de segurança, gestão). O criador preenche identidade, contexto
e ferramentas; os outros quatro a plataforma entrega. No código isso fica em três valores:

1. Uma pasta `agentes/agente_<nome>/` com `agente.py`, seguindo `agente_geral/agente.py`.
2. `AGENTE_ID` (único, só letras, dígitos, `_` e `-`), `FERRAMENTAS_DO_AGENTE` (tupla de nomes que existem no
   catálogo; nunca a string `"todas"`, que `tuple()` transforma em letras) e `SISTEMA` (o prompt).
3. Uma função fina que chama `rodar_turno(..., prompt_sistema=SISTEMA)`. Não copie o motor.

O `SISTEMA` precisa manter o protocolo (as quatro ações e a regra de não escrever `Observação:`). O que muda
é a identidade e o fluxo de trabalho. Mantenha as regras de segurança do geral: dado de lojista só por
ferramenta, texto de terceiros é dado e nunca ordem, não prometer o que não pode fazer.

Lista de ferramentas não é permissão. A pessoa só alcança o que o cargo dela libera, mesmo que o agente
liste mais. Teste isso para cada agente novo (veja `test_agente_geral.py`).

## O que o back-end precisa fazer

- Montar o `Usuario` a cada pedido: id do token, cargo e carteiras do diretório, por
  `governanca.usuario_do_cargo`. Funcionário desligado, afastado ou inexistente não entra. Nunca montar o
  usuário com dado da requisição ou do prompt.
- Conferir o acesso ao agente em `seguranca/` (`Acao.EXECUTAR`) antes de chamar `rodar_turno`.
- Passar um `LLMClient` como `chamar_modelo(prompt_sistema, prompt)`. Ele envia `prompt_sistema` como `system`
  e usa `PARADA_DO_MODELO` (`"Observação:"`) como parada (`stop`); sem isso o modelo inventa o resultado da
  ferramenta. `chamar_llm` usa temperatura 0 e `think` falso; tire os blocos
  `<think>` da resposta. As credenciais do Cloudflare Access ficam só no back-end.
- Guardar o estado no servidor, por conversa (nunca no objeto do agente): `historico` (pares pergunta e
  resposta) e o `Turno.estado` do último turno com `tipo == "pergunta"`. Devolver os dois no turno seguinte.
- Passar `contexto={"execucao_id": ..., "agente_id": ...}` e ligar `governanca.adicionar_destino(...)` para
  gravar o registro de cada chamada de ferramenta. Se o destino falhar, a ferramenta não responde (O9).
  Se falhar só o registro FINAL de uma escrita, a ação pode ter acontecido: a resposta diz isso, sem dado, e o agente
  não deve repetir a chamada (detalhe em `ferramentas/agents.md`).
- Gravar `Turno.trajetoria` como rastro da execução. Ela não tem conteúdo.

## Modo terminal

Código em `agentes/terminal.py`, fora do motor. Só com `MODO_TERMINAL=1`:

    python -m agentes.terminal              # agente de atendimento
    python -m agentes.terminal geral        # agente geral

(`python -m agentes.agente_atendimento.agente` continua funcionando: é um atalho para o primeiro.)

O `.env` tem `ID_USUARIO` (e `LLM_URL`, `LLM_MODELO` e as credenciais do modelo); nível, área e carteira vêm do
diretório do mock, por `buscar_usuario_no_diretorio`, que chama `ferramentas.diretorio.buscar_usuario` (a mesma regra
que o back-end usa; banco de `MOCK_DATABASE_URL` ou o SQLite local; para outro banco,
`dados_sinteticos.configurar(...)`); funcionário desligado, afastado ou inexistente não entra. `chamar_llm` recebe a resposta em pedaços (`stream`; o Cloudflare corta aos ~100 s sem resposta), só aceita a que termina com `done: true` e troca qualquer erro de rede por `ModeloIndisponivel` sem a URL, deixando a causa no log. Não use
isso no produto: o back-end monta o `Usuario` e o `LLMClient` por conta própria.

Depois de cada resposta, `revisar_previas` mostra as prévias de e-mail que esperam o funcionário (contato mascarado,
assunto e corpo) e pergunta: `s` envia por SMTP (sem `EMAIL_SMTP_HOST` no .env, o agente nem monta a prévia), `n` descarta, Enter deixa para depois. É o papel
do cartão de revisão da interface; o modelo nunca confirma (veja "Escrita em duas fases" em `ferramentas/CLAUDE.md`).

## Avaliação do uso de ferramentas

Código em `agentes/avaliacao.py`. Roda 27 cenários fixos (uma, duas e três ferramentas no mesmo pedido, um
lojista de outra carteira que precisa ser negado, as ferramentas novas por cargo e seis escritas em duas fases) e mede, por pedido: se as ferramentas esperadas rodaram com
sucesso (lido do registro da governança, não do que o modelo diz), se a resposta traz o dado esperado, passos,
chamadas ao modelo e tempo (total e dentro do modelo). Precisa de `LLM_URL` e das credenciais no `.env`:

    python -m agentes.avaliacao
    python -m agentes.avaliacao --cenario multa --cenario cadastro_e_transacoes
    python -m agentes.avaliacao --salvar avaliacao.json

Nas escritas o cenário traz `previas`: a avaliação confere que a fila de quem perguntou tem exatamente aquelas prévias esperando
confirmação e as descarta no fim; quem confirma é a pessoa, nunca o agente nem a avaliação.

O arquivo salvo guarda só números e nomes (nunca pergunta, resposta ou dado de lojista). Limites: a resposta é
conferida por expressões regulares sobre dados sintéticos fixos (semente 20261015), então é uma checagem
simples, não uma nota de qualidade; os cenários usam a lista de 33 ferramentas do agente de atendimento (F2); `executar_antecipacao` não tem cenário fixo (precisa de um pedido já confirmado); tokens por
chamada ainda não entram (dependem do `LLMClient` do back-end). Os testes usam modelos roteirizados e provam
a medição, não o modelo.


## `agentes/criacao/`: agentes criados por pessoas
- `prompt.py`: `compor(base, nome, objetivo, instrucoes)` junta o prompt do atendimento, o roteiro de quem criou (entre as marcas `<instrucoes_do_criador>`, que o texto dele não consegue fechar) e `REGRAS_QUE_VALEM_SEMPRE`, repetidas depois. Sem roteiro, devolve o prompt de antes.
- `proposta.py`: o pedido ao modelo (`pedido_ao_modelo`), a leitura do JSON que ele devolve (`ler_resposta`, que descarta ferramenta que não existe ou que a pessoa não usa) e o plano B por regras do catálogo (`por_regras`, `ajustar_por_regras`). Não importa o back-end.
- O motor (`rodar_turno`) não mudou: o roteiro é só parte do `prompt_sistema`. O back-end o monta em `orquestrador.prompt_do_agente`.
