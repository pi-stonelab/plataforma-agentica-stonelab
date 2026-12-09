// Automações simuladas (modo mock): agenda, execuções de exemplo, pendências, sugestões, a leitura da frase ("Entendi assim")
// e a criação pelo chat (ferramenta `criar_automacao`). Segue a seção 6.7 de frontend/CONTRATO_API.md.
// No produto, quem decide tudo isso é o back-end.
//
// Não há agendador aqui: a próxima execução é só calculada. "Rodar agora" cria uma execução que termina sozinha
// alguns segundos depois (na próxima consulta), com uma conversa de exemplo.

import { ErroApi } from "../api.js";
import { DONO_DA_PLATAFORMA, USUARIOS } from "./dados.js";
import { calcularUso, turno } from "./motor.js";
import { pode, usuarioCamada2 } from "./permissoes.js";

const HORA_MS = 3600000;
const DIA_MS = 86400000;
const BRASILIA_MS = 3 * HORA_MS; // UTC-3, sem horário de verão desde 2019
const SEGUNDOS_RODANDO = 5;
const MAXIMO_DE_ATIVAS = 10;
const MAXIMO_DE_FALHAS = 3;
const EXECUCOES_NO_DETALHE = 20;
const PERFIS_SEM_AUTOMACAO = ["AdminGlobal", "Auditor", "GestorDeAcessos"];

const NOMES_DOS_DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"];
const semAcento = (texto) => texto.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const doisDigitos = (n) => String(n).padStart(2, "0");

// Dado pessoal que a instrução não pode ter (o back-end usa ferramentas/mascara.py).
const DADO_PESSOAL = [
  /\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b/,
  /\b(?:\d[ -]?){13,19}\b/,
  /[\w.+-]+@[\w-]+\.[\w.-]+/,
  /\(?\b\d{2}\)?\s?9?\d{4}[- ]?\d{4}\b/,
];
const MENSAGEM_DADO_PESSOAL = "Não escreva CPF, cartão, e-mail nem telefone aqui. Use o código do lojista (como M00001): o agente consulta o resto.";

// ---------- agenda (horário de Brasília) ----------
const valeNoDia = ({ frequencia, dias_semana: dias }, diaDaSemanaUtc) => {
  const segunda0 = (diaDaSemanaUtc + 6) % 7;
  return frequencia === "diaria" || (frequencia === "dias_uteis" && segunda0 < 5) || (frequencia === "semanal" && dias.includes(segunda0));
};

const instanteDeBrasilia = (ano, mes, dia, hora, minuto) => Date.UTC(ano, mes, dia, hora, minuto) + BRASILIA_MS;

const dataDeBrasilia = (instante) => new Date(instante - BRASILIA_MS).toISOString().slice(0, 10);

function instanteDaData(data, hora) {
  const [ano, mes, dia] = data.split("-").map(Number);
  const [h, minuto] = hora.split(":").map(Number);
  return instanteDeBrasilia(ano, mes - 1, dia, h, minuto);
}

/** Os instantes da agenda a partir de `desde` (exclusive), em ordem, até `quantidade`. */
function proximasOcorrencias(automacao, quantidade, desde = Date.now()) {
  if (automacao.frequencia === "uma_vez") {
    const instante = instanteDaData(automacao.data, automacao.hora);
    return instante > desde ? [instante] : [];
  }
  const [hora, minuto] = automacao.hora.split(":").map(Number);
  const relogio = new Date(desde - BRASILIA_MS);
  const achadas = [];
  for (let i = 0; i <= 400 && achadas.length < quantidade; i++) {
    const instante = instanteDeBrasilia(relogio.getUTCFullYear(), relogio.getUTCMonth(), relogio.getUTCDate() + i, hora, minuto);
    if (instante > desde && valeNoDia(automacao, new Date(instante - BRASILIA_MS).getUTCDay())) achadas.push(instante);
  }
  return achadas;
}

/** As ocorrências já passadas, da mais recente para a mais antiga. */
function ocorrenciasAnteriores(automacao, quantidade, ate = Date.now()) {
  if (automacao.frequencia === "uma_vez") {
    const instante = instanteDaData(automacao.data, automacao.hora);
    return instante < ate ? [instante] : [];
  }
  const [hora, minuto] = automacao.hora.split(":").map(Number);
  const relogio = new Date(ate - BRASILIA_MS);
  const achadas = [];
  for (let i = 0; i <= 120 && achadas.length < quantidade; i++) {
    const instante = instanteDeBrasilia(relogio.getUTCFullYear(), relogio.getUTCMonth(), relogio.getUTCDate() - i, hora, minuto);
    if (instante < ate && valeNoDia(automacao, new Date(instante - BRASILIA_MS).getUTCDay())) achadas.push(instante);
  }
  return achadas;
}

const iso = (instante) => new Date(instante).toISOString();

/** ISO com -03:00, como o back-end devolve. */
const isoDeBrasilia = (instante) => `${new Date(instante - BRASILIA_MS).toISOString().slice(0, 19)}-03:00`;

function rotuloDaData(instante) {
  const d = new Date(instante - BRASILIA_MS);
  return `${doisDigitos(d.getUTCDate())}/${doisDigitos(d.getUTCMonth() + 1)} ${doisDigitos(d.getUTCHours())}:${doisDigitos(d.getUTCMinutes())}`;
}

function textoDaAgenda({ frequencia, dias_semana: dias, hora, data }) {
  if (frequencia === "uma_vez") {
    const [ano, mes, dia] = data.split("-");
    if (data === dataDeBrasilia(Date.now())) return `Hoje, ${dia}/${mes} às ${hora}`;
    if (data === dataDeBrasilia(Date.now() + 86400000)) return `Amanhã, ${dia}/${mes} às ${hora}`;
    return `Uma vez, em ${dia}/${mes}/${ano} às ${hora}`;
  }
  if (frequencia === "diaria") return `Todo dia às ${hora}`;
  if (frequencia === "dias_uteis") return `Dias úteis às ${hora}`;
  const nomes = [...dias].sort().map((d) => NOMES_DOS_DIAS[d]);
  const lista = nomes.length === 1 ? nomes[0] : `${nomes.slice(0, -1).join(", ")} e ${nomes.at(-1)}`;
  return `${dias.every((d) => d >= 5) ? "Todo" : "Toda"} ${lista} às ${hora}`;
}

