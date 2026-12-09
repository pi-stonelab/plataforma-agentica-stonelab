// Ideias de pergunta do Início. Só entra a ideia que o agente escolhido e o cargo da pessoa conseguem responder.
// Nenhuma leva código de lojista nem dado pessoal: o código muda entre o mock e o banco, e a LGPD pede o mínimo.
import { TEXTO_PARA_CRIAR_PELO_CHAT } from "./automacaoPecas.js";

export const IDEIAS_POR_RODADA = 3;

/**
 * `usa` são as ferramentas de que a resposta depende; a ideia só aparece se o agente e o cargo têm todas.
 * Quando o texto termina esperando o código de um lojista, o chip mostra um `rotulo` curto e a pessoa completa na caixa.
 */
const pergunta = (usa, texto, rotulo = texto) => ({ usa, texto, rotulo, automacao: false });
/** Pedido de automação: o chip mostra o rótulo curto e a caixa recebe o pedido inteiro, para a pessoa ajustar e enviar. */
const automacao = (usa, rotulo, pedido) => ({
  usa: ["criar_automacao", ...usa], rotulo, texto: `${TEXTO_PARA_CRIAR_PELO_CHAT}${pedido}`, automacao: true,
});

const IDEIAS = [
  pergunta(["listar_chamados_cliente", "consultar_historico_contato"],
    "Resuma os chamados abertos e o último contato do lojista ", "Resumir os chamados e o contato de um lojista"),
  pergunta(["consultar_transacoes_cliente"], "Mostre as últimas transações do lojista ", "Ver as últimas vendas de um lojista"),
  pergunta(["consultar_liquidacoes_cliente"], "Confira os últimos depósitos do lojista ", "Conferir os depósitos de um lojista"),
  pergunta(["listar_faturas_em_atraso", "calcular_multa_atraso"],
    "Liste as faturas em atraso e calcule a multa de cada uma. Lojista: ", "Calcular a multa das faturas de um lojista"),
  pergunta(["resumir_carteira"], "Quantos lojistas eu tenho, por situação e por carteira?"),
  pergunta(["listar_chamados_abertos"], "Quais chamados abertos estão mais perto de estourar o prazo?"),
  pergunta(["resumir_volume_chamados"], "Quantos chamados críticos estouraram o prazo esta semana?"),
  pergunta(["resumir_satisfacao"], "O que os lojistas comentaram nas notas baixas de satisfação deste mês?"),
  pergunta(["listar_liquidacoes_com_falha"], "Quais depósitos falharam ou foram devolvidos esta semana?"),
  pergunta(["consultar_taxa_contestacao_mensal"], "Como está a taxa de chargeback da Stone nos últimos 6 meses?"),
  pergunta(["calcular_multa_atraso"], "Calcule a multa de uma fatura de R$ 1.250,00 com 15 dias de atraso"),
  pergunta(["ler_mensagens_slack"], "Resuma o que foi dito hoje no canal Plantão do Slack"),
  pergunta(["listar_eventos_agenda"], "O que tenho na agenda nos próximos dias?"),
  pergunta(["buscar_emails_gmail"], "O que chegou na minha caixa de entrada hoje?"),
  pergunta(["listar_meus_chamados_jira"], "O que está comigo no Jira?"),
  pergunta(["consultar_cotacao_moeda"], "Quanto está o dólar hoje?"),

  automacao(["ler_mensagens_slack"], "Resumir o Slack do Plantão todo dia útil",
    "todo dia útil às 9h, resuma as mensagens do canal Plantão no Slack"),
  automacao(["listar_chamados_abertos"], "Listar os chamados perto do prazo toda segunda",
    "toda segunda às 9h, liste os chamados abertos mais perto de estourar o prazo"),
  automacao(["listar_liquidacoes_com_falha"], "Conferir os depósitos que falharam todo dia",
    "todo dia às 8h, liste os depósitos que falharam ou foram devolvidos"),
  automacao(["resumir_satisfacao"], "Resumir a satisfação dos lojistas toda sexta",
    "toda sexta às 17h, resuma as notas e os comentários da pesquisa de satisfação da semana"),
  automacao(["consultar_taxa_contestacao_mensal"], "Acompanhar a taxa de chargeback toda segunda",
    "toda segunda às 9h, mostre a taxa de chargeback da Stone nos últimos 6 meses e se ela sobe ou desce"),
  automacao(["listar_eventos_agenda", "listar_meus_chamados_jira"], "Resumir minha agenda e meu Jira toda manhã",
    "todo dia útil às 8h, resuma meus compromissos do dia e os chamados que estão comigo no Jira"),
  automacao(["buscar_emails_gmail"], "Resumir minha caixa de entrada toda manhã",
    "todo dia útil às 8h, resuma os e-mails que chegaram na minha caixa de entrada"),
];

/** `liberadas`: nomes das ferramentas que o cargo usa (GET /ferramentas) ou null se a lista não veio: vale só a do agente. */
export function ideiasPossiveis(agente, liberadas) {
  const disponivel = (nome) => agente.ferramentas.includes(nome) && (!liberadas || liberadas.has(nome));
  return IDEIAS.filter((ideia) => ideia.usa.every(disponivel));
}

function embaralhar(lista) {
  const copia = [...lista];
  for (let i = copia.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [copia[i], copia[j]] = [copia[j], copia[i]];
  }
  return copia;
}

/** Ordem de uma visita: embaralhada, com duas perguntas e uma automação a cada três, para toda rodada ter as duas coisas. */
export function ordemDasIdeias(possiveis) {
  const perguntas = embaralhar(possiveis.filter((ideia) => !ideia.automacao));
  const automacoes = embaralhar(possiveis.filter((ideia) => ideia.automacao));
  const ordem = [];
  while (perguntas.length || automacoes.length) ordem.push(...perguntas.splice(0, 2), ...automacoes.splice(0, 1));
  return ordem;
}

/** As ideias da rodada `numero`; passando do fim, volta ao começo. */
export function ideiasDaRodada(ordem, numero) {
  if (ordem.length <= IDEIAS_POR_RODADA) return ordem;
  return Array.from({ length: IDEIAS_POR_RODADA }, (_, i) => ordem[(numero * IDEIAS_POR_RODADA + i) % ordem.length]);
}
