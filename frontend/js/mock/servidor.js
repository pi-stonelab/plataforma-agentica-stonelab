// Back-end simulado. Responde as mesmas rotas de frontend/CONTRATO_API.md, com os mesmos
// formatos e códigos de erro. O estado fica no navegador (localStorage) para sobreviver ao F5.
//
// Quando o back-end real estiver pronto, este arquivo deixa de ser usado (abra com ?mock=0).

import { ErroApi } from "../api.js";
import { esperar } from "../util.js";
import { USUARIOS, AGENTES, AGENTE_GERAL, DONO_DA_PLATAFORMA, SENHA_DEMO, LIMITE_MES, GASTO_INICIAL, ALERTAS_INICIAIS, custoSimulado, CLIENTE_COM_FALHA } from "./dados.js";
import { pode, acoesPermitidas, relacao, usuarioCamada2, catalogoPara } from "./permissoes.js";
import { turno, confirmar } from "./motor.js";
import { novoRascunho, aplicarRespostas, aplicarAjuste, editarFicha, rascunhoDeEdicao, mudancasDaEdicao } from "./onboarding.js";
import * as conectores from "./conectores.js";
import { criarAutomacoesMock } from "./automacoes.js";

const CHAVE_DB = "stonelab.mock.db.v1";
// Ferramentas que valem em toda conversa de chat, com qualquer agente (nunca dentro de uma automação).
const FERRAMENTAS_DA_PLATAFORMA_NO_CHAT = ["criar_automacao"];
const DIA_MS = 86400000;
// Datas no fuso local (não UTC), para "hoje" bater com o relógio de quem usa.
const diaLocal = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const hoje = () => diaLocal(new Date());
const agora = () => new Date().toISOString();
const novoId = (prefixo) => `${prefixo}-${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;

// ---------- histórico de uso (gerado, determinístico) ----------
// Quem usa cada agente no dia a dia (para os gráficos do Monitoramento).
const USO_PADRAO = [
  ["ag-atendimento", "u-bruno"],
  ["ag-atendimento", "u-carla"],
  ["ag-chamados", "u-carla"],
  ["ag-cobranca", "u-diego"],
  ["ag-relatorio", "u-fernanda"],
  ["ag-relatorio", "u-diego"],
  ["ag-conciliacao", "u-ana"],
  ["ag-atendimento", "u-ana"],
];

function aleatorio(semente) {
  let s = semente;
  return () => {
    s = (s * 1664525 + 1013904223) % 4294967296;
    return s / 4294967296;
  };
}

function gerarHistorico() {
  const sorteio = aleatorio(20261112);
  const linhas = [];
  for (let d = 29; d >= 0; d--) {
    const data = new Date(Date.now() - d * DIA_MS);
    const dia = diaLocal(data);
    const fimDeSemana = [0, 6].includes(data.getDay());
    for (const [agente_id, usuario] of USO_PADRAO) {
      if (agente_id === "ag-conciliacao" && d < 18) continue; // deprecado há 18 dias
      const execucoes = Math.round((fimDeSemana ? 1 : 4) + sorteio() * (fimDeSemana ? 2 : 9));
      const falhando = agente_id === "ag-chamados" || (agente_id === "ag-cobranca" && d === 0);
      const erros = Math.floor(sorteio() * (falhando ? 3 : 1.4));
      const chamadas = Math.round(execucoes * (4 + sorteio() * 2));
      const tokens_entrada = chamadas * Math.round(1100 + sorteio() * 500);
      const tokens_saida = chamadas * Math.round(60 + sorteio() * 60);
      linhas.push({
        dia, agente_id, usuario, execucoes, erros: Math.min(erros, execucoes), chamadas,
        tokens_entrada, tokens_saida,
        latencia_ms_total: chamadas * Math.round(700 + sorteio() * 900),
        custo: 0,
      });
    }
  }
  // Ajusta o custo para que o gasto do mês de cada pessoa bata com GASTO_INICIAL.
  const mes = hoje().slice(0, 7);
  for (const [usuario, alvo] of Object.entries(GASTO_INICIAL)) {
    const doMes = linhas.filter((l) => l.usuario === usuario && l.dia.startsWith(mes));
    const tokens = doMes.reduce((s, l) => s + l.tokens_entrada + l.tokens_saida, 0);
    const fator = tokens ? alvo / tokens : 0;
    for (const l of linhas.filter((x) => x.usuario === usuario)) {
      l.custo = (l.tokens_entrada + l.tokens_saida) * fator;
    }
  }
  return linhas;
}

// ---------- banco em memória + localStorage ----------
let db = null;

function salvar() {
  try {
    localStorage.setItem(CHAVE_DB, JSON.stringify({ ...db, historico: undefined }));
  } catch {
    // sem armazenamento: o estado vale só até recarregar
  }
}

function carregar() {
  if (db) return db;
  let guardado = null;
  try {
    guardado = JSON.parse(localStorage.getItem(CHAVE_DB) || "null");
  } catch {
    guardado = null;
  }
  db = guardado || {
    agentes: structuredClone(AGENTES),
    conversas: [],
    rascunhos: [],
    uso: [],
    alertas: structuredClone(ALERTAS_INICIAIS),
  };
  db.conectores ||= {};
  db.perfis ||= {};
  aplicarPerfis();
  if (!db.agentes.some((a) => a.id === AGENTE_GERAL.id)) db.agentes.unshift(structuredClone(AGENTE_GERAL));
  db.historico = gerarHistorico();
  if (!guardado) semearConversas();
  automacoes.semear();
  salvar();
  return db;
}

export function reiniciarMock() {
  try {
    localStorage.removeItem(CHAVE_DB);
  } catch {
    // nada a fazer
  }
  db = null;
}

function semearConversas() {
  const exemplos = [
    ["u-carla", "ag-atendimento", ["Qual a situação do cliente CLI-0002?"], 26],
    ["u-carla", "ag-atendimento", ["Calcule a multa de uma fatura de R$ 1.250,00 com 15 dias de atraso"], 3],
    ["u-bruno", "ag-atendimento", ["Me mostre as transações do CLI-0001"], 5],
    ["u-diego", "ag-cobranca", ["Quero a multa de uma fatura", "R$ 980,00 e 40 dias"], 20],
    ["u-ana", "ag-atendimento", ["Qual o endereço do CEP 20040-020?"], 30],
  ];
  for (const [usuarioId, agenteId, textos, horasAtras] of exemplos) {
    const usuario = USUARIOS.find((u) => u.id === usuarioId);
    const agente = db.agentes.find((a) => a.id === agenteId);
    const inicio = Date.now() - horasAtras * 3600000;
    const conversa = { id: novoId("cv"), usuario: usuarioId, agente_id: agenteId, criada_em: new Date(inicio).toISOString(), atualizada_em: null, titulo: textos[0].slice(0, 60), mensagens: [], pendente: null };
    let pendente = null;
    textos.forEach((texto, i) => {
      const quando = new Date(inicio + i * 60000).toISOString();
      conversa.mensagens.push({ id: novoId("m"), autor: "usuario", texto, criada_em: quando });
      const r = turno({ texto, usuario, u2: usuarioCamada2(usuario), ferramentasDoAgente: agente.ferramentas, pendente, enviadoPor: enviadoPorDe(usuario) });
      pendente = r.pendente;
      conversa.mensagens.push({ id: novoId("m"), autor: "agente", texto: r.resposta, tipo: r.tipo, trajetoria: r.trajetoria, uso: r.uso, confirmacao: r.confirmacao, criada_em: new Date(inicio + i * 60000 + 9000).toISOString() });
    });
    conversa.pendente = pendente;
    conversa.atualizada_em = conversa.mensagens.at(-1).criada_em;
    db.conversas.push(conversa);
  }
}

// ---------- autenticação ----------
function usuarioDoToken(token) {
  const id = typeof token === "string" && token.startsWith("mock.") ? token.slice(5) : null;
  const usuario = USUARIOS.find((u) => u.id === id);
  if (!usuario?.perfil) throw new ErroApi(401, "Sua sessão expirou. Entre novamente.");
  return usuario;
}

// ---------- montagem das respostas ----------
function gastoMes(usuarioId) {
  const mes = hoje().slice(0, 7);
  const linhas = [...db.historico, ...db.uso].filter((l) => l.usuario === usuarioId && l.dia.startsWith(mes));
  return Math.round(linhas.reduce((s, l) => s + l.custo, 0) * 100) / 100;
}

function me(usuario) {
  return {
    id: usuario.id,
    nome: usuario.nome,
    email: usuario.email,
    perfil: usuario.perfil,
    area: usuario.area,
    areas_extras: usuario.areas_extras,
    carteira: usuario.carteira,
    uso_mes: { gasto: gastoMes(usuario.id), limite: LIMITE_MES[usuario.perfil] },
  };
}

/** Os conectores da pessoa (criados na primeira vez que ela os usa). */
const conectoresDe = (usuario) => (db.conectores[usuario.id] ||= conectores.estadoInicial(usuario));
const enviadoPorDe = (usuario) => conectores.enviadoPor(usuario, conectoresDe(usuario));
const automacoes = criarAutomacoesMock({ banco: () => db, salvar, novoId, enviadoPorDe });

const nomeDe = (id) => (id === DONO_DA_PLATAFORMA ? "Plataforma" : USUARIOS.find((u) => u.id === id)?.nome ?? "—");

function agenteParaApi(agente, usuario) {
  return {
    id: agente.id,
    nome: agente.nome,
    objetivo: agente.objetivo,
    area: agente.area,
    dono: { id: agente.dono, nome: nomeDe(agente.dono) },
    ferramentas: agente.ferramentas,
    ativo: agente.ativo,
    criado_em: agente.criado_em,
    relacao: relacao(usuario, agente),
    acoes: acoesPermitidas(usuario, agente),
  };
}

function buscarAgente(id, usuario, acao = "VER") {
  const agente = db.agentes.find((a) => a.id === id);
  // Agente que a pessoa não vê é tratado como inexistente (não vaza que ele existe).
  if (!agente || !pode(usuario, "VER", agente)) throw new ErroApi(404, "Agente não encontrado.");
  if (!pode(usuario, acao, agente)) {
    throw new ErroApi(403, agente.ativo ? "Você não tem permissão para usar este agente." : "Este agente foi desativado e só pode ser consultado.");
  }
  return agente;
}

function buscarConversa(id, usuario) {
  const conversa = db.conversas.find((c) => c.id === id && c.usuario === usuario.id);
  if (!conversa) throw new ErroApi(404, "Conversa não encontrada.");
  return conversa;
}

function conversaParaApi(conversa, usuario) {
  const agente = db.agentes.find((a) => a.id === conversa.agente_id);
  return {
    id: conversa.id,
    agente: { id: agente.id, nome: agente.nome, objetivo: agente.objetivo, ferramentas: agente.ferramentas, ativo: agente.ativo, pode_executar: pode(usuario, "EXECUTAR", agente) },
    criada_em: conversa.criada_em,
    ...automacoes.camposDaConversa(conversa),
    mensagens: conversa.mensagens,
  };
}

function resumoConversa(conversa) {
  const agente = db.agentes.find((a) => a.id === conversa.agente_id);
  return {
    id: conversa.id,
    agente: { id: agente.id, nome: agente.nome },
    titulo: conversa.titulo || "Nova conversa",
    criada_em: conversa.criada_em,
    atualizada_em: conversa.atualizada_em || conversa.criada_em,
    ...automacoes.camposDaConversa(conversa),
  };
}

function registrarUso(usuario, agenteId, r) {
  const erros = r.execucoes.filter((e) => e.tipo_erro && e.tipo_erro !== "permissao_negada").length ? 1 : 0;
  db.uso.push({
    dia: hoje(), agente_id: agenteId, usuario: usuario.id, execucoes: 1, erros,
    chamadas: r.uso.chamadas_modelo, tokens_entrada: r.uso.tokens_entrada, tokens_saida: r.uso.tokens_saida,
    latencia_ms_total: r.uso.latencia_ms, custo: custoSimulado(r.uso.tokens_entrada, r.uso.tokens_saida),
  });
  // Falha controlada vira alerta para o dono (slide 32 e 41).
  const falha = r.execucoes.find((e) => e.tipo_erro === "integracao_indisponivel");
  if (falha) {
    const existente = db.alertas.find((a) => a.agente_id === agenteId && a.falha.startsWith("integracao_indisponivel"));
    if (existente) {
      existente.ocorrencias += 1;
      existente.quando = agora();
    } else {
      db.alertas.unshift({
        id: novoId("al"), nivel: "erro", agente_id: agenteId,
        falha: `integracao_indisponivel em ${falha.ferramenta} (core de pagamentos fora do ar)`,
        etapa: `Passo ${r.trajetoria.findIndex((p) => p.tipo_erro === "integracao_indisponivel") + 1}: USAR ${falha.ferramenta}`,
        quando: agora(), ocorrencias: 1,
        o_que_fazer: "Aguardar o core voltar. O agente avisou o usuário e seguiu com o restante do pedido.",
      });
    }
  }
}

function conferirLimite(usuario) {
  const limite = LIMITE_MES[usuario.perfil];
  if (usuario.perfil !== "AdminGlobal" && limite && gastoMes(usuario.id) >= limite) {
    throw new ErroApi(402, "Você atingiu o limite de gasto do mês. Peça aprovação ao seu gestor para continuar.", "limite_atingido");
  }
}

// ---------- monitoramento ----------
function escopoMonitoramento(usuario) {
  if (usuario.perfil === "GestorDeAcessos") throw new ErroApi(403, "Seu perfil não acompanha uso de agentes.");
  if (usuario.perfil === "AdminGlobal") return { escopo: "plataforma", rotulo: "Toda a plataforma", filtro: () => true };
  if (usuario.perfil === "Supervisor") {
    const areas = [usuario.area, ...usuario.areas_extras];
    const ids = db.agentes.filter((a) => areas.includes(a.area)).map((a) => a.id);
    return { escopo: "area", rotulo: "Agentes da sua área", filtro: (l) => ids.includes(l.agente_id) };
  }
  return { escopo: "pessoal", rotulo: "Seu uso", filtro: (l) => l.usuario === usuario.id };
}

function linhasDoPeriodo(usuario, dias) {
  const desde = diaLocal(new Date(Date.now() - (dias - 1) * DIA_MS));
  const escopo = escopoMonitoramento(usuario);
  return { escopo, linhas: [...db.historico, ...db.uso].filter((l) => l.dia >= desde && escopo.filtro(l)) };
}

function somar(linhas) {
  const t = { execucoes: 0, erros: 0, chamadas: 0, tokens_entrada: 0, tokens_saida: 0, latencia: 0, custo: 0 };
  for (const l of linhas) {
    t.execucoes += l.execucoes;
    t.erros += l.erros;
    t.chamadas += l.chamadas;
    t.tokens_entrada += l.tokens_entrada;
    t.tokens_saida += l.tokens_saida;
    t.latencia += l.latencia_ms_total;
    t.custo += l.custo;
  }
  return t;
}

const centavos = (v) => Math.round(v * 100) / 100;

function monitoramento(rota, usuario, dias) {
  const { escopo, linhas } = linhasDoPeriodo(usuario, dias);
  if (rota === "resumo") {
    const t = somar(linhas);
    return {
      escopo: escopo.escopo,
      rotulo_escopo: escopo.rotulo,
      dias,
      gasto_mes: gastoMes(usuario.id),
      limite_mes: LIMITE_MES[usuario.perfil],
      custo_periodo: centavos(t.custo),
      execucoes: t.execucoes,
      erros: t.erros,
      taxa_erro: t.execucoes ? t.erros / t.execucoes : 0,
      chamadas_modelo: t.chamadas,
      tokens_entrada: t.tokens_entrada,
      tokens_saida: t.tokens_saida,
      latencia_media_ms: t.chamadas ? Math.round(t.latencia / t.chamadas) : 0,
      aviso_custo: "Valores aproximados: o modelo roda em servidor próprio, então o custo é simulado (R$ 5 por milhão de tokens de entrada e R$ 25 por milhão de saída) a partir dos tokens que o servidor informa em cada chamada.",
    };
  }
  if (rota === "uso-diario") {
    const porDia = new Map();
    for (let d = dias - 1; d >= 0; d--) porDia.set(diaLocal(new Date(Date.now() - d * DIA_MS)), []);
    for (const l of linhas) porDia.get(l.dia)?.push(l);
    return [...porDia.entries()].map(([dia, ls]) => {
      const t = somar(ls);
      return { dia, custo: centavos(t.custo), execucoes: t.execucoes, erros: t.erros, tokens: t.tokens_entrada + t.tokens_saida };
    });
  }
  if (rota === "agentes") {
    const ids = [...new Set(linhas.map((l) => l.agente_id))];
    return ids
      .map((id) => {
        const agente = db.agentes.find((a) => a.id === id);
        const ls = linhas.filter((l) => l.agente_id === id);
        const t = somar(ls);
        const taxaErro = t.execucoes ? t.erros / t.execucoes : 0;
        return {
          agente_id: id,
          nome: agente?.nome ?? id,
          area: agente?.area,
          ativo: agente?.ativo ?? false,
          execucoes: t.execucoes,
          taxa_sucesso: 1 - taxaErro,
          latencia_media_ms: t.chamadas ? Math.round(t.latencia / t.chamadas) : 0,
          tokens: t.tokens_entrada + t.tokens_saida,
          custo: centavos(t.custo),
          ultimo_uso: ls.map((l) => l.dia).sort().at(-1),
          saude: !agente?.ativo ? "inativo" : taxaErro > 0.15 ? "critico" : taxaErro > 0.06 ? "atencao" : "saudavel",
        };
      })
      .sort((a, b) => b.execucoes - a.execucoes);
  }
  throw new ErroApi(404, "Rota não encontrada.");
}

function alertas(usuario) {
  const escopo = escopoMonitoramento(usuario);
  const visiveis = db.alertas.filter((a) => {
    const agente = db.agentes.find((x) => x.id === a.agente_id);
    if (!agente) return false;
    if (escopo.escopo === "plataforma") return true;
    if (escopo.escopo === "area") return [usuario.area, ...usuario.areas_extras].includes(agente.area);
    return agente.dono === usuario.id;
  });
  const lista = visiveis.map((a) => ({ ...a, agente: { id: a.agente_id, nome: db.agentes.find((x) => x.id === a.agente_id)?.nome } }));
  const limite = LIMITE_MES[usuario.perfil];
  const gasto = gastoMes(usuario.id);
  if (limite && gasto / limite >= 0.8) {
    lista.unshift({
      id: "al-limite",
      nivel: gasto >= limite ? "erro" : "aviso",
      agente: null,
      falha: `Gasto do mês em ${Math.round((gasto / limite) * 100)}% do seu limite`,
      etapa: "Limite de gasto",
      quando: agora(),
      ocorrencias: 1,
      o_que_fazer: "Ao chegar em 100%, novas mensagens precisam de aprovação do seu gestor.",
    });
  }
  return lista;
}

// ---------- roteador ----------
const MENSAGEM_CONFERIR_DESTINATARIO =
  "Este e-mail vai para um endereço digitado, que não é de um cliente nem de um funcionário. Confira o endereço e confirme de novo marcando que conferiu. A prévia continua valendo.";
const MENSAGEM_DIGITAR_ENDERECO =
  "O endereço digitado não é o do destinatário da prévia. Digite o endereço exatamente como aparece no campo \"Para\" e confirme de novo. A prévia continua valendo.";

const ROTAS = [];
const rota = (metodo, padrao, funcao) => ROTAS.push({ metodo, padrao: new RegExp(`^${padrao.replace(/:(\w+)/g, "(?<$1>[^/]+)")}$`), funcao });

rota("GET", "/health", () => ({ status: "ok", modo: "mock" }));

rota("POST", "/auth/login", ({ corpo }) => {
  const usuario = USUARIOS.find((u) => u.email.toLowerCase() === String(corpo?.email || "").trim().toLowerCase());
  if (!usuario?.perfil || corpo?.senha !== SENHA_DEMO) throw new ErroApi(401, "E-mail ou senha inválidos.");
  return { token: `mock.${usuario.id}`, tipo: "bearer" };
});

// Login por link (CONTRATO_API.md, 5.2a e 5.2b). Sem e-mail de verdade: a tela de login pega o último link
// pedido por `linkDaDemonstracao`, que faz o papel de abrir o e-mail. Os links ficam só na memória da aba.
const VALIDADE_DO_LINK_MIN = 15;
const MENSAGEM_PEDIDO_DE_LINK = "Se o e-mail estiver cadastrado, você vai receber um link de acesso.";
const MENSAGEM_LINK_INVALIDO = "Este link venceu ou já foi usado. Peça um novo.";
const linksDaDemo = new Map(); // token → { usuarioId, expira }

function tokenDeLink() {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  return btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

const usuarioDoEmail = (email) => USUARIOS.find((u) => u.email.toLowerCase() === String(email || "").trim().toLowerCase());

rota("POST", "/auth/link", ({ corpo }) => {
  const usuario = usuarioDoEmail(corpo?.email);
  if (usuario?.perfil) linksDaDemo.set(tokenDeLink(), { usuarioId: usuario.id, expira: Date.now() + VALIDADE_DO_LINK_MIN * 60000 });
  return { mensagem: MENSAGEM_PEDIDO_DE_LINK, validade_minutos: VALIDADE_DO_LINK_MIN };
});

rota("POST", "/auth/link/entrar", ({ corpo }) => {
  const token = String(corpo?.token || "");
  const link = linksDaDemo.get(token);
  linksDaDemo.delete(token);
  if (!link || link.expira <= Date.now()) throw new ErroApi(401, MENSAGEM_LINK_INVALIDO);
  for (const [outro, dados] of linksDaDemo) if (dados.usuarioId === link.usuarioId) linksDaDemo.delete(outro);
  return { token: `mock.${link.usuarioId}`, tipo: "bearer" };
});

/** O último link pedido para este e-mail e ainda valendo, ou null (o "e-mail" da demonstração). */
export function linkDaDemonstracao(email) {
  const usuario = usuarioDoEmail(email);
  if (!usuario?.perfil) return null;
  const doUsuario = [...linksDaDemo].filter(([, dados]) => dados.usuarioId === usuario.id && dados.expira > Date.now());
  return doUsuario.at(-1)?.[0] ?? null;
}

rota("GET", "/me", ({ usuario }) => me(usuario));

rota("GET", "/agentes", ({ usuario }) =>
  db.agentes.filter((a) => pode(usuario, "VER", a)).map((a) => agenteParaApi(a, usuario)),
);

rota("GET", "/agentes/:id", ({ usuario, p }) => agenteParaApi(buscarAgente(p.id, usuario), usuario));

rota("GET", "/ferramentas", ({ usuario }) => {
  if (usuario.perfil === "GestorDeAcessos") throw new ErroApi(403, "Seu perfil não usa ferramentas.");
  return catalogoPara(usuario);
});

rota("GET", "/conversas", ({ usuario }) =>
  db.conversas
    .filter((c) => c.usuario === usuario.id)
    .map(resumoConversa)
    .sort((a, b) => (a.atualizada_em < b.atualizada_em ? 1 : -1)),
);

rota("POST", "/conversas", ({ usuario, corpo }) => {
  const agente = buscarAgente(corpo?.agente_id, usuario, "EXECUTAR");
  const conversa = { id: novoId("cv"), usuario: usuario.id, agente_id: agente.id, criada_em: agora(), atualizada_em: null, titulo: null, mensagens: [], pendente: null };
  db.conversas.push(conversa);
  salvar();
  return conversaParaApi(conversa, usuario);
});

rota("GET", "/conversas/:id", ({ usuario, p }) => conversaParaApi(buscarConversa(p.id, usuario), usuario));

rota("POST", "/conversas/:id/confirmacoes/:cid", ({ usuario, p, corpo }) => {
  const conversa = buscarConversa(p.id, usuario);
  const agente = buscarAgente(conversa.agente_id, usuario, "EXECUTAR");
  const msg = conversa.mensagens.find((m) => m.confirmacao?.id === p.cid);
  if (!msg) throw new ErroApi(404, "Confirmação não encontrada.");
  if (msg.confirmacao.situacao !== "pendente") throw new ErroApi(409, "Esta ação já foi confirmada ou cancelada.");
  const aprovar = corpo?.aprovar === true;
  if (aprovar && msg.confirmacao.exige_endereco_digitado) {
    const digitado = typeof corpo?.endereco_digitado === "string" ? corpo.endereco_digitado.trim().toLowerCase() : null;
    if (digitado !== msg.confirmacao.argumentos.destinatario.toLowerCase()) throw new ErroApi(422, MENSAGEM_DIGITAR_ENDERECO);
  } else if (aprovar && msg.confirmacao.destinatario_externo && corpo?.destinatario_conferido !== true) {
    throw new ErroApi(422, MENSAGEM_CONFERIR_DESTINATARIO);
  }
  msg.confirmacao.situacao = aprovar ? "aprovada" : "cancelada";
  const executarEscrita = { criar_automacao: (argumentos) => automacoes.criarPeloChat(usuario, agente.id, argumentos) };
  const r = confirmar({ confirmacao: msg.confirmacao, aprovar, u2: usuarioCamada2(usuario), executarEscrita });
  const resposta = { id: novoId("m"), autor: "agente", texto: r.resposta, tipo: r.tipo, trajetoria: r.trajetoria, uso: r.uso, confirmacao: null, automacao_id: r.automacao_id ?? null, criada_em: agora() };
  conversa.mensagens.push(resposta);
  conversa.atualizada_em = resposta.criada_em;
  registrarUso(usuario, agente.id, r);
  if (conversa.origem === "automacao") automacoes.aoMudarConversa(conversa);
  salvar();
  return { id: resposta.id, resposta: r.resposta, tipo: r.tipo, trajetoria: r.trajetoria, uso: r.uso, confirmacao: null, automacao_id: resposta.automacao_id, criada_em: resposta.criada_em };
});

// ----- automações -----
rota("GET", "/automacoes", ({ usuario }) => automacoes.listar(usuario));
rota("POST", "/automacoes", ({ usuario, corpo }) => automacoes.criar(usuario, corpo));
rota("GET", "/automacoes/pendencias", ({ usuario }) => automacoes.pendencias(usuario));
rota("GET", "/automacoes/sugestoes", ({ usuario }) => automacoes.sugestoes(usuario));
rota("POST", "/automacoes/interpretar", ({ usuario, corpo }) => automacoes.interpretar(usuario, corpo));
rota("GET", "/automacoes/:id", ({ usuario, p }) => automacoes.detalhe(usuario, p.id));
rota("PATCH", "/automacoes/:id", ({ usuario, p, corpo }) => automacoes.editar(usuario, p.id, corpo));
rota("DELETE", "/automacoes/:id", ({ usuario, p }) => automacoes.apagar(usuario, p.id));
rota("POST", "/automacoes/:id/rodar", ({ usuario, p }) => automacoes.rodar(usuario, p.id));

// ----- conectores -----
/** Roda uma ação de conectores sobre o estado da pessoa e grava o resultado. */
const comConectores = (acao) => ({ usuario, corpo, p, q }) => {
  const resultado = acao(usuario, conectoresDe(usuario), { corpo, p, q });
  salvar();
  return resultado;
};

rota("GET", "/conectores", comConectores((usuario, pessoa) => conectores.listar(usuario, pessoa)));
rota("GET", "/conectores/:nome/autorizar", comConectores((usuario, pessoa, { p, q }) => conectores.autorizar(usuario, pessoa, p.nome, { escrita: q.get("escrita") === "true", leituraDeEmails: q.get("leitura_de_emails") === "true" })));
rota("DELETE", "/conectores/:nome", comConectores((usuario, pessoa, { p }) => conectores.desconectar(usuario, pessoa, p.nome)));
rota("POST", "/conectores/smtp", comConectores((usuario, pessoa, { corpo }) => conectores.configurarSmtp(usuario, pessoa, corpo)));
rota("PUT", "/conectores/preferencias", comConectores((usuario, pessoa, { corpo }) => conectores.definirEnvio(usuario, pessoa, corpo?.envio_de_email)));
rota("POST", "/conectores/telegram/vincular", comConectores((usuario, pessoa) => conectores.vincularTelegram(usuario, pessoa)));
rota("POST", "/conectores/telegram/conferir", comConectores((usuario, pessoa) => conectores.conferirTelegram(usuario, pessoa)));

// ----- gestão de acessos (CONTRATO_API.md, 6.8) -----
// O perfil de cada conta da demo pode ser trocado pelo Gestor de acessos. As trocas ficam em `db.perfis` (null: sem
// acesso) e voltam ao original em "Reiniciar demo". Todas as contas do mock têm área, então qualquer perfil serve.
const PERFIS_ORIGINAIS = Object.fromEntries(USUARIOS.map((u) => [u.id, u.perfil]));
const ORDEM_DOS_PERFIS = ["Colaborador", "Supervisor", "Auditor", "AdminGlobal", "GestorDeAcessos"];
// Conta nova não tem cargo: só perfis sem ferramentas (como no back-end). Ela entra pelo e-mail digitado na tela de login.
const PERFIS_DE_CONTA_NOVA = ["Auditor", "AdminGlobal", "GestorDeAcessos"];
const EMAIL_VALIDO = /^[^@\s,;<>()"']+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/;

function aplicarPerfis() {
  db.contas_criadas ||= [];
  for (const nova of db.contas_criadas) {
    PERFIS_ORIGINAIS[nova.id] ??= nova.perfil;
    if (!USUARIOS.some((u) => u.id === nova.id)) USUARIOS.push(structuredClone(nova));
  }
  for (const u of USUARIOS) u.perfil = Object.hasOwn(db.perfis, u.id) ? db.perfis[u.id] : PERFIS_ORIGINAIS[u.id];
}

function fichaDeAcesso(pessoa, gestor) {
  return {
    id: pessoa.id, nome: pessoa.nome, email: pessoa.email, perfil: pessoa.perfil ?? null, area: pessoa.area ?? null,
    situacao: "ativo", perfis_possiveis: pessoa.area ? ORDEM_DOS_PERFIS : PERFIS_DE_CONTA_NOVA, voce: pessoa.id === gestor.id,
  };
}

function alvoDoGestor(gestor, id) {
  if (gestor.perfil !== "GestorDeAcessos") throw new ErroApi(403, "Acesso negado.");
  const pessoa = USUARIOS.find((u) => u.id === id);
  if (!pessoa) throw new ErroApi(404, "Pessoa não encontrada.");
  if (pessoa.id === gestor.id) throw new ErroApi(403, "Você não pode alterar o próprio perfil.");
  return pessoa;
}

function gravarPerfil(pessoa, perfil) {
  db.perfis[pessoa.id] = perfil;
  aplicarPerfis();
  salvar();
}

rota("GET", "/acessos", ({ usuario }) => {
  if (usuario.perfil !== "GestorDeAcessos") throw new ErroApi(403, "Acesso negado.");
  const pessoas = [...USUARIOS].sort((a, b) => a.nome.localeCompare(b.nome, "pt-BR"));
  return { pessoas: pessoas.map((p) => fichaDeAcesso(p, usuario)), perfis_para_conta_nova: PERFIS_DE_CONTA_NOVA };
});

rota("POST", "/acessos", ({ usuario, corpo }) => {
  if (usuario.perfil !== "GestorDeAcessos") throw new ErroApi(403, "Acesso negado.");
  const nome = String(corpo?.nome ?? "").split(/\s+/).filter(Boolean).join(" ");
  const email = String(corpo?.email ?? "").trim().toLowerCase();
  if (nome.length < 2 || nome.length > 120) throw new ErroApi(422, "Digite o nome da pessoa (de 2 a 120 caracteres, sem símbolos de controle).");
  if (email.length > 254 || !EMAIL_VALIDO.test(email)) throw new ErroApi(422, "Digite um e-mail válido.");
  if (!PERFIS_DE_CONTA_NOVA.includes(corpo?.perfil)) {
    throw new ErroApi(422, "Conta nova não tem cargo no diretório de funcionários: só recebe Auditor, Admin global ou Gestor de acessos.");
  }
  if (USUARIOS.some((u) => u.email.toLowerCase() === email)) throw new ErroApi(409, "Já existe uma conta com este e-mail.");
  const nova = { id: novoId("u"), nome, email, perfil: corpo.perfil, area: null, areas_extras: [], carteira: [] };
  db.contas_criadas.push(nova);
  aplicarPerfis();
  salvar();
  return fichaDeAcesso(USUARIOS.find((u) => u.id === nova.id), usuario);
});

rota("PUT", "/acessos/:id", ({ usuario, p, corpo }) => {
  const pessoa = alvoDoGestor(usuario, p.id);
  if (!ORDEM_DOS_PERFIS.includes(corpo?.perfil)) throw new ErroApi(422, "Perfil desconhecido.", "validacao");
  if (pessoa.perfil !== corpo.perfil) gravarPerfil(pessoa, corpo.perfil);
  return fichaDeAcesso(pessoa, usuario);
});

rota("DELETE", "/acessos/:id", ({ usuario, p }) => {
  const pessoa = alvoDoGestor(usuario, p.id);
  if (!pessoa.perfil) throw new ErroApi(409, "Esta pessoa já está sem acesso.");
  gravarPerfil(pessoa, null);
  return fichaDeAcesso(pessoa, usuario);
});

// ----- criação guiada -----
function buscarRascunho(id, usuario) {
  const r = db.rascunhos.find((x) => x.id === id && x.usuario === usuario.id);
  if (!r) throw new ErroApi(404, "Rascunho não encontrado.");
  return r;
}
const rascunhoParaApi = (r) => {
  const { agente_origem: origem, versao_base: _versaoBase, usuario: _usuario, ...resto } = r;
  return { ...resto, edicao_de: origem ? edicaoDe(r) : null };
};
/** Os agentes de exemplo não trazem `visibilidade`: sem ela, valem os convidados (como em `mock/permissoes.js`). */
const visibilidadeDe = (agente) => agente.visibilidade ?? (agente.convidados?.length ? "convidados" : "privado");

/** De qual agente é a edição e o que a mudança alcança (só as automações da própria pessoa são contadas). */
function edicaoDe(r) {
  const agente = db.agentes.find((a) => a.id === r.agente_origem);
  if (!agente) return null;
  const automacoesSuas = (db.automacoes ?? []).filter((a) => a.usuario === r.usuario && a.agente_id === agente.id && a.ativa).length;
  return {
    agente_id: agente.id, nome: agente.nome, visibilidade: visibilidadeDe(agente), versao: r.versao_base ?? 0,
    automacoes_suas: automacoesSuas, mudancas: mudancasDaEdicao(agente, r.ficha),
  };
}
function exigirAberto(r) {
  if (r.etapa === "aprovado") throw new ErroApi(409, r.agente_origem ? "Esta edição já foi salva." : "Este rascunho já virou um agente.");
}
function trocarRascunho(antigo, novo) {
  // Mudou a ficha: o teste que valia para a anterior deixa de valer.
  const mudou = JSON.stringify(antigo.ficha) !== JSON.stringify(novo.ficha);
  novo = { ...novo, testado: mudou ? false : antigo.testado };
  db.rascunhos[db.rascunhos.indexOf(antigo)] = novo;
  salvar();
  return rascunhoParaApi(novo);
}

rota("POST", "/rascunhos", ({ usuario, corpo }) => {
  if (usuario.perfil === "GestorDeAcessos") throw new ErroApi(403, "Seu perfil não cria agentes.");
  const descricao = String(corpo?.descricao || "").trim();
  if (descricao.length < 15) throw new ErroApi(422, "Descreva o problema com um pouco mais de detalhe (pelo menos 15 caracteres).", "validacao");
  const r = { id: novoId("rs"), usuario: usuario.id, criado_em: agora(), ...novoRascunho(descricao, usuario, usuarioCamada2(usuario)) };
  db.rascunhos.push(r);
  salvar();
  return rascunhoParaApi(r);
});

rota("GET", "/rascunhos/:id", ({ usuario, p }) => rascunhoParaApi(buscarRascunho(p.id, usuario)));

rota("POST", "/rascunhos/:id/respostas", ({ usuario, p, corpo }) => {
  const r = buscarRascunho(p.id, usuario);
  exigirAberto(r);
  return trocarRascunho(r, aplicarRespostas(r, corpo?.respostas || {}, usuarioCamada2(usuario)));
});

rota("POST", "/rascunhos/:id/ajustes", ({ usuario, p, corpo }) => {
  const r = buscarRascunho(p.id, usuario);
  exigirAberto(r);
  if (!String(corpo?.texto || "").trim()) throw new ErroApi(422, "Escreva o ajuste que você quer.", "validacao");
  return trocarRascunho(r, aplicarAjuste(r, String(corpo?.texto || ""), usuarioCamada2(usuario)));
});

rota("PATCH", "/rascunhos/:id", ({ usuario, p, corpo }) => {
  const r = buscarRascunho(p.id, usuario);
  exigirAberto(r);
  return trocarRascunho(r, editarFicha(r, corpo?.ficha || {}, usuarioCamada2(usuario)));
});

rota("POST", "/rascunhos/:id/simulacao", ({ usuario, p, corpo }) => {
  const r = buscarRascunho(p.id, usuario);
  exigirAberto(r);
  const exemplo = String(corpo?.exemplo || "").trim();
  if (!exemplo) throw new ErroApi(422, "Escreva um pedido de exemplo.", "validacao");
  const t = turno({ texto: exemplo, usuario, u2: usuarioCamada2(usuario), ferramentasDoAgente: r.ficha.ferramentas.filter((f) => f.acesso !== "escrita").map((f) => f.nome), simulacao: true });
  r.testado = true;
  salvar();
  return { resposta: t.resposta, tipo: t.tipo, trajetoria: t.trajetoria, uso: t.uso, simulacao: true };
});

rota("POST", "/rascunhos/:id/aprovar", ({ usuario, p, corpo }) => {
  const r = buscarRascunho(p.id, usuario);
  exigirAberto(r);
  if (r.agente_origem) throw new ErroApi(409, "Este rascunho edita um agente que já existe. Use Salvar nova versão.");
  const visibilidade = corpo?.visibilidade ?? "privado";
  if (!["privado", "publico"].includes(visibilidade)) throw new ErroApi(422, "Escolha quem pode usar o agente: só você ou toda a Stone.", "validacao");
  if (!r.ficha.permissoes.ok) throw new ErroApi(403, "A ficha tem ferramentas que não são liberadas para você. Remova-as antes de criar o agente.");
  if (visibilidade !== "privado" && !r.testado) throw new ErroApi(409, "Teste o agente ao menos uma vez antes de abri-lo para outras pessoas.");
  const agente = {
    id: novoId("ag"),
    nome: r.ficha.nome,
    objetivo: r.ficha.objetivo,
    area: usuario.area,
    dono: usuario.id,
    convidados: [],
    visibilidade,
    instrucoes: r.ficha.instrucoes,
    ferramentas: r.ficha.ferramentas.map((f) => f.nome),
    ativo: true,
    versao: 1,
    criado_em: agora(),
  };
  db.agentes.push(agente);
  r.etapa = "aprovado";
  r.agente_id = agente.id;
  salvar();
  return agenteParaApi(agente, usuario);
});

// Editar um agente que já existe: o mesmo rascunho, com a ficha dele. O agente só muda em /salvar.
rota("POST", "/agentes/:id/edicao", ({ usuario, p }) => {
  if (!["Colaborador", "Supervisor"].includes(usuario.perfil)) throw new ErroApi(403, "Seu perfil não edita agentes.");
  const agente = buscarAgente(p.id, usuario);
  if (!agente.ativo) throw new ErroApi(409, "Este agente foi desativado e não pode ser editado.");
  if (!pode(usuario, "EDITAR", agente)) throw new ErroApi(403, "Você não tem permissão para editar este agente.");
  const r = { id: novoId("rs"), usuario: usuario.id, criado_em: agora(), ...rascunhoDeEdicao(agente, usuario, usuarioCamada2(usuario)) };
  db.rascunhos.push(r);
  salvar();
  return rascunhoParaApi(r);
});

rota("POST", "/rascunhos/:id/salvar", ({ usuario, p }) => {
  const r = buscarRascunho(p.id, usuario);
  exigirAberto(r);
  if (!r.agente_origem) throw new ErroApi(409, "Este rascunho cria um agente novo. Use Criar agente.");
  if (!r.ficha.nome.trim()) throw new ErroApi(422, "Dê um nome para o agente.", "validacao");
  if (!r.ficha.objetivo.trim()) throw new ErroApi(422, "Escreva o objetivo do agente.", "validacao");
  if (!r.ficha.instrucoes.trim()) throw new ErroApi(422, "Escreva o roteiro de trabalho do agente.", "validacao");
  if (!r.ficha.permissoes.ok) throw new ErroApi(403, "A ficha tem ferramentas que não são liberadas para você. Remova-as antes de salvar.");
  const agente = db.agentes.find((a) => a.id === r.agente_origem);
  if (!agente || !pode(usuario, "VER", agente)) throw new ErroApi(404, "Agente não encontrado.");
  if (!agente.ativo) throw new ErroApi(409, "Este agente foi desativado e não pode ser editado.");
  if (!pode(usuario, "EDITAR", agente)) throw new ErroApi(403, "Você não tem permissão para editar este agente.");
  if ((agente.versao ?? 0) !== (r.versao_base ?? 0)) throw new ErroApi(409, "Este agente foi editado depois que você abriu a edição. Abra a edição de novo para partir da versão atual.");
  if (!mudancasDaEdicao(agente, r.ficha).length) throw new ErroApi(422, "Nada mudou no agente. Altere o nome, o roteiro ou as ferramentas antes de salvar.", "validacao");
  if (visibilidadeDe(agente) !== "privado" && !r.testado) throw new ErroApi(409, "Teste o agente ao menos uma vez com as mudanças antes de salvar: ele está aberto para outras pessoas.");
  Object.assign(agente, {
    nome: r.ficha.nome, objetivo: r.ficha.objetivo, instrucoes: r.ficha.instrucoes,
    ferramentas: r.ficha.ferramentas.map((f) => f.nome), versao: (r.versao_base ?? 0) + 1,
  });
  r.etapa = "aprovado";
  r.agente_id = agente.id;
  salvar();
  return agenteParaApi(agente, usuario);
});

// ----- monitoramento -----
const diasDe = (q) => Math.min(Math.max(Number(q.get("dias")) || 30, 1), 30);
rota("GET", "/monitoramento/resumo", ({ usuario, q }) => monitoramento("resumo", usuario, diasDe(q)));
rota("GET", "/monitoramento/uso-diario", ({ usuario, q }) => monitoramento("uso-diario", usuario, diasDe(q)));
rota("GET", "/monitoramento/agentes", ({ usuario, q }) => monitoramento("agentes", usuario, diasDe(q)));
rota("GET", "/monitoramento/alertas", ({ usuario }) => alertas(usuario));

const ROTAS_PUBLICAS = ["/health", "/auth/login", "/auth/link", "/auth/link/entrar"];

/** Ponto de entrada usado por api.js em modo mock. */
export async function atender(metodo, caminhoCompleto, corpo, token) {
  carregar();
  await esperar(120 + Math.random() * 200);
  const [caminho, busca = ""] = caminhoCompleto.split("?");
  for (const r of ROTAS) {
    const m = r.metodo === metodo && caminho.match(r.padrao);
    if (!m) continue;
    const usuario = ROTAS_PUBLICAS.includes(caminho) ? null : usuarioDoToken(token);
    // structuredClone: a tela nunca altera o "banco" por referência
    return structuredClone(r.funcao({ usuario, corpo, p: m.groups || {}, q: new URLSearchParams(busca) }));
  }
  throw new ErroApi(404, "Rota não encontrada.");
}

/** POST /conversas/{id}/mensagens com um passo por vez (imita o SSE da Sprint 3). */
export async function enviarMensagemComPassos(conversaId, texto, token, aoPasso) {
  carregar();
  const usuario = usuarioDoToken(token);
  const conversa = buscarConversa(conversaId, usuario);
  const agente = buscarAgente(conversa.agente_id, usuario, "EXECUTAR");
  const limpo = String(texto || "").trim();
  if (!limpo) throw new ErroApi(422, "Escreva uma mensagem.", "validacao");
  if (limpo.length > 2000) throw new ErroApi(422, "Mensagem muito longa (máximo 2.000 caracteres).", "validacao");
  conferirLimite(usuario);

  conversa.mensagens.push({ id: novoId("m"), autor: "usuario", texto: limpo, criada_em: agora() });
  conversa.titulo ||= limpo.slice(0, 60);
  salvar();

  const r = turno({
    texto: limpo, usuario, u2: usuarioCamada2(usuario), pendente: conversa.pendente, enviadoPor: enviadoPorDe(usuario),
    ferramentasDoAgente: conversa.origem === "automacao" ? agente.ferramentas : [...agente.ferramentas, ...FERRAMENTAS_DA_PLATAFORMA_NO_CHAT],
    prepararAutomacao: ({ texto: pedido, anterior }) => automacoes.prepararPeloChat({ usuario, agente, texto: pedido, anterior }),
  });
  for (const passo of r.trajetoria) {
    await esperar(passo.acao === "USAR" ? 750 : 380);
    aoPasso?.(structuredClone(passo));
  }
  await esperar(200);

  const resposta = { id: novoId("m"), autor: "agente", texto: r.resposta, tipo: r.tipo, trajetoria: r.trajetoria, uso: r.uso, confirmacao: r.confirmacao, criada_em: agora() };
  conversa.mensagens.push(resposta);
  conversa.pendente = r.pendente;
  conversa.atualizada_em = resposta.criada_em;
  registrarUso(usuario, agente.id, r);
  if (conversa.origem === "automacao") automacoes.aoMudarConversa(conversa);
  salvar();
  return structuredClone({ id: resposta.id, resposta: r.resposta, tipo: r.tipo, trajetoria: r.trajetoria, uso: r.uso, confirmacao: r.confirmacao, criada_em: resposta.criada_em });
}

export const CENARIOS_DEMO = { CLIENTE_COM_FALHA };