// ---------- resultados de exemplo ----------
const RESULTADOS_DE_EXEMPLO = [
  {
    teste: /liquida/, ferramenta: "consultar_transacoes_cliente",
    texto: "Conferi as liquidações de ontem. 2 falharam e precisam de atenção:\n• M00003 · R$ 1.480,00 · recusada pelo banco\n• M00011 · R$ 312,50 · conta divergente\nAs outras 118 liquidações foram concluídas.",
  },
  {
    teste: /contesta|chargeback/, ferramenta: "consultar_transacoes_cliente",
    texto: "Há 2 contestações perto do prazo de resposta:\n• M00007 · R$ 640,00 · vence em 2 dias\n• M00012 · R$ 89,90 · vence amanhã\nNenhuma outra vence nesta semana.",
  },
  {
    teste: /fatura/, ferramenta: "listar_faturas_em_atraso",
    texto: "Faturas em atraso na sua carteira: 3.\n• M00002 · R$ 1.250,00 · 15 dias\n• M00005 · R$ 480,00 · 7 dias\n• M00009 · R$ 2.100,00 · 32 dias\nTotal devido: R$ 3.830,00.",
  },
  {
    teste: /chamado|ticket/, ferramenta: "listar_tickets_cliente",
    texto: "Chamados abertos agora: 4. Dois estão sem resposta há mais de 24 horas (M00004 e M00010).",
  },
];
const RESULTADO_GENERICO = { ferramenta: null, texto: "Rodei o pedido e não encontrei nada que precise da sua atenção hoje." };
const TEXTO_SEM_NOVIDADES = "SEM NOVIDADES. Nada mudou desde a última execução.";

function trajetoriaDe(ferramenta) {
  const passos = [{ acao: "LER", alvo: "", resumo: "índice lido" }];
  if (ferramenta) passos.push({ acao: "USAR", alvo: ferramenta, resumo: `'${ferramenta}' executada: sucesso` });
  passos.push({ acao: "FINAL", alvo: "", resumo: "resposta final entregue" });
  return passos.map((p, i) => ({ passo: i + 1, status: "ok", tipo_erro: null, ...p }));
}

function resultadoDeExemplo(instrucao, agente, semNovidades) {
  const alvo = RESULTADOS_DE_EXEMPLO.find((r) => r.teste.test(semAcento(instrucao))) ?? RESULTADO_GENERICO;
  const ferramenta = alvo.ferramenta && agente.ferramentas.includes(alvo.ferramenta) ? alvo.ferramenta : null;
  const trajetoria = trajetoriaDe(ferramenta);
  return { resposta: semNovidades ? TEXTO_SEM_NOVIDADES : alvo.texto, tipo: "final", trajetoria, confirmacao: null, pendente: null, uso: calcularUso(trajetoria.length) };
}

function resultadoDeFalha() {
  return { resposta: "Não consegui terminar esta execução. O motivo está no histórico da automação.", tipo: "final", trajetoria: [], confirmacao: null, pendente: null, uso: null };
}

function situacaoDoResultado(resultado) {
  if (resultado.tipo === "pergunta" || resultado.confirmacao) return "aguardando_voce";
  return /^\s*sem novidades/i.test(resultado.resposta) ? "sem_novidades" : "concluida";
}

// ---------- frase → "Entendi assim" ----------
const PALAVRAS_SOLTAS = new Set(["da", "de", "do", "das", "dos", "e", "a", "o", "as", "os", "em", "para", "que", "com", "por"]);

function lerFrequencia(texto) {
  if (/dias? uteis|segunda a sexta|seg a sex/.test(texto)) return { frequencia: "dias_uteis", dias_semana: [] };
  const dias = NOMES_DOS_DIAS.map((nome, valor) => [semAcento(nome), valor])
    .filter(([nome]) => new RegExp(`\\b${nome}s?\\b`).test(texto)).map(([, valor]) => valor);
  if (dias.length) return { frequencia: "semanal", dias_semana: dias };
  if (/todo dia|todos os dias|diari|todo santo dia|toda manha|toda tarde|toda noite/.test(texto)) return { frequencia: "diaria", dias_semana: [] };
  return null;
}

function lerHora(texto) {
  if (/meio[- ]dia/.test(texto)) return "12:00";
  const m = texto.match(/\b(\d{1,2})(?::|h|\s*horas?\b)\s*(\d{2})?\b/);
  if (!m) return null;
  let hora = Number(m[1]);
  const minuto = Number(m[2] ?? 0);
  if (/\b(da tarde|da noite)\b/.test(texto) && hora < 12) hora += 12;
  return hora < 24 && minuto < 60 ? `${doisDigitos(hora)}:${doisDigitos(minuto)}` : null;
}

function limparInstrucao(frase) {
  const virgula = frase.indexOf(",");
  const inicio = semAcento(frase.slice(0, virgula));
  const ehAgenda = virgula > 0 && (lerFrequencia(inicio) || lerHora(inicio));
  const resto = (ehAgenda ? frase.slice(virgula + 1) : frase).trim();
  return resto.charAt(0).toUpperCase() + resto.slice(1);
}

function nomeDaInstrucao(instrucao) {
  const palavras = instrucao.replace(/[.!?]+$/, "").split(/\s+/);
  let nome = "";
  for (const palavra of palavras) {
    if (`${nome} ${palavra}`.trim().length > 45) break;
    nome = `${nome} ${palavra}`.trim();
  }
  const partes = nome.split(" ");
  while (partes.length > 1 && PALAVRAS_SOLTAS.has(partes.at(-1).toLowerCase())) partes.pop();
  return partes.join(" ");
}

