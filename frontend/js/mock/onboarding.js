// Criação guiada simulada: a descrição vira uma proposta pronta (nome, objetivo, roteiro e ferramentas).
// No back-end real quem escreve a proposta é o modelo, com as regras do catálogo como plano B
// (agentes/criacao/proposta.py); aqui são regras por palavra-chave sobre o catálogo do mock.

import { ficha as fichaFerramenta, motivoBloqueio } from "./permissoes.js";
import { custoSimulado } from "./dados.js";

const semAcento = (t) => t.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

export const FERRAMENTA_QUE_FALTA = "solicitar_ferramenta_ausente";

export const MAPA_DADOS = [
  { chave: "clientes", rotulo: "Cadastro de clientes", teste: /cliente|lojista|cadastro/, ferramentas: ["consultar_cliente", "buscar_clientes"] },
  { chave: "transacoes", rotulo: "Transações e vendas", teste: /transac|venda|extrato|concilia|recebiv/, ferramentas: ["consultar_transacoes_cliente"] },
  { chave: "faturas", rotulo: "Faturas, multas e cobrança", teste: /fatura|cobranc|multa|juros|atraso|inadimpl/, ferramentas: ["calcular_multa_atraso", "listar_faturas_em_atraso"] },
  { chave: "chamados", rotulo: "Chamados e histórico de contato", teste: /chamado|ticket|reclama|contato/, ferramentas: ["listar_tickets_cliente", "consultar_ticket", "consultar_historico_contato"] },
  { chave: "indicadores", rotulo: "Indicadores e relatórios", teste: /relatorio|receita|indicador|nps|contestac|volume/, ferramentas: ["resumir_receita_periodo", "consultar_taxa_contestacao_mensal", "resumir_volume_tickets"] },
  { chave: "email", rotulo: "Envio de e-mails", teste: /e-?mail|enviar|avisar|notific/, ferramentas: ["enviar_email"] },
  { chave: "enderecos", rotulo: "Endereços por CEP", teste: /\bcep\b|endereco/, ferramentas: ["consultar_endereco_cep"] },
];

const USOS_PADRAO = 50;
const MINUTOS_POUPADOS_POR_USO = 15;
const TOKENS_POR_PASSO = 3100; // medido com o Qwen3 (criacao_de_agentes.TOKENS_POR_PASSO)
const TOKENS_DE_SAIDA_POR_PASSO = 100; // estimativa, como no back-end
const PASSOS_SEM_FERRAMENTA = 4;
const MAXIMO_DE_PASSOS = 50; // o mesmo do motor (agente.MAX_PASSOS); com até 20 ferramentas na ficha o teto não chega a valer
const PERGUNTA_DO_AJUSTE_VAGO = "O que você quer melhorar? Posso deixar o roteiro mais curto, mudar o jeito de falar ou trocar as ferramentas.";
const MENSAGENS_GUARDADAS = 20;
const MAXIMO_DE_FERRAMENTAS = 6;
const RISCO_ORDEM = ["baixo", "medio", "alto"];

const NOMES_PADRAO = { Financeiro: "Assistente Financeiro", AtendimentoCliente: "Assistente de Atendimento" };
const NOMES_POR_DADO = [
  ["chamados", "Resumo de Chamados"],
  ["faturas", "Assistente de Cobrança"],
  ["indicadores", "Relatório de Indicadores"],
  ["transacoes", "Consulta de Transações"],
  ["clientes", "Consulta de Clientes"],
];

export function novoRascunho(descricao, usuario, u2) {
  const norm = semAcento(descricao);
  const chaves = MAPA_DADOS.filter((m) => m.teste.test(norm)).map((m) => m.chave);
  const base = { etapa: "proposta", descricao, area: usuario.area, respostas: {}, conversa: [], testado: false, agente_id: null };
  if (chaves.length) return montar({ ...base, perguntas: [] }, chaves, u2, USOS_PADRAO);
  // Sem nenhuma pista, uma pergunta só: o que o agente precisa consultar.
  return {
    ...base,
    perguntas: [{
      id: "dados",
      texto: "Quais dados o agente precisa consultar?",
      multipla: true,
      opcoes: MAPA_DADOS.filter((m) => m.chave !== "email").map(({ chave, rotulo }) => ({ valor: chave, rotulo })),
      sugestao: [],
    }],
    ficha: montarFicha(descricao, [], u2, USOS_PADRAO, usuario.area).ficha,
    mensagem: "Não identifiquei os dados envolvidos. Escolha abaixo o que o agente precisa consultar.",
  };
}

export function aplicarRespostas(rascunho, respostas, u2) {
  const todas = { ...rascunho.respostas, ...respostas };
  const chaves = Array.isArray(todas.dados) ? todas.dados : [];
  return montar({ ...rascunho, respostas: todas, perguntas: [] }, chaves, u2, rascunho.ficha.usos_mes_estimados);
}

