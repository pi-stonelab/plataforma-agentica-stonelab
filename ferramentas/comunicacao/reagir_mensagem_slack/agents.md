# reagir_mensagem_slack

Prepara uma reação (a estrela, por exemplo) numa mensagem de um canal interno do Slack e deixa a prévia esperando a confirmação do funcionário; nesta etapa nada é feito.

## Quando usar

Use quando o funcionário pedir para favoritar, marcar como feita, curtir ou marcar como vista uma mensagem de um canal da Stone. Primeiro leia o canal com a ferramenta de leitura para obter a `referencia` da mensagem certa. Depois de usar, responda com FINAL dizendo que a prévia está esperando a confirmação na tela, onde o funcionário vê a mensagem em que vai reagir. Nunca diga que a reação foi feita: quem faz é o funcionário, ao confirmar.

## Quando não usar

Não use sem a referência: não invente uma nem tente adivinhar pelo texto. Só dá para reagir a mensagens do canal em si, não às respostas dentro de uma thread. Favoritar aqui é uma reação com a estrela (⭐); o recurso de itens salvos do Slack não é usado.

## Parâmetros

- `canal` (texto, obrigatório): o apelido do canal, como `financeiro`. Só os canais liberados nesta plataforma.
- `referencia` (texto, obrigatório): a `referencia` da mensagem, como veio da ferramenta de leitura.
- `reacao` (texto, opcional): `favorito` (⭐, o padrão), `feito` (✅), `joinha` (👍) ou `visto` (👀).

## O que devolve

Em `dados`: `confirmacao_id`, `situacao` (`aguardando_confirmacao`), `expira_em` (a prévia vale 15 minutos), `canal` e `reacao`. O trecho da mensagem aparece só no cartão que a pessoa vê, não volta para você. Ao confirmar, a reação é feita; se a pessoa já tinha reagido com o mesmo emoji, vale como feito.

Erros possíveis: `parametro_invalido` (canal fora da lista, reação fora das quatro, referência inválida, mensagem não encontrada no canal ou de uma thread) e `integracao_indisponivel` (Slack desligado, conta não conectada ou sem a permissão de ler e reagir).

## Para quem mantém

- Área: `comunicacao`. Acesso: escrita em duas fases (`ferramentas/confirmacoes.py`), listada em `governanca.ESCRITA_COM_CONFIRMACAO`. Categoria `comunicacao_interna`. Fora do agente de atendimento (`BASTIDOR_INTERNO`).
- Fase 1 (`montar`) busca a mensagem com `conversations.history` para mostrar o trecho (autor, data e texto mascarado, até 120 caracteres). `mensagem` está em `campos_so_da_interface` e em `campos_liberados` (a máscara não a esconde da pessoa). Fase 2 (`efetivar`) chama `reactions.add`, escopo `reactions:write`; `already_reacted` conta como feito. O canal é conferido de novo na hora.
- Se a mensagem sumir entre a prévia e a confirmação, nada é feito e a prévia continua valendo.
- Integração: `slack` (`integracoes/slack/README.md`). Modo simulado em memória.