// Trechos que dizem quando rodar ("toda segunda", "dias úteis", "às 9h"). Procurados no texto sem acento e cortados do original.
const DIAS_SEM_ACENTO = NOMES_DOS_DIAS.map(semAcento).join("|");
const TRECHO_DA_AGENDA = new RegExp(`(?<![a-z0-9])(?:${[
  "(?:de\\s+)?segunda\\s+a\\s+sexta(?:-feira)?",
  "(?:nos?\\s+)?dias?\\s+uteis",
  `tod[oa]s?\\s+(?:(?:os|as)\\s+)?(?:dias?|manha|tarde|noite|semanas?|${DIAS_SEM_ACENTO})s?(?:-feira)?`,
  "diariamente",
  `(?:(?:nas?|aos?|as?)\\s+)?(?:${DIAS_SEM_ACENTO})s?(?:-feira)?`,
  "(?:(?:as|a|ao)\\s+)?(?:\\d{1,2}(?::\\d{2}|h(?:\\s*\\d{2})?)|meio[- ]dia)(?:\\s+(?:da|de)\\s+(?:manha|tarde|noite|madrugada))?",
  "(?:as|a|ao)\\s+\\d{1,2}\\s*horas?",
  "daqui\\s+a\\s+(?:\\d{1,3}|uma?|duas?|tres|quatro|cinco|seis|dez|meia)\\s*(?:horas?|minutos?|min|dias?)",
  "depois\\s+de\\s+amanha",
  "amanha",
  "\\d{1,2}/\\d{1,2}(?:/\\d{4})?",
].join("|")})(?![a-z0-9])`, "g");

/** O que a mensagem pede, sem a parte da agenda. Vazio quando a mensagem só diz quando rodar. */
function tirarAAgenda(texto) {
  const original = texto.normalize("NFC");
  let resto = "";
  let fim = 0;
  for (const trecho of semAcento(original).matchAll(TRECHO_DA_AGENDA)) {
    resto += `${original.slice(fim, trecho.index)} `;
    fim = trecho.index + trecho[0].length;
  }
  resto += original.slice(fim);
  const palavras = resto.replace(/\s+/g, " ").replace(/\s+([,.;:!?])/g, "$1").replace(/^(?:[\s,;:.\-–]+|e\s+)+|[\s,;:\-–]+$/gi, "").split(" ");
  while (palavras.length && PALAVRAS_SOLTAS.has(palavras.at(-1).toLowerCase())) palavras.pop();
  const pedido = palavras.join(" ").trim();
  return pedido.length < 3 ? "" : pedido.charAt(0).toUpperCase() + pedido.slice(1);
}

/** Junta o pedido que já estava na conversa com o que a resposta acrescentou. `foco` é a parte que dá o nome. */
function juntarPedidos(anterior, novo) {
  if (!anterior || !novo) return { pedido: anterior || novo, foco: anterior || novo };
  const [a, n] = [semAcento(anterior), semAcento(novo)];
  if (a.includes(n)) return { pedido: anterior, foco: anterior };
  if (n.includes(a)) return { pedido: novo, foco: novo };
  return { pedido: `${anterior.replace(/[.!?]+$/, "")}. ${novo}`, foco: novo };
}

/** O agente com mais palavras em comum com o pedido. Sem um vencedor claro, o agente geral, com a dedução. */
function escolherAgente(texto, agentes) {
  const geral = agentes.find((a) => a.dono === DONO_DA_PLATAFORMA);
  const palavras = new Set(texto.split(/\W+/).filter((p) => p.length > 3));
  const pontos = (a) => new Set(semAcento(`${a.nome} ${a.objetivo}`).split(/\W+/).filter((p) => p.length > 3 && palavras.has(p))).size;
  const [melhor, segundo] = agentes.filter((a) => a !== geral).map((a) => ({ a, pontos: pontos(a) })).sort((x, y) => y.pontos - x.pontos);
  if (melhor?.pontos > 0 && melhor.pontos > (segundo?.pontos ?? 0)) return { agente: melhor.a, deducao: null };
  const empate = melhor?.pontos > 0;
  return {
    agente: geral ?? melhor.a,
    deducao: `${empate ? "mais de um agente combina com o pedido" : "não achei um agente que combine com o pedido"}: usei o agente geral`,
  };
}

const NUMEROS_POR_EXTENSO = { um: 1, uma: 1, dois: 2, duas: 2, tres: 3, quatro: 4, cinco: 5, seis: 6, dez: 10, meia: 0.5 };

/** "Daqui a 2 horas", "amanhã às 9h", "dia 15/12 às 8h": uma execução só. Null se o texto pede repetição ou não marca um dia. */
function lerExecucaoUnica(texto, agora = Date.now()) {
  if (lerFrequencia(texto)) return null;
  const deducoes = [];
  const comHoraPadrao = (resto) => lerHora(resto) ?? (deducoes.push("você não disse o horário: usei 09:00"), "09:00");
  const daqui = texto.match(/daqui a (\d{1,3}|uma?|duas?|tres|quatro|cinco|seis|dez|meia)\s*(horas?|minutos?|min|dias?)\b/);
  if (daqui) {
    const quantidade = NUMEROS_POR_EXTENSO[daqui[1]] ?? Number(daqui[1]);
    if (daqui[2].startsWith("dia")) {
      return { frequencia: "uma_vez", dias_semana: [], hora: comHoraPadrao(texto.replace(daqui[0], "")), data: dataDeBrasilia(agora + quantidade * 86400000), deducoes };
    }
    const unidade = daqui[2].startsWith("min") ? 60000 : 3600000;
    const instante = Math.floor((agora + quantidade * unidade) / 60000) * 60000 + 60000;
    const relogio = new Date(instante - BRASILIA_MS).toISOString();
    return { frequencia: "uma_vez", dias_semana: [], hora: relogio.slice(11, 16), data: relogio.slice(0, 10), deducoes };
  }
  const dia = texto.match(/\b(depois de amanha|amanha)\b/);
  if (dia) {
    const data = dataDeBrasilia(agora + (dia[1] === "amanha" ? 1 : 2) * 86400000);
    return { frequencia: "uma_vez", dias_semana: [], hora: comHoraPadrao(texto.replace(dia[0], "")), data, deducoes };
  }
  const numerica = texto.match(/\b(\d{1,2})\/(\d{1,2})(?:\/(\d{4}))?\b/);
  if (numerica) {
    const hoje = dataDeBrasilia(agora);
    const mes = doisDigitos(Number(numerica[2]));
    const dia = doisDigitos(Number(numerica[1]));
    let ano = numerica[3] ?? hoje.slice(0, 4);
    if (!numerica[3] && `${ano}-${mes}-${dia}` < hoje) ano = String(Number(ano) + 1);
    return { frequencia: "uma_vez", dias_semana: [], hora: comHoraPadrao(texto.replace(numerica[0], "")), data: `${ano}-${mes}-${dia}`, deducoes };
  }
  return null;
}

