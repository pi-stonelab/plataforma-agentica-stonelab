// Peças reaproveitadas entre telas.
import { temaEscolhido, guardarTema } from "../tema.js";
import { h, formatar } from "../util.js";
import { icone } from "../icones.js";
import { cartaoConfirmacao } from "./cartaoConfirmacao.js";

export function carregando(texto = "Carregando…") {
  return h("div", { class: "carregando", role: "status" }, h("span", { class: "girando" }), texto);
}

export function caixaErro(erro, tentarDeNovo) {
  return h("div", { class: "erro-caixa", role: "alert" },
    erro?.message || String(erro),
    tentarDeNovo ? h("div", { style: { marginTop: "8px" } }, h("button", { class: "botao pequeno", type: "button", onclick: tentarDeNovo }, "Tentar de novo")) : null,
  );
}

export function vazio(nomeIcone, titulo, texto, acao = null) {
  return h("div", { class: "vazio" }, icone(nomeIcone), h("h3", {}, titulo), texto ? h("p", {}, texto) : null, acao);
}

/** Medidor de gasto: barra, marca em 80% e cor por faixa. */
export function medidorGasto(gasto, limite) {
  const fracao = limite ? gasto / limite : 0;
  const classe = fracao >= 1 ? "erro" : fracao >= 0.8 ? "aviso" : "";
  return h("div", {
    class: `medidor ${classe}`,
    role: "meter",
    "aria-valuemin": 0,
    "aria-valuemax": limite,
    "aria-valuenow": gasto,
    "aria-label": `Gasto do mês: ${formatar.moeda(gasto)} de ${formatar.moeda(limite)}`,
  },
    h("div", { class: "preenchido", style: { width: `${Math.min(fracao, 1) * 100}%` } }),
    h("div", { class: "marca-80", title: "Aviso em 80%" }),
  );
}

/** Aviso de que o limite do mês acabou. Devolve null abaixo de 100%. */
export function avisoDeLimite(uso, { verUso = true } = {}) {
  if (!uso?.limite || uso.gasto / uso.limite < 1) return null;
  return h("div", { class: "aviso-limite", role: "status" },
    icone("alerta"),
    h("span", {}, `Você chegou a 100% do limite do mês (${formatar.moeda(uso.gasto)} de ${formatar.moeda(uso.limite)}). Novas mensagens precisam da aprovação do seu gestor.`),
    verUso ? h("a", { href: "#/monitoramento" }, "Ver uso") : null,
  );
}

// ---------- Tema (claro, escuro ou o do sistema) ----------
const OPCOES_DE_TEMA = [
  { valor: "auto", rotulo: "Automático (segue o sistema)", icone: "computador" },
  { valor: "claro", rotulo: "Claro", icone: "sol" },
  { valor: "escuro", rotulo: "Escuro", icone: "lua" },
];