function montar(rascunho, chaves, u2, usos) {
  const { ficha, mensagem } = montarFicha(rascunho.descricao, chaves, u2, usos, rascunho.area);
  return { ...rascunho, ficha, mensagem };
}

function montarFicha(descricao, chaves, u2, usos, area) {
  const blocos = MAPA_DADOS.filter((m) => chaves.includes(m.chave));
  const candidatas = blocos.flatMap((b) => b.ferramentas.map((nome) => ({ nome, bloco: b })))
    .filter(({ nome }) => fichaFerramenta(nome));
  const liberadas = candidatas.filter(({ nome }) => motivoBloqueio(fichaFerramenta(nome), u2) === null && fichaFerramenta(nome).status === "ativa");
  const escolhidas = liberadas.slice(0, MAXIMO_DE_FERRAMENTAS);
  const removidas = candidatas
    .filter(({ nome }) => motivoBloqueio(fichaFerramenta(nome), u2) !== null)
    .map(({ nome }) => nome)
    .slice(0, 3);
  const nome = (NOMES_POR_DADO.find(([chave]) => chaves.includes(chave)) ?? [null, NOMES_PADRAO[area] ?? "Assistente"])[1];
  const objetivo = descricao.trim().split(/(?<=[.!?])\s/)[0].slice(0, 300);
  const fichaBase = {
    nome,
    objetivo,
    instrucoes: roteiroPadrao(escolhidas.map(({ nome: n }) => n)),
    ferramentas: [...escolhidas.map(({ nome: n }) => n), FERRAMENTA_QUE_FALTA],
    por_que: Object.fromEntries(escolhidas.map(({ nome: n, bloco }) => [n, `Para ${bloco.rotulo.toLowerCase()}.`])),
    removidas,
  };
  const mensagem = escolhidas.length
    ? (removidas.length ? "Montei o agente. Tirei da proposta ferramentas que o seu cargo não usa; veja o motivo abaixo." : "Montei o agente. Leia o roteiro, ajuste o que quiser e teste antes de criar.")
    : "Não achei ferramentas liberadas para esse pedido. Descreva de outro jeito ou escolha ferramentas à mão.";
  return { ficha: completarFicha(fichaBase, u2, usos), mensagem };
}

function roteiroPadrao(nomes) {
  const passos = ["Entenda o pedido e pergunte o que faltar, como o código do lojista."];
  for (const nome of nomes) passos.push(`Use ${nome}: ${fichaFerramenta(nome)?.descricao ?? "consulte o que o pedido precisa"}`.replace(/\.?$/, "."));
  if (nomes.some((n) => fichaFerramenta(n)?.acesso === "escrita")) passos.push("Antes de qualquer envio ou alteração, mostre o que vai fazer e espere a confirmação.");
  passos.push("Responda de forma curta e clara, sem inventar dados.");
  return passos.map((p, i) => `${i + 1}. ${p}`).join("\n");
}

function detalharFerramenta(nome, u2, porQue) {
  const f = fichaFerramenta(nome);
  if (!f) return null;
  const motivo = motivoBloqueio(f, u2);
  return {
    nome: f.nome,
    area: f.area,
    descricao: f.descricao,
    acesso: f.acesso,
    sensibilidade: f.sensibilidade,
    status: f.status,
    liberada: motivo === null,
    motivo,
    por_que: porQue?.[nome] ?? null,
  };
}