/** A agenda que o texto diz. O que faltar vira dedução: sem horário, 09:00; sem frequência, dias úteis. */
function lerAgenda(texto) {
  const unica = lerExecucaoUnica(texto);
  if (unica) return unica;
  const deducoes = [];
  const agenda = lerFrequencia(texto) ?? (deducoes.push("você não disse com que frequência: usei dias úteis"), { frequencia: "dias_uteis", dias_semana: [] });
  const hora = lerHora(texto) ?? (deducoes.push("você não disse o horário: usei 09:00"), "09:00");
  return { ...agenda, hora, deducoes };
}

// ---------- pedido feito no chat (ferramenta `criar_automacao`) ----------
const PEDIDO_DE_CRIAR = /^\s*(?:quero\s+)?criar\s+(?:uma\s+)?automa[cç][aã]o\s*:?\s*/i;
const PERGUNTA_DO_QUE_E_DO_QUANDO = "O que o agente deve fazer, e quando? Por exemplo: toda segunda às 9h, liste as faturas em atraso da minha carteira.";
const PERGUNTA_DO_QUE = "O que o agente deve fazer nessa agenda? Por exemplo: liste as faturas em atraso da minha carteira.";
const PERGUNTA_DO_QUANDO = "Quando a automação deve rodar? Por exemplo: toda segunda às 9h, todo dia às 8h ou nos dias úteis.";
const AVISO_DA_AGENDA_DEDUZIDA = "Confira a agenda: eu deduzi parte dela.";

const deducoesEmTexto = (deducoes) => `${deducoes.map((d) => d.charAt(0).toUpperCase() + d.slice(1)).join(". ")}.`;

// ---------- sugestões ----------
/**
 * Pedidos que o time costuma fazer (DOC-MOCK §9 e os casos de uso do mock). `agente` é o preferido: quem não o executa
 * recebe o agente geral. `perfis` restringe a sugestão (sem ele, vale para quem usa ferramentas na área).
 */
const SUGESTOES = [
  {
    id: "faturas-vencidas", areas: ["Financeiro"], agente: "ag-cobranca",
    titulo: "Faturas vencidas", descricao: "Toda segunda, a lista das faturas em atraso da sua carteira e o valor devido.",
    nome: "Faturas vencidas da semana", instrucao: "Liste as faturas em atraso da minha carteira e some o valor devido.",
    frequencia: "semanal", dias_semana: [0], hora: "09:00",
  },
  {
    id: "contestacoes-no-prazo", areas: ["Financeiro"], agente: "ag-cobranca",
    titulo: "Contestações perto do prazo", descricao: "Todo dia, um aviso das contestações que estão perto de vencer.",
    nome: "Contestações perto do prazo", instrucao: "Me diga quais contestações de lojistas estão perto do prazo de resposta.",
    frequencia: "diaria", dias_semana: [], hora: "08:00",
  },
  {
    id: "liquidacoes-que-falharam", areas: ["Financeiro"], agente: "ag-cobranca",
    titulo: "Liquidações que falharam", descricao: "Nos dias úteis, o que falhou na liquidação do dia anterior.",
    nome: "Liquidações que falharam", instrucao: "Confira as liquidações que falharam ontem e me conte o que precisa de atenção.",
    frequencia: "dias_uteis", dias_semana: [], hora: "07:30",
  },
  {
    id: "resumo-da-semana", areas: ["Financeiro"], perfis: ["Supervisor"], agente: "ag-relatorio",
    titulo: "Resumo da semana", descricao: "Toda sexta, o que mudou na receita da semana.",
    nome: "Resumo da semana", instrucao: "Monte o resumo da receita da semana e me conte o que mudou.",
    frequencia: "semanal", dias_semana: [4], hora: "17:00",
  },
  {
    id: "chamados-parados", areas: ["AtendimentoCliente"], agente: "ag-chamados",
    titulo: "Chamados parados", descricao: "Todo dia, os chamados da sua carteira abertos há mais de 3 dias.",
    nome: "Chamados abertos há mais de 3 dias", instrucao: "Liste os chamados abertos há mais de 3 dias dos lojistas da minha carteira.",
    frequencia: "diaria", dias_semana: [], hora: "08:30",
  },
  {
    id: "resumo-dos-chamados", areas: ["AtendimentoCliente"], agente: "ag-chamados",
    titulo: "Resumo dos chamados da semana", descricao: "Toda sexta, um resumo do que foi aberto e resolvido na semana.",
    nome: "Resumo dos chamados da semana", instrucao: "Resuma os chamados da semana dos lojistas da minha carteira: o que foi aberto e o que foi resolvido.",
    frequencia: "semanal", dias_semana: [4], hora: "17:00",
  },
  {
    id: "sem-contato-recente", areas: ["AtendimentoCliente"], agente: "ag-atendimento",
    titulo: "Lojistas sem contato recente", descricao: "Toda segunda, quem da sua carteira não fala com a gente há mais de 30 dias.",
    nome: "Lojistas sem contato recente", instrucao: "Liste os lojistas da minha carteira sem contato nos últimos 30 dias.",
    frequencia: "semanal", dias_semana: [0], hora: "09:00",
  },
];

// ---------- fábrica ----------
/**
 * `banco()` devolve o estado do mock; `salvar()` grava no navegador; `enviadoPorDe(usuario)` diz de qual conta o e-mail sai.
 */