/** "Tema" e três botões. Há uma linha na barra lateral e outra no "Mais" do celular; as duas ficam em sincronia. */
export function linhaDeTema() {
  const escolhido = temaEscolhido();
  const escolher = (valor) => {
    guardarTema(valor);
    document.querySelectorAll(".seletor-tema button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.opcao === valor)));
  };
  return h("div", { class: "linha-tema" },
    h("span", {}, "Tema"),
    h("div", { class: "seletor-tema", role: "group", "aria-label": "Tema da interface" },
      OPCOES_DE_TEMA.map((o) => h("button", {
        type: "button", dataset: { opcao: o.valor }, title: o.rotulo, "aria-label": o.rotulo,
        "aria-pressed": String(o.valor === escolhido), onclick: () => escolher(o.valor),
      }, icone(o.icone))),
    ),
  );
}

// ---------- Trajetória do agente (o "rastro" da KAN-60) ----------
const ICONE_ACAO = { LER: "livro", USAR: "ferramenta", PERGUNTAR: "pergunta", FINAL: "check", CONFIRMAR: "cadeado", BLOQUEIO: "escudo" };
const ROTULO_ACAO = { LER: "Leu", USAR: "Usou ferramenta", PERGUNTAR: "Perguntou", FINAL: "Respondeu", CONFIRMAR: "Pediu confirmação", BLOQUEIO: "Barrou o pedido", LIMITE: "Interrompeu", INVALIDO: "Formato inválido" };

// `tipo_erro` das ferramentas (CONTRATO_API.md, §4.7) em linguagem de quem usa.
const MOTIVO_DO_ERRO = {
  parametro_invalido: "faltou um dado ou ele veio errado",
  permissao_negada: "o seu cargo não libera isso",
  nao_encontrado: "não achei o registro",
  ferramenta_inexistente: "a ferramenta não existe",
  ferramenta_inativa: "a ferramenta está desativada",
  integracao_indisponivel: "o serviço está fora do ar",
  erro_interno: "houve um erro interno",
};

// Passos que o motor (agente.py) escreve sem a seta: "Passo 2: resposta final entregue", "Passo 4: modelo indisponível".
const PASSO_SEM_SETA = /^Passo\s+(\d+):\s*(resposta final entregue|limite: .*|modelo indisponível.*)$/i;

const CHAVE_DETALHES_TECNICOS = "stonelab.detalhes-tecnicos";
let contadorDeRastros = 0;

/**
 * Aceita os dois formatos de passo:
 *  - objeto {passo, acao, alvo, resumo, status, tipo_erro, pensamento} (proposto no CONTRATO_API.md)
 *  - texto "Passo 3: USAR -> 'consultar_cliente' executada: sucesso" (o que agente.py devolve hoje)
 */
export function normalizarPasso(passo, indice = 0) {
  if (passo && typeof passo === "object") return passo;
  const texto = String(passo ?? "");
  const semSeta = texto.match(PASSO_SEM_SETA);
  if (semSeta) {
    const acao = /^resposta final/i.test(semSeta[2]) ? "FINAL" : "LIMITE";
    return { passo: Number(semSeta[1]), acao, alvo: "", resumo: semSeta[2], status: "ok", tipo_erro: null };
  }
  const m = texto.match(/^Passo\s+(\d+):\s*(\w+)\s*->\s*(.*)$/i);
  const resumo = m ? m[3] : texto;
  const ehLimite = Boolean(m) && /^limite:/i.test(resumo);
  const status = ehLimite ? "ok" : /permissao_negada|bloqueado|não liberado/i.test(resumo) ? "bloqueado" : /erro|inválid|invalido|indisponivel/i.test(resumo) ? "erro" : "ok";
  const acao = ehLimite ? "LIMITE" : m ? m[2].toUpperCase() : "INVALIDO";
  return { passo: m ? Number(m[1]) : indice + 1, acao, alvo: "", resumo, status, tipo_erro: null };
}

/** Visão técnica de um passo: ação, alvo e resumo como o agente devolveu. */
export function itemPasso(bruto, indice) {
  const p = normalizarPasso(bruto, indice);
  const classe = p.status === "bloqueado" ? "bloqueado" : p.status === "erro" ? "erro" : "";
  const nomeIcone = p.status === "bloqueado" ? "cadeado" : p.status === "erro" ? "alerta" : ICONE_ACAO[p.acao] || "info";
  return h("li", { class: `passo ${classe}` },
    h("span", { class: "ponto" }, icone(nomeIcone)),
    h("div", {},
      h("div", { class: "linha", style: { gap: "6px" } },
        h("span", { class: "acao" }, `${p.passo}. ${ROTULO_ACAO[p.acao] || p.acao}`),
        p.alvo ? h("span", { class: "alvo" }, p.alvo) : null,
      ),
      h("div", {}, p.resumo),
      p.pensamento ? h("div", { class: "pensamento" }, p.pensamento) : null,
    ),
  );
}

const comPrimeiraMaiuscula = (texto) => (texto ? texto[0].toUpperCase() + texto.slice(1) : texto);

// Nomes de ferramenta e de área vêm sem acento (são identificadores); aqui voltam a ser português.
const PALAVRAS_COM_ACENTO = {
  transacoes: "transações", liquidacoes: "liquidações", endereco: "endereço", historico: "histórico", email: "e-mail", cep: "CEP",
  automacao: "automação", automacoes: "automações", comunicacao: "comunicação", integracoes: "integrações", calendario: "calendário",
  relatorio: "relatório", ferramentas: "ferramentas", disputas: "disputas", recebiveis: "recebíveis", cobranca: "cobrança",
};

/** "consultar_cliente" vira "Consultar cliente". Sem alvo, procura o nome entre aspas no resumo. */
function nomeLegivel(p) {
  const bruto = p.alvo || p.resumo?.match(/'([a-z0-9_]+)'/i)?.[1] || "";
  const nome = bruto.split("/").at(-1).split("_").map((palavra) => PALAVRAS_COM_ACENTO[palavra] ?? palavra).join(" ").trim();
  return nome ? comPrimeiraMaiuscula(nome) : "";
}

/** "a ferramenta Consultar cliente", ou "uma ferramenta" quando o passo não diz qual. */
const frasePorFerramenta = (p) => (nomeLegivel(p) ? `a ferramenta ${nomeLegivel(p)}` : "uma ferramenta");

/** O alvo de um LER é um caminho: vazio é o índice, "area" é uma área e "area/ferramenta" é a ficha de uma ferramenta. */
function textoDaLeitura(p) {
  const partes = (p.alvo || "").split("/").filter(Boolean);
  if (partes.length >= 2) return `Leu como funciona ${nomeLegivel(p)}`;
  if (partes.length === 1) return `Leu a área ${nomeLegivel(p)}`;
  return "Viu quais ferramentas estão liberadas para você";
}

function textoDoLimite(resumo) {
  if (/tempo/i.test(resumo)) return "Parou porque o tempo do turno acabou";
  if (/mesma ferramenta/i.test(resumo)) return "Parou porque repetiu a mesma ferramenta com os mesmos dados";
  if (/indispon/i.test(resumo)) return "O modelo ficou indisponível";
  return "Parou por um limite do turno";
}

/** Um passo em frase de quem trabalha: o que o agente fez, sem o vocabulário do protocolo. */
export function descreverPasso(bruto, indice = 0) {
  const p = normalizarPasso(bruto, indice);
  if (p.acao === "BLOQUEIO") return { icone: "escudo", tom: "erro", texto: "Barrou o pedido pelas travas de segurança" };
  if (p.status === "bloqueado") {
    return { icone: "escudo", tom: "erro", texto: p.acao === "USAR" ? `Tentou usar ${frasePorFerramenta(p)}, mas a permissão barrou` : "Tentou algo que não está liberado para você" };
  }
  if (p.status === "erro") {
    const motivo = MOTIVO_DO_ERRO[p.tipo_erro];
    return { icone: "alerta", tom: "aviso", texto: p.acao === "USAR" ? `Tentou usar ${frasePorFerramenta(p)}, mas falhou${motivo ? `: ${motivo}` : ""}` : "Este passo falhou" };
  }
  switch (p.acao) {
    case "LER": return { icone: "livro", tom: "ok", texto: textoDaLeitura(p) };
    case "USAR": return { icone: "ferramenta", tom: "ok", texto: `Usou ${frasePorFerramenta(p)}` };
    case "PERGUNTAR": return { icone: "pergunta", tom: "info", texto: "Pediu uma informação a você" };
    case "CONFIRMAR": return { icone: "cadeado", tom: "aviso", texto: "Pediu a sua confirmação antes de agir" };
    case "FINAL": return { icone: "check", tom: "ok", texto: "Montou a resposta" };
    case "LIMITE": return { icone: "alerta", tom: "aviso", texto: textoDoLimite(p.resumo) };
    default: return { icone: "info", tom: "aviso", texto: "O modelo respondeu fora do formato e este passo foi descartado" };
  }
}

function itemDaLinhaDoTempo(descricao) {
  return h("li", { class: `passo-humano ${descricao.tom}` }, h("span", { class: "ponto-humano" }, icone(descricao.icone)), h("span", {}, descricao.texto));
}

/** Passo em frase, para a lista que cresce enquanto o agente trabalha. */
export function itemPassoHumano(bruto, indice) {
  return itemDaLinhaDoTempo(descreverPasso(bruto, indice));
}

/** Leituras seguidas viram uma linha só, para a lista não repetir "Leu" três vezes. */
function linhasDoTempo(passos) {
  const linhas = [];
  passos.forEach((bruto, indice) => {
    const p = normalizarPasso(bruto, indice);
    const anterior = linhas.at(-1);
    const leituraOk = p.acao === "LER" && p.status === "ok";
    if (leituraOk && anterior?.leituras) {
      anterior.leituras += 1;
      anterior.texto = `Leu ${anterior.leituras} páginas de orientação antes de agir`;
      return;
    }
    linhas.push({ ...descreverPasso(p), leituras: leituraOk ? 1 : 0 });
  });
  return linhas;
}

/** "a ferramenta X", "as ferramentas X e Y" ou "N ferramentas" (a partir de três, a lista fica na linha do tempo). */
function listaDeFerramentas(nomes) {
  if (nomes.length === 1) return `a ferramenta ${nomes[0]}`;
  if (nomes.length === 2) return `as ferramentas ${nomes.join(" e ")}`;
  return `${nomes.length} ferramentas`;
}

/** A linha que fica sempre visível: o que foi usado, quantos passos e quanto tempo levou. */
function resumoDaTrajetoria(passos, uso) {
  const normalizados = passos.map(normalizarPasso);
  const usos = normalizados.filter((p) => p.acao === "USAR");
  const barrados = usos.filter((p) => p.status === "bloqueado");
  const falhas = usos.filter((p) => p.status === "erro");
  const nomes = [...new Set(usos.map(nomeLegivel).filter(Boolean))];
  let resumo;
  if (normalizados.some((p) => p.acao === "BLOQUEIO") || (barrados.length && barrados.length === usos.length)) {
    resumo = { icone: "escudo", tom: "erro", texto: barrados.length && nomes.length ? `Tentou usar ${listaDeFerramentas(nomes)}, barrado pela permissão` : "Pedido barrado pelas travas de segurança" };
  } else if (falhas.length) {
    resumo = { icone: "alerta", tom: "aviso", texto: nomes.length ? `Usou ${listaDeFerramentas(nomes)}, com falha` : "Uma ferramenta falhou" };
  } else if (normalizados.some((p) => p.acao === "CONFIRMAR")) {
    resumo = { icone: "cadeado", tom: "aviso", texto: "Preparou uma ação para você confirmar" };
  } else if (normalizados.some((p) => p.acao === "PERGUNTAR")) {
    resumo = { icone: "pergunta", tom: "info", texto: "Pediu uma informação a você" };
  } else {
    resumo = { icone: "check", tom: "ok", texto: nomes.length ? `Usou ${listaDeFerramentas(nomes)}` : "Respondeu sem usar ferramentas" };
  }
  const partes = [resumo.texto, `${passos.length} ${passos.length === 1 ? "passo" : "passos"}`];
  if (uso?.latencia_ms) partes.push(formatar.ms(uso.latencia_ms));
  return { ...resumo, texto: partes.join(" · ") };
}

function detalhesTecnicosLigados() {
  try {
    return localStorage.getItem(CHAVE_DETALHES_TECNICOS) === "1";
  } catch {
    return false;
  }
}

function lembrarDetalhesTecnicos(ligado) {
  try {
    localStorage.setItem(CHAVE_DETALHES_TECNICOS, ligado ? "1" : "0");
  } catch {
    // sem armazenamento no navegador, a escolha vale só até recarregar
  }
}

/**
 * "Como cheguei nisso": uma linha de resumo e, ao abrir, os passos em frases.
 * "Detalhes técnicos" mostra ação, alvo e resumo como o agente devolveu, mais tokens e custo simulado.
 * `acoes` são botões extras que ficam na linha de resumo (ex.: copiar a resposta).
 */
export function trajetoria(passos, { aberta = false, uso = null, acoes = [] } = {}) {
  if (!passos?.length) return acoes.length ? h("div", { class: "rastro" }, h("div", { class: "rastro-resumo" }, acoes)) : null;
  const resumo = resumoDaTrajetoria(passos, uso);
  const idDoDetalhe = `rastro-${++contadorDeRastros}`;
  const ligado = detalhesTecnicosLigados();

  const tecnico = h("div", { class: "rastro-tecnico", hidden: !ligado },
    h("ol", { class: "passos" }, passos.map(itemPasso)),
    uso ? h("div", { class: "meta", title: "Tokens, latência e custo simulado desta resposta" }, textoUso(uso)) : null,
  );
  const chave = h("button", {
    class: "interruptor", type: "button", role: "switch", "aria-checked": String(ligado), "aria-labelledby": `${idDoDetalhe}-rotulo`,
    onclick: () => {
      const ligar = chave.getAttribute("aria-checked") !== "true";
      chave.setAttribute("aria-checked", String(ligar));
      tecnico.hidden = !ligar;
      if (ligar) tecnico.scrollIntoView({ block: "nearest" });
      lembrarDetalhesTecnicos(ligar);
    },
  }, h("span", { class: "interruptor-bola" }));

  const detalhe = h("div", { class: "rastro-detalhe", id: idDoDetalhe, hidden: !aberta },
    h("ol", { class: "linha-do-tempo" }, linhasDoTempo(passos).map(itemDaLinhaDoTempo)),
    h("div", { class: "chave-tecnica" }, chave, h("span", { id: `${idDoDetalhe}-rotulo` }, "Detalhes técnicos")),
    tecnico,
  );
  const alternar = h("button", {
    class: "botao-texto", type: "button", "aria-expanded": String(aberta), "aria-controls": idDoDetalhe,
    onclick: () => {
      const abrir = detalhe.hidden;
      detalhe.hidden = !abrir;
      alternar.setAttribute("aria-expanded", String(abrir));
      if (abrir) detalhe.scrollIntoView({ block: "nearest" });
    },
  }, "Como cheguei nisso", icone("baixo"));

  return h("div", { class: "rastro" },
    h("div", { class: `rastro-resumo ${resumo.tom}` }, icone(resumo.icone), h("span", { class: "rastro-texto" }, resumo.texto), alternar, acoes),
    detalhe,
  );
}

export function textoUso(uso) {
  if (!uso) return null;
  const tokens = (uso.tokens_entrada || 0) + (uso.tokens_saida || 0);
  return `${formatar.numero(tokens)} tokens · ${formatar.ms(uso.latencia_ms || 0)} · ${formatar.moeda(uso.custo || 0)} (simulado)`;
}

// ---------- Pendências das automações ("Aguardando você") ----------
const TEXTO_DA_PENDENCIA = {
  pergunta: "Tem uma pergunta para você",
  confirmacao: "Tem uma prévia esperando a sua confirmação",
};

/** Itens de `GET /automacoes/pendencias`, do mais antigo para o mais novo. Cada um abre a conversa da execução.
 *  Com `aoDecidir(resposta, cartao, aprovou)`, a prévia aparece ali mesmo com os botões de enviar e descartar. */
export function listaPendencias(itens, { aoDecidir = null } = {}) {
  return h("ul", { class: "lista-pendencias" }, itens.map((p) => {
    const comCartao = Boolean(aoDecidir && p.tipo === "confirmacao" && p.confirmacao);
    return h("li", { class: `pendencia ${comCartao ? "com-cartao" : ""}` },
      h("span", { class: "ponto-pendencia", "aria-hidden": "true" }, icone(p.tipo === "confirmacao" ? "cadeado" : "pergunta")),
      h("div", { class: "textos" },
        h("strong", {}, p.automacao_nome),
        h("div", { class: "texto-3" }, `${TEXTO_DA_PENDENCIA[p.tipo] ?? TEXTO_DA_PENDENCIA.pergunta} · ${formatar.relativo(p.desde)}`),
        comCartao ? cartaoConfirmacao(p.confirmacao, { id: p.conversa_id }, aoDecidir) : null,
      ),
      h("a", {
        class: `botao pequeno ${comCartao ? "" : "primario"}`, href: `#/chat/${p.conversa_id}`,
        "aria-label": `${comCartao ? "Abrir a conversa" : "Responder"}: ${p.automacao_nome}`,
      }, comCartao ? "Abrir conversa" : "Responder"),
    );
  }));
}