/** Recalcula risco, custo, economia e avisos a cada mudança da ficha. */
export function completarFicha(ficha, u2, usosMes) {
  const nomes = [...new Set(ficha.ferramentas.map((f) => (typeof f === "string" ? f : f.nome)))];
  const detalhes = nomes.map((nome) => detalharFerramenta(nome, u2, ficha.por_que)).filter(Boolean);
  const escrita = detalhes.filter((f) => f.acesso === "escrita" && f.nome !== FERRAMENTA_QUE_FALTA);
  const sensiveis = detalhes.filter((f) => f.sensibilidade === "sigilosa" || f.sensibilidade === "pessoal");
  const risco = RISCO_ORDEM[Math.max(escrita.length ? 2 : 0, sensiveis.length ? 1 : 0)];

  const avisos = [];
  for (const f of detalhes) {
    if (!f.liberada) avisos.push({ nivel: "erro", texto: `${f.nome}: ${f.motivo}` });
    else if (f.status !== "ativa") avisos.push({ nivel: "aviso", texto: `${f.nome} ainda está ${f.status}: o agente só poderá usá-la depois de ativada.` });
  }
  for (const f of escrita) avisos.push({ nivel: "info", texto: `${f.nome} é de escrita: cada uso pede a sua confirmação antes de executar.` });
  if (sensiveis.length) avisos.push({ nivel: "info", texto: "Usa dados pessoais ou sigilosos: CPF, cartão e dados bancários são mascarados antes de chegar ao modelo." });

  const removidas = (ficha.removidas ?? [])
    .filter((nome) => !nomes.includes(nome))
    .map((nome) => fichaFerramenta(nome) && { nome, descricao: fichaFerramenta(nome).descricao, motivo: motivoBloqueio(fichaFerramenta(nome), u2) })
    .filter((r) => r && r.motivo);

  return {
    nome: ficha.nome,
    objetivo: ficha.objetivo,
    area: ficha.area,
    instrucoes: ficha.instrucoes,
    por_que: ficha.por_que ?? {},
    ferramentas: detalhes,
    removidas,
    risco,
    usos_mes_estimados: usosMes,
    custo_estimado_mes: Math.round(usosMes * custoPorUso(detalhes) * 100) / 100,
    economia_horas_mes: Math.round((usosMes * MINUTOS_POUPADOS_POR_USO) / 60),
    permissoes: { ok: detalhes.every((f) => f.liberada), avisos },
  };
}

/** Um passo do motor por ferramenta, além da leitura e da resposta, até o teto de passos. */
const passosPorUso = (detalhes) =>
  Math.min(MAXIMO_DE_PASSOS, PASSOS_SEM_FERRAMENTA + detalhes.filter((f) => f.nome !== FERRAMENTA_QUE_FALTA).length);

/** O custo de um uso, com a entrada e a saída de cada passo cobradas pelo seu preço. */
const custoPorUso = (detalhes) => {
  const passos = passosPorUso(detalhes);
  const tokensDeSaida = passos * TOKENS_DE_SAIDA_POR_PASSO;
  return custoSimulado(passos * TOKENS_POR_PASSO - tokensDeSaida, tokensDeSaida);
};

/** A ficha de um agente que já existe, no formato simples do rascunho: é de onde a edição parte. */
const fichaSimplesDoAgente = (agente) => ({
  nome: agente.nome,
  objetivo: agente.objetivo ?? "",
  instrucoes: agente.instrucoes ?? "",
  ferramentas: [...(agente.ferramentas ?? []).filter((n) => n !== FERRAMENTA_QUE_FALTA && fichaFerramenta(n)), FERRAMENTA_QUE_FALTA],
});

/** Rascunho de edição: a ficha do agente, para mexer, testar e salvar como versão nova. O agente só muda ao salvar. */
export function rascunhoDeEdicao(agente, usuario, u2) {
  return {
    etapa: "proposta", descricao: agente.objetivo || agente.nome, area: usuario.area, perguntas: [], respostas: {}, conversa: [],
    ficha: completarFicha({ ...fichaSimplesDoAgente(agente), por_que: {}, removidas: [] }, u2, USOS_PADRAO),
    mensagem: "Você está editando este agente. Mude o que quiser, teste e salve a nova versão.",
    testado: false, agente_id: null,
    agente_origem: agente.id, versao_base: agente.versao ?? 0,
  };
}

/** Uma frase por coisa que muda no agente se a edição for salva agora (a mesma conta do back-end). */
export function mudancasDaEdicao(agente, ficha) {
  const antes = fichaSimplesDoAgente(agente);
  const depois = comoEdicao(ficha);
  return [
    ...(depois.nome !== antes.nome ? [`nome trocado para "${depois.nome}"`] : []),
    ...(depois.objetivo !== antes.objetivo ? ["objetivo reescrito"] : []),
    ...depois.ferramentas.filter((n) => !antes.ferramentas.includes(n)).map((n) => `${n} entrou na ficha`),
    ...antes.ferramentas.filter((n) => !depois.ferramentas.includes(n)).map((n) => `${n} saiu da ficha`),
    ...(depois.instrucoes !== antes.instrucoes ? ["roteiro reescrito"] : []),
  ];
}

const comoEdicao = (ficha) => ({
  nome: ficha.nome,
  objetivo: ficha.objetivo,
  area: ficha.area,
  instrucoes: ficha.instrucoes,
  por_que: ficha.por_que,
  removidas: ficha.removidas.map((r) => r.nome),
  ferramentas: ficha.ferramentas.map((f) => f.nome),
});