export function criarAutomacoesMock({ banco, salvar, novoId, enviadoPorDe }) {
  const usuarioDe = (id) => USUARIOS.find((u) => u.id === id);
  const agenteDe = (id) => banco().agentes.find((a) => a.id === id);

  function exigirPerfil(usuario) {
    if (PERFIS_SEM_AUTOMACAO.includes(usuario.perfil)) throw new ErroApi(403, "Seu perfil não usa automações.");
  }

  function buscar(usuario, id) {
    exigirPerfil(usuario);
    const automacao = banco().automacoes.find((a) => a.id === id && a.usuario === usuario.id);
    if (!automacao) throw new ErroApi(404, "Automação não encontrada.");
    return automacao;
  }

  const agentesQuePodeUsar = (usuario) => banco().agentes.filter((a) => pode(usuario, "EXECUTAR", a));

  // ----- execuções -----
  function resultadoDaExecucao(automacao, usuario, agente, semNovidades = false) {
    const texto = semAcento(automacao.instrucao);
    const contexto = { usuario, u2: usuarioCamada2(usuario), ferramentasDoAgente: agente.ferramentas, enviadoPor: enviadoPorDe(usuario) };
    // O agente simulado já sabe pedir confirmação de e-mail e perguntar o que falta numa multa.
    if (agente.ferramentas.includes("enviar_email") && /e-?mail|envi/.test(texto)) {
      return turno({ ...contexto, texto: "Envie o resumo da semana por e-mail" });
    }
    if (/multa|juros/.test(texto) && !/\d/.test(texto)) return turno({ ...contexto, texto: "Calcule a multa de uma fatura" });
    return resultadoDeExemplo(automacao.instrucao, agente, semNovidades);
  }

  function criarConversa(automacao, inicio, fim, resultado) {
    const conversa = {
      id: novoId("cv"), usuario: automacao.usuario, agente_id: automacao.agente_id,
      criada_em: iso(inicio), atualizada_em: iso(fim),
      titulo: `${automacao.nome} · ${rotuloDaData(inicio)}`,
      origem: "automacao", automacao_id: automacao.id,
      mensagens: [
        { id: novoId("m"), autor: "usuario", texto: automacao.instrucao, criada_em: iso(inicio) },
        {
          id: novoId("m"), autor: "agente", texto: resultado.resposta, tipo: resultado.tipo, trajetoria: resultado.trajetoria, uso: resultado.uso,
          // A prévia de uma automação não expira: `expira_em: null` faz o cartão mostrar "sem prazo".
          confirmacao: resultado.confirmacao ? { ...resultado.confirmacao, expira_em: null } : null,
          criada_em: iso(fim),
        },
      ],
      pendente: resultado.pendente ?? null,
    };
    banco().conversas.push(conversa);
    return conversa;
  }

  /** Registra uma execução já pronta (usada pelo seed e quando uma execução "rodando" termina). */
  function registrarExecucao(automacao, { execucao = null, inicio, fim, origem, situacao, motivo = null, resultado = null, comConversa = true }) {
    const conversa = comConversa && resultado ? criarConversa(automacao, inicio, fim, resultado) : null;
    const pronta = {
      id: execucao?.id ?? novoId("ae"), conversa_id: conversa?.id ?? null, origem, situacao, motivo,
      inicio: iso(inicio), fim: iso(fim),
    };
    if (execucao) Object.assign(execucao, pronta, { termina_em: undefined });
    else automacao.execucoes.push(pronta);
    return pronta;
  }

  function descartarPrevias(automacao) {
    for (const execucao of automacao.execucoes) {
      const conversa = banco().conversas.find((c) => c.id === execucao.conversa_id);
      for (const mensagem of conversa?.mensagens ?? []) {
        if (mensagem.confirmacao?.situacao === "pendente") mensagem.confirmacao.situacao = "cancelada";
      }
    }
  }

  function terminar(automacao, execucao) {
    const usuario = usuarioDe(automacao.usuario);
    const agente = agenteDe(automacao.agente_id);
    const inicio = Date.parse(execucao.inicio);
    const fim = execucao.termina_em;
    if (!agente || !pode(usuario, "EXECUTAR", agente)) {
      registrarExecucao(automacao, { execucao, inicio, fim, origem: execucao.origem, situacao: "negada", motivo: "sem_acesso" });
      automacao.ativa = false;
      automacao.motivo_pausa = "sem_acesso";
      descartarPrevias(automacao);
      return;
    }
    const resultado = resultadoDaExecucao(automacao, usuario, agente, automacao.execucoes.length % 3 === 2);
    registrarExecucao(automacao, { execucao, inicio, fim, origem: execucao.origem, situacao: situacaoDoResultado(resultado), resultado });
    automacao.falhas_seguidas = 0;
  }

  /** Termina, sem barulho, as execuções "rodando" cujo tempo acabou. */
  function terminarAsPendentes(automacao) {
    for (const execucao of automacao.execucoes) {
      if (execucao.situacao === "rodando" && execucao.termina_em <= Date.now()) terminar(automacao, execucao);
    }
  }

  // ----- formato da API -----
  const ultimaExecucao = (automacao) => [...automacao.execucoes].sort((a, b) => (a.inicio < b.inicio ? 1 : -1))[0] ?? null;

  function execucaoParaApi(execucao, automacao) {
    return {
      id: execucao.id, automacao_id: automacao.id, conversa_id: execucao.conversa_id, origem: execucao.origem,
      situacao: execucao.situacao, motivo: execucao.motivo, inicio: isoDeBrasilia(Date.parse(execucao.inicio)), fim: execucao.fim ? isoDeBrasilia(Date.parse(execucao.fim)) : null,
    };
  }

  /** A execução única que já passou do horário termina como concluída (no servidor, quem faz isso é o agendador). */
  function encerrarUnicaVencida(automacao) {
    if (automacao.frequencia !== "uma_vez" || !automacao.ativa || instanteDaData(automacao.data, automacao.hora) > Date.now()) return;
    Object.assign(automacao, { ativa: false, motivo_pausa: "concluida" });
  }

  function paraApi(automacao) {
    encerrarUnicaVencida(automacao);
    const ultima = ultimaExecucao(automacao);
    return {
      id: automacao.id, nome: automacao.nome, agente_id: automacao.agente_id, agente_nome: agenteDe(automacao.agente_id)?.nome ?? "Agente removido",
      instrucao: automacao.instrucao, frequencia: automacao.frequencia, dias_semana: automacao.dias_semana, hora: automacao.hora,
      data: automacao.data ?? null,
      agenda_texto: textoDaAgenda(automacao),
      ativa: automacao.ativa, motivo_pausa: automacao.motivo_pausa, falhas_seguidas: automacao.falhas_seguidas,
      proxima_execucao: automacao.ativa && proximasOcorrencias(automacao, 1)[0] ? isoDeBrasilia(proximasOcorrencias(automacao, 1)[0]) : null,
      ultima_execucao: ultima ? { id: ultima.id, situacao: ultima.situacao, inicio: isoDeBrasilia(Date.parse(ultima.inicio)), conversa_id: ultima.conversa_id } : null,
      pendencias: automacao.execucoes.filter((e) => e.situacao === "aguardando_voce").length,
      criada_por: automacao.criada_por ?? "tela",
      criada_em: isoDeBrasilia(Date.parse(automacao.criada_em)),
    };
  }

  // ----- validação -----
  function validar(corpo, usuario, { parcial }) {
    const dados = {};
    const exigido = (campo) => !parcial || campo in corpo;
    const erro = (mensagem) => new ErroApi(422, mensagem, "validacao");

    if (exigido("nome")) {
      const nome = String(corpo.nome ?? "").trim();
      if (!nome || nome.length > 80) throw erro("Dê um nome para a automação, com até 80 caracteres.");
      dados.nome = nome;
    }
    if (exigido("instrucao")) {
      const instrucao = String(corpo.instrucao ?? "").trim();
      if (!instrucao || instrucao.length > 1000) throw erro("Escreva o que o agente deve fazer, com até 1.000 caracteres.");
      if (DADO_PESSOAL.some((regra) => regra.test(instrucao))) throw erro(MENSAGEM_DADO_PESSOAL);
      dados.instrucao = instrucao;
    }
    if (exigido("agente_id")) {
      const agente = agenteDe(corpo.agente_id);
      if (!agente || !pode(usuario, "EXECUTAR", agente)) throw new ErroApi(403, "Você não pode usar este agente.");
      dados.agente_id = agente.id;
    }
    if (exigido("frequencia")) {
      if (!["diaria", "dias_uteis", "semanal", "uma_vez"].includes(corpo.frequencia)) throw erro("Escolha a frequência: todo dia, dias úteis, semanal ou uma vez.");
      dados.frequencia = corpo.frequencia;
    }
    if (exigido("dias_semana") || dados.frequencia) {
      const dias = Array.isArray(corpo.dias_semana) ? [...new Set(corpo.dias_semana)].filter((d) => Number.isInteger(d) && d >= 0 && d <= 6).sort() : [];
      dados.dias_semana = dias;
    }
    if (exigido("hora")) {
      if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(corpo.hora ?? "")) throw erro("Use o horário no formato HH:MM.");
      dados.hora = corpo.hora;
    }
    if (dados.frequencia === "semanal" && !dados.dias_semana?.length) throw erro("Escolha ao menos um dia da semana.");
    if (dados.frequencia && dados.frequencia !== "uma_vez") dados.data = null;
    if (exigido("data") || dados.frequencia === "uma_vez") {
      if (dados.frequencia === "uma_vez" || (!dados.frequencia && corpo.data)) {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(corpo.data ?? "")) throw erro("Escolha o dia da execução.");
        dados.data = corpo.data;
      }
    }
    return dados;
  }

  function conferirLimite(usuario, ignorarId = null) {
    const ativas = banco().automacoes.filter((a) => a.usuario === usuario.id && a.ativa && a.id !== ignorarId).length;
    if (ativas >= MAXIMO_DE_ATIVAS) throw new ErroApi(422, `Você já tem ${MAXIMO_DE_ATIVAS} automações ativas. Pause uma para ativar outra.`, "validacao");
  }

  // ----- rotas -----
  function listar(usuario) {
    exigirPerfil(usuario);
    const minhas = banco().automacoes.filter((a) => a.usuario === usuario.id);
    minhas.forEach(terminarAsPendentes);
    return minhas.sort((a, b) => (a.criada_em < b.criada_em ? 1 : -1)).map(paraApi);
  }

  function detalhe(usuario, id) {
    const automacao = buscar(usuario, id);
    terminarAsPendentes(automacao);
    const execucoes = [...automacao.execucoes].sort((a, b) => (a.inicio < b.inicio ? 1 : -1)).slice(0, EXECUCOES_NO_DETALHE);
    return { ...paraApi(automacao), execucoes: execucoes.map((e) => execucaoParaApi(e, automacao)) };
  }

  function guardar(usuario, dados, { ativa = true, criadaPor }) {
    const automacao = {
      id: novoId("au"), usuario: usuario.id, ativa, motivo_pausa: ativa ? null : "manual", falhas_seguidas: 0,
      criada_por: criadaPor, criada_em: new Date().toISOString(), execucoes: [], ...dados,
    };
    banco().automacoes.push(automacao);
    salvar();
    return automacao;
  }

  const MENSAGEM_ANTECEDENCIA = "Esse horário já passou ou está a menos de 5 minutos. Escolha um horário mais à frente.";

  /** A execução única precisa estar pelo menos 5 minutos à frente. */
  function conferirAdiante({ frequencia, data, hora }) {
    if (frequencia === "uma_vez" && instanteDaData(data, hora) < Date.now() + 5 * 60000) throw new ErroApi(422, MENSAGEM_ANTECEDENCIA, "validacao");
  }

  function criar(usuario, corpo) {
    exigirPerfil(usuario);
    const dados = validar(corpo ?? {}, usuario, { parcial: false });
    if (corpo?.ativa !== false) conferirAdiante(dados);
    const ativa = corpo?.ativa !== false;
    if (ativa) conferirLimite(usuario);
    return paraApi(guardar(usuario, dados, { ativa, criadaPor: "tela" }));
  }

  function editar(usuario, id, corpo) {
    const automacao = buscar(usuario, id);
    const dados = validar(corpo ?? {}, usuario, { parcial: true });
    if (dados.frequencia && dados.frequencia !== "semanal") dados.dias_semana = [];
    if (typeof corpo.ativa === "boolean" && corpo.ativa !== automacao.ativa) {
      if (corpo.ativa) {
        conferirLimite(usuario, automacao.id);
        Object.assign(dados, { ativa: true, motivo_pausa: null, falhas_seguidas: 0 });
      } else {
        Object.assign(dados, { ativa: false, motivo_pausa: "manual" });
      }
    }
    if (automacao.frequencia === "semanal" && !(dados.dias_semana ?? automacao.dias_semana).length && !dados.frequencia) {
      throw new ErroApi(422, "Escolha ao menos um dia da semana.", "validacao");
    }
    const final = { ...automacao, ...dados };
    const mudouAAgenda = ["frequencia", "hora", "data"].some((campo) => campo in dados);
    if (final.ativa !== false && (mudouAAgenda || dados.ativa === true)) conferirAdiante(final);
    Object.assign(automacao, dados);
    salvar();
    return paraApi(automacao);
  }

  function apagar(usuario, id) {
    const automacao = buscar(usuario, id);
    descartarPrevias(automacao);
    banco().automacoes = banco().automacoes.filter((a) => a.id !== automacao.id);
    for (const conversa of banco().conversas) {
      for (const mensagem of conversa.mensagens) if (mensagem.automacao_id === automacao.id) mensagem.automacao_id = null;
    }
    salvar();
    return null;
  }

  function rodar(usuario, id) {
    const automacao = buscar(usuario, id);
    terminarAsPendentes(automacao);
    const agora = Date.now();
    const execucao = {
      id: novoId("ae"), conversa_id: null, origem: "manual", situacao: "rodando", motivo: null,
      inicio: iso(agora), fim: null, termina_em: agora + SEGUNDOS_RODANDO * 1000,
    };
    automacao.execucoes.push(execucao);
    salvar();
    return execucaoParaApi(execucao, automacao);
  }

  function pendencias(usuario) {
    exigirPerfil(usuario);
    const itens = [];
    for (const automacao of banco().automacoes.filter((a) => a.usuario === usuario.id)) {
      terminarAsPendentes(automacao);
      for (const execucao of automacao.execucoes.filter((e) => e.situacao === "aguardando_voce")) {
        const conversa = banco().conversas.find((c) => c.id === execucao.conversa_id);
        const previa = conversa?.mensagens.find((m) => m.confirmacao?.situacao === "pendente")?.confirmacao ?? null;
        itens.push({
          automacao_id: automacao.id, automacao_nome: automacao.nome, execucao_id: execucao.id, conversa_id: execucao.conversa_id,
          tipo: previa ? "confirmacao" : "pergunta", desde: isoDeBrasilia(Date.parse(execucao.fim ?? execucao.inicio)),
          confirmacao: previa,  // contrato 6.7: o cartão da prévia, só em tipo "confirmacao"
        });
      }
    }
    itens.sort((a, b) => (a.desde < b.desde ? -1 : 1));
    return { total: itens.length, itens };
  }

  function interpretar(usuario, corpo) {
    exigirPerfil(usuario);
    const frase = String(corpo?.frase ?? "").trim();
    if (!frase) throw new ErroApi(422, "Escreva o que você quer que aconteça.", "validacao");
    if (frase.length > 500) throw new ErroApi(422, "A frase pode ter até 500 caracteres.", "validacao");
    if (DADO_PESSOAL.some((regra) => regra.test(frase))) throw new ErroApi(422, MENSAGEM_DADO_PESSOAL, "validacao");
    const agentes = agentesQuePodeUsar(usuario);
    if (!agentes.length) throw new ErroApi(403, "Você ainda não pode usar nenhum agente.");

    const { deducoes, ...agenda } = lerAgenda(semAcento(frase));
    const instrucao = limparInstrucao(frase);
    const { agente, deducao } = escolherAgente(semAcento(instrucao), agentes);
    if (deducao) deducoes.push(deducao);

    const sugestao = { nome: nomeDaInstrucao(instrucao), agente_id: agente.id, instrucao, ...agenda };
    return {
      sugestao,
      entendimento: `Entendi assim: ${textoDaAgenda(sugestao).toLowerCase()}, o agente ${agente.nome} recebe este pedido: ${instrucao}`,
      deducoes,
      confianca: deducoes.length >= 2 ? "baixa" : "alta",
    };
  }

  // ----- sugestões -----
  function sugestoes(usuario) {
    exigirPerfil(usuario);
    const agentes = agentesQuePodeUsar(usuario);
    const geral = agentes.find((a) => a.dono === DONO_DA_PLATAFORMA);
    return SUGESTOES
      .filter((s) => s.areas.includes(usuario.area) && (!s.perfis || s.perfis.includes(usuario.perfil)))
      .map(({ areas, perfis, agente, ...sugestao }) => {
        const escolhido = agentes.find((a) => a.id === agente) ?? geral ?? agentes[0];
        return { ...sugestao, agente_id: escolhido.id, agente_nome: escolhido.nome };
      });
  }

  // ----- criação pelo chat (`criar_automacao`) -----
  /** A prévia do cartão: o que o agente entendeu do pedido. Devolve { erro } | { pergunta, guardar } | { campos, argumentos, aviso }. */
  function prepararPeloChat({ usuario, agente, texto, anterior }) {
    const novo = texto.replace(PEDIDO_DE_CRIAR, "").trim();
    const { pedido, foco } = juntarPedidos(anterior?.pedido, tirarAAgenda(novo));
    const sentenca = `${anterior?.agenda ?? ""} ${semAcento(novo)}`.trim();
    const temAgenda = Boolean(lerFrequencia(sentenca) || lerHora(sentenca) || lerExecucaoUnica(sentenca));
    if (!pedido) return { pergunta: temAgenda ? PERGUNTA_DO_QUE : PERGUNTA_DO_QUE_E_DO_QUANDO, guardar: { pedido: null, agenda: sentenca } };
    if (!temAgenda) return { pergunta: PERGUNTA_DO_QUANDO, guardar: { pedido, agenda: sentenca } };
    if (DADO_PESSOAL.some((regra) => regra.test(pedido) || regra.test(novo))) return { erro: MENSAGEM_DADO_PESSOAL };
    try {
      conferirLimite(usuario);
    } catch (erro) {
      return { erro: erro.message };
    }
    const { deducoes, ...agenda } = lerAgenda(sentenca);
    const argumentos = { pedido, nome: nomeDaInstrucao(foco), ...agenda };
    const campos = [
      { rotulo: "Nome", valor: argumentos.nome },
      { rotulo: "Agente", valor: agente.nome },
      { rotulo: "Quando", valor: textoDaAgenda(argumentos) },
      { rotulo: "O que faz", valor: pedido },
      ...(deducoes.length ? [{ rotulo: "Deduzi", valor: deducoesEmTexto(deducoes) }] : []),
    ];
    return { campos, argumentos, aviso: deducoes.length ? AVISO_DA_AGENDA_DEDUZIDA : null };
  }

  /** O resultado da ferramenta depois da confirmação, no formato de `executar` do motor. */
  function criarPeloChat(usuario, agenteId, { pedido, nome, frequencia, dias_semana, hora, data }) {
    try {
      const dados = validar({ nome, agente_id: agenteId, instrucao: pedido, frequencia, dias_semana, hora, data }, usuario, { parcial: false });
      conferirAdiante(dados);
      conferirLimite(usuario);
      const automacao = guardar(usuario, dados, { criadaPor: "chat" });
      return { status: "sucesso", dados: { id: automacao.id, nome: automacao.nome, agenda_texto: textoDaAgenda(automacao) }, mensagem: "", tipo_erro: null };
    } catch (erro) {
      if (!(erro instanceof ErroApi)) throw erro;
      return { status: "erro", dados: null, mensagem: erro.message, tipo_erro: "parametro_invalido" };
    }
  }

  // ----- ligação com as conversas -----
  /** Campos de automação de uma conversa (`origem`, `automacao_id`, `automacao_nome`). */
  function camposDaConversa(conversa) {
    if (conversa.origem !== "automacao") return { origem: "chat", automacao_id: null, automacao_nome: null };
    const automacao = banco().automacoes.find((a) => a.id === conversa.automacao_id);
    return { origem: "automacao", automacao_id: automacao?.id ?? null, automacao_nome: automacao?.nome ?? null };
  }

  /** Depois de a pessoa responder uma pergunta ou decidir uma prévia: recalcula a situação daquela execução. */
  function aoMudarConversa(conversa) {
    const automacao = banco().automacoes.find((a) => a.id === conversa.automacao_id);
    const execucao = automacao?.execucoes.find((e) => e.conversa_id === conversa.id);
    if (!execucao) return;
    const comPrevia = conversa.mensagens.some((m) => m.confirmacao?.situacao === "pendente");
    const ultima = conversa.mensagens.at(-1);
    execucao.situacao = comPrevia || ultima?.tipo === "pergunta" ? "aguardando_voce" : "concluida";
    execucao.fim = ultima.criada_em;
  }

  // ----- exemplos iniciais -----
  function semear() {
    const db = banco();
    if (db.automacoes) return;
    db.automacoes = [];
    const agora = Date.now();

    function nova(donoId, dados) {
      const automacao = {
        id: novoId("au"), usuario: donoId, ativa: true, motivo_pausa: null, falhas_seguidas: 0, criada_por: "tela",
        criada_em: iso(agora - 20 * DIA_MS), execucoes: [], ...dados,
      };
      db.automacoes.push(automacao);
      return automacao;
    }

    /**
     * `entradas`: da execução mais recente para a mais antiga. "auto" roda o agente simulado; "exemplo" traz um resultado pronto,
     * "sem_novidades" um aviso sem novidades e `["motivo"]` uma falha. Só as `comConversa` primeiras ganham conversa.
     */
    function historico(automacao, entradas, comConversa = 2) {
      const usuario = usuarioDe(automacao.usuario);
      const agente = agenteDe(automacao.agente_id);
      const instantes = ocorrenciasAnteriores(automacao, entradas.length);
      entradas.forEach((entrada, i) => {
        const inicio = instantes[i];
        const falhou = Array.isArray(entrada);
        let resultado;
        if (falhou) resultado = resultadoDeFalha();
        else if (entrada === "auto") resultado = resultadoDaExecucao(automacao, usuario, agente);
        else resultado = resultadoDeExemplo(automacao.instrucao, agente, entrada === "sem_novidades");
        registrarExecucao(automacao, {
          inicio, fim: inicio + (8 + (i % 4) * 3) * 1000, origem: "agenda",
          situacao: falhou ? "falhou" : situacaoDoResultado(resultado), motivo: falhou ? entrada[0] : null, resultado, comConversa: i < comConversa,
        });
      });
    }

    const chamados = nova("u-carla", { nome: "Chamados abertos da manhã", agente_id: "ag-chamados", instrucao: "Liste os chamados abertos da minha carteira e destaque os que estão sem resposta há mais de um dia.", frequencia: "dias_uteis", dias_semana: [], hora: "08:30", criada_por: "chat" });
    historico(chamados, ["auto", "auto", "sem_novidades", "auto", "auto", "auto"]);

    const multas = nova("u-carla", { nome: "Multas de segunda", agente_id: "ag-atendimento", instrucao: "Calcule a multa e os juros das faturas em atraso da minha carteira e me passe o total.", frequencia: "semanal", dias_semana: [0], hora: "09:00", criada_em: iso(agora - 14 * DIA_MS) });
    historico(multas, ["auto", "exemplo"], 1);

    const liquidacoes = nova("u-carla", { nome: "Liquidações que falharam", agente_id: "ag-atendimento", instrucao: "Confira as liquidações que falharam ontem e me conte o que precisa de atenção.", frequencia: "dias_uteis", dias_semana: [], hora: "07:30", ativa: false, motivo_pausa: "falhas_seguidas", falhas_seguidas: MAXIMO_DE_FALHAS, criada_em: iso(agora - 9 * DIA_MS) });
    historico(liquidacoes, [["modelo_indisponivel"], ["modelo_indisponivel"], ["tempo"], "auto"]);

    const cobranca = nova("u-diego", { nome: "Cobrança de segunda", agente_id: "ag-cobranca", instrucao: "Liste as faturas em atraso da minha carteira e some o valor devido.", frequencia: "semanal", dias_semana: [0], hora: "09:00" });
    historico(cobranca, ["auto", "auto", "auto", "auto"]);

    const resumo = nova("u-diego", { nome: "Resumo da semana por e-mail", agente_id: "ag-relatorio", instrucao: "Monte o resumo da semana e prepare o envio por e-mail para o meu supervisor.", frequencia: "semanal", dias_semana: [4], hora: "17:00", criada_em: iso(agora - 16 * DIA_MS) });
    historico(resumo, ["auto", "exemplo"], 1);

    const contestacoes = nova("u-diego", { nome: "Contestações perto do prazo", agente_id: "ag-cobranca", instrucao: "Me diga quais contestações de lojistas estão perto do prazo de resposta.", frequencia: "diaria", dias_semana: [], hora: "08:00", ativa: false, motivo_pausa: "manual", criada_em: iso(agora - 12 * DIA_MS) });
    historico(contestacoes, ["auto", "auto"]);

    const sexta = nova("u-fernanda", { nome: "Relatório de sexta", agente_id: "ag-relatorio", instrucao: "Monte o resumo da receita da semana e me conte o que mudou.", frequencia: "semanal", dias_semana: [4], hora: "17:00", criada_em: iso(agora - 25 * DIA_MS) });
    historico(sexta, ["auto", "auto", "auto"]);
  }

  return {
    semear, listar, detalhe, criar, editar, apagar, rodar, pendencias, sugestoes, interpretar, prepararPeloChat, criarPeloChat, camposDaConversa, aoMudarConversa,
  };
}