/** Ajuste em linguagem simples: troca o nome, põe ou tira ferramenta, ou acrescenta um passo ao roteiro. */
export function aplicarAjuste(rascunho, texto, u2) {
  const norm = semAcento(texto);
  const ficha = comoEdicao(rascunho.ficha);
  const mudancas = [];

  // O nome acaba na aspa, na pontuação ou onde começa outro pedido ("... Balcão e tire a consulta de chamados").
  const nome = texto.match(/(?:chame|chamar|renomei[ae]|nome)\s*(?:o agente\s*)?(?:de|para|como|:)\s*["“']?([^"”'\n.,]{3,60}?)(?=\s+e\s+(?:tire|retire|remova|adicione|inclua|coloque|use|mude|deixe)\b|["”'.,\n]|$)/i);
  if (nome) {
    ficha.nome = nome[1].trim();
    mudancas.push(`nome trocado para "${ficha.nome}"`);
  }

  const remover = /(remov|tir[ae]|sem |exclu|nao precisa)/.test(norm);
  const adicionar = /(adicion|inclu|coloc|tambem|acrescent)/.test(norm);
  const alvos = [...new Set([
    ...MAPA_DADOS.filter((m) => m.teste.test(norm)).flatMap((b) => b.ferramentas),
    ...MAPA_DADOS.flatMap((m) => m.ferramentas).filter((n) => norm.includes(n)),
  ])].filter((n) => fichaFerramenta(n));

  if (/so consult|sem escrita|nao (pode )?envi/.test(norm)) {
    const antes = ficha.ferramentas.length;
    ficha.ferramentas = ficha.ferramentas.filter((n) => n === FERRAMENTA_QUE_FALTA || fichaFerramenta(n)?.acesso !== "escrita");
    if (ficha.ferramentas.length !== antes) mudancas.push("ferramentas de escrita saíram da ficha");
  } else if (alvos.length && remover) {
    const saem = alvos.filter((n) => ficha.ferramentas.includes(n) && n !== FERRAMENTA_QUE_FALTA);
    ficha.ferramentas = ficha.ferramentas.filter((n) => !saem.includes(n));
    saem.forEach((n) => mudancas.push(`${n} saiu da ficha`));
  } else if (alvos.length && adicionar) {
    const novas = alvos.filter((n) => !ficha.ferramentas.includes(n) && motivoBloqueio(fichaFerramenta(n), u2) === null);
    ficha.ferramentas = [...ficha.ferramentas.filter((n) => n !== FERRAMENTA_QUE_FALTA), ...novas, FERRAMENTA_QUE_FALTA];
    novas.forEach((n) => mudancas.push(`${n} entrou na ficha`));
  }

  // Reclamação sem direção ("ficou ruim") não vira passo do roteiro: a plataforma pergunta o que melhorar.
  const soReclama = /\b(ruim|pessim\w*|horriv\w*|odiei|tosc\w*|merda|nao gostei|nada a ver|nao ficou bom)\b/.test(norm);
  if (!mudancas.length && !soReclama && texto.trim().length >= 12) {
    const numero = ficha.instrucoes.split("\n").length + 1;
    ficha.instrucoes = `${ficha.instrucoes}\n${numero}. ${texto.trim().replace(/\.?$/, ".")}`;
    mudancas.push("acrescentei o seu pedido como um passo do roteiro");
  }

  const mensagem = mudancas.length
    ? `Feito: ${mudancas.join("; ")}.`
    : soReclama ? PERGUNTA_DO_AJUSTE_VAGO : "Não encontrei o que mudar com esse pedido. Tente dizer de outro jeito.";
  const conversa = [...(rascunho.conversa ?? []), { autor: "pessoa", texto: texto.trim() }, { autor: "plataforma", texto: mensagem }]
    .slice(-MENSAGENS_GUARDADAS);
  return {
    ...rascunho,
    ficha: completarFicha(ficha, u2, rascunho.ficha.usos_mes_estimados),
    mensagem,
    conversa,
  };
}

/** Edição direta da ficha pela tela: só o que veio muda. */
export function editarFicha(rascunho, parcial, u2) {
  const atual = comoEdicao(rascunho.ficha);
  const ferramentas = parcial.ferramentas
    ? [...new Set(parcial.ferramentas.filter((n) => n !== FERRAMENTA_QUE_FALTA)), FERRAMENTA_QUE_FALTA]
    : atual.ferramentas;
  const ficha = {
    ...atual,
    ...(parcial.nome !== undefined ? { nome: String(parcial.nome).slice(0, 80) } : {}),
    ...(parcial.objetivo !== undefined ? { objetivo: String(parcial.objetivo).slice(0, 300) } : {}),
    ...(parcial.instrucoes !== undefined ? { instrucoes: String(parcial.instrucoes).slice(0, 2000) } : {}),
    ferramentas,
  };
  const usos = parcial.usos_mes_estimados ?? rascunho.ficha.usos_mes_estimados;
  return { ...rascunho, ficha: completarFicha(ficha, u2, usos), mensagem: null };
}
