// Peças das telas de Automações: rótulos, horários, estado, interruptor, menu e o acompanhamento de uma execução.
import { api } from "../api.js";
import { h } from "../util.js";
import { icone } from "../icones.js";
import { abrirDialogo } from "./dialogo.js";

const FUSO = "America/Sao_Paulo";
const DIA_MS = 86400000;
const INTERVALO_DA_CONSULTA_MS = 3000;
const LIMITE_DA_CONSULTA_MS = 5 * 60 * 1000;

export const MAXIMO_DE_FALHAS = 3;

/** Texto que a conversa de "Conversar para criar" já traz na caixa de mensagem. */
export const TEXTO_PARA_CRIAR_PELO_CHAT = "Quero criar uma automação: ";

export const DIAS_DA_SEMANA = [
  { valor: 0, curto: "Seg", nome: "segunda" },
  { valor: 1, curto: "Ter", nome: "terça" },
  { valor: 2, curto: "Qua", nome: "quarta" },
  { valor: 3, curto: "Qui", nome: "quinta" },
  { valor: 4, curto: "Sex", nome: "sexta" },
  { valor: 5, curto: "Sáb", nome: "sábado" },
  { valor: 6, curto: "Dom", nome: "domingo" },
];

export const FREQUENCIAS = [
  { valor: "diaria", rotulo: "Todo dia" },
  { valor: "dias_uteis", rotulo: "Dias úteis" },
  { valor: "semanal", rotulo: "Semanal" },
  { valor: "uma_vez", rotulo: "Uma vez" },
];

export const SITUACOES = {
  rodando: { rotulo: "Rodando agora", classe: "info" },
  concluida: { rotulo: "Concluída", classe: "ok", icone: "check" },
  sem_novidades: { rotulo: "Sem novidades", classe: "", icone: "check" },
  aguardando_voce: { rotulo: "Aguardando você", classe: "aviso", icone: "pergunta" },
  falhou: { rotulo: "Falhou", classe: "erro", icone: "alerta" },
  negada: { rotulo: "Sem acesso", classe: "erro", icone: "cadeado" },
};

export const MOTIVOS_DA_PAUSA = {
  manual: "Pausada por você.",
  falhas_seguidas: `Pausada depois de ${MAXIMO_DE_FALHAS} falhas seguidas. Veja o histórico e retome quando quiser.`,
  sem_acesso: "Pausada porque você não tem mais acesso a este agente.",
  concluida: "Já rodou. Uma execução única não se repete: para rodar de novo, agende outra data.",
  perdida: "Não rodou: a plataforma estava fora do ar no horário e o prazo de 24 horas para rodar atrasada passou.",
};

/** Execução única que já terminou: rodou ("concluida") ou perdeu o prazo ("perdida"). Não é pausa nem problema da pessoa. */
export const execucaoUnicaEncerrada = (a) => !a.ativa && ["concluida", "perdida"].includes(a.motivo_pausa);

export const MOTIVOS_DA_EXECUCAO = {
  max_passos: "O agente passou do limite de passos.",
  repeticao: "O agente repetiu a mesma ação.",
  tempo: "A execução passou do tempo limite.",
  modelo_indisponivel: "O modelo não respondeu.",
  erro_interno: "Erro inesperado na execução.",
  reinicio: "A plataforma reiniciou no meio da execução.",
  sem_acesso: "Você não tinha acesso ao agente na hora de rodar.",
  diretorio_indisponivel: "Não consegui conferir o seu acesso agora.",
  registro_de_uso: "Não consegui registrar o uso do modelo.",
  previa_perdida: "A prévia do envio se perdeu antes de você decidir.",
};

export const ORIGENS_DA_EXECUCAO = { agenda: "Na agenda", manual: "Rodada por você" };

export const FALHAS = ["falhou", "negada"];

export const pausadaComProblema = (a) => !a.ativa && ["falhas_seguidas", "sem_acesso"].includes(a.motivo_pausa);

export const criadaPeloChat = (a) => a.criada_por === "chat";

export function selo(classe, texto, nomeIcone = null) {
  return h("span", { class: `selo ${classe}` }, nomeIcone ? icone(nomeIcone) : null, texto);
}

function seloComRotulo({ rotulo, classe, icone: nomeIcone }, rodando = false) {
  return rodando
    ? h("span", { class: `selo ${classe}` }, h("span", { class: "girando pequeno", "aria-hidden": "true" }), rotulo)
    : selo(classe, rotulo, nomeIcone);
}

/** Selo da última execução (histórico e pendências). */
export function seloDaSituacao(situacao) {
  return seloComRotulo(SITUACOES[situacao] ?? { rotulo: situacao, classe: "" }, situacao === "rodando");
}

/** O estado que a pessoa precisa ver primeiro: pausada, rodando, esperando ela, falha na última ou ativa. */
export function estadoDaAutomacao(a) {
  const ultima = a.ultima_execucao?.situacao;
  if (!a.ativa && a.motivo_pausa === "concluida") {
    // A execução única já foi reservada, mas a rodada pode estar andando, esperando a pessoa ou ter falhado.
    if (ultima === "rodando") return { rotulo: "Rodando agora", classe: "info", rodando: true };
    if (a.pendencias > 0 || ultima === "aguardando_voce") return { rotulo: "Aguardando você", classe: "aviso", icone: "pergunta" };
    if (FALHAS.includes(ultima)) return { rotulo: "Falhou", classe: "erro", icone: "alerta" };
    return { rotulo: "Concluída", classe: "ok", icone: "check" };
  }
  if (!a.ativa && a.motivo_pausa === "perdida") return { rotulo: "Não rodou", classe: "aviso", icone: "alerta" };
  if (!a.ativa) return pausadaComProblema(a) ? { rotulo: "Pausada", classe: "erro", icone: "alerta" } : { rotulo: "Pausada", classe: "" };
  if (ultima === "rodando") return { rotulo: "Rodando agora", classe: "info", rodando: true };
  if (a.pendencias > 0 || ultima === "aguardando_voce") return { rotulo: "Aguardando você", classe: "aviso", icone: "pergunta" };
  if (FALHAS.includes(ultima)) return { rotulo: "Falhou na última", classe: "erro", icone: "alerta" };
  return { rotulo: "Ativa", classe: "ok", icone: "check" };
}

export const seloDoEstado = (estado) => seloComRotulo(estado, estado.rodando);

// ---------- agenda e horários (sempre no horário de Brasília) ----------
/** Mesmo texto que o back-end devolve em `agenda_texto`; serve para mostrar a agenda enquanto a pessoa ainda edita. */
export function textoDaAgenda({ frequencia, dias_semana: dias = [], hora, data }) {
  if (frequencia === "uma_vez") return textoDaExecucaoUnica(data, hora);
  if (frequencia === "diaria") return `Todo dia às ${hora}`;
  if (frequencia === "dias_uteis") return `Dias úteis às ${hora}`;
  const nomes = DIAS_DA_SEMANA.filter((d) => dias.includes(d.valor)).map((d) => d.nome);
  if (!nomes.length) return `Escolha ao menos um dia, às ${hora}`;
  const lista = nomes.length === 1 ? nomes[0] : `${nomes.slice(0, -1).join(", ")} e ${nomes.at(-1)}`;
  const soFimDeSemana = dias.every((d) => d >= 5);
  return `${soFimDeSemana ? "Todo" : "Toda"} ${lista} às ${hora}`;
}

/** "Hoje, 08/12 às 14:01", "Amanhã, 09/12 às 09:00" ou "Uma vez, em 15/12/2026 às 08:00". */
function textoDaExecucaoUnica(data, hora) {
  if (!data) return `Escolha o dia, às ${hora}`;
  const [ano, mes, dia] = data.split("-");
  if (data === chaveDoDia(partesDe(new Date()))) return `Hoje, ${dia}/${mes} às ${hora}`;
  if (data === chaveDoDia(partesDe(new Date(Date.now() + DIA_MS)))) return `Amanhã, ${dia}/${mes} às ${hora}`;
  return `Uma vez, em ${dia}/${mes}/${ano} às ${hora}`;
}

const formatadorDePartes = new Intl.DateTimeFormat("pt-BR", {
  timeZone: FUSO, weekday: "long", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});

function partesDe(instante) {
  return Object.fromEntries(formatadorDePartes.formatToParts(instante).map((p) => [p.type, p.value]));
}

const chaveDoDia = (partes) => `${partes.year}-${partes.month}-${partes.day}`;

/** O dia de hoje em Brasília como AAAA-MM-DD (o `min` do campo de data da execução única). */
export const hojeEmBrasilia = () => chaveDoDia(partesDe(new Date()));

/** "hoje às 09:00", "amanhã às 09:00", "segunda, 14/12 às 09:00" ou "ontem às 08:30". */
export function textoDoMomento(iso) {
  if (!iso) return "";
  const instante = new Date(iso);
  const partes = partesDe(instante);
  const hora = `${partes.hour}:${partes.minute}`;
  const dia = chaveDoDia(partes);
  const agora = Date.now();
  if (dia === chaveDoDia(partesDe(new Date(agora)))) return `hoje às ${hora}`;
  if (dia === chaveDoDia(partesDe(new Date(agora + DIA_MS)))) return `amanhã às ${hora}`;
  if (dia === chaveDoDia(partesDe(new Date(agora - DIA_MS)))) return `ontem às ${hora}`;
  const semana = partes.weekday.replace("-feira", "");
  return `${semana}, ${partes.day}/${partes.month} às ${hora}`;
}

export function duracao(inicio, fim) {
  if (!inicio || !fim) return "";
  const segundos = Math.max(0, Math.round((Date.parse(fim) - Date.parse(inicio)) / 1000));
  return segundos < 60 ? `${segundos} s` : `${Math.floor(segundos / 60)} min ${String(segundos % 60).padStart(2, "0")} s`;
}

// ---------- componentes ----------
/** Interruptor de verdade: botão com `role="switch"`. O rótulo é o nome da automação; o estado vai em `aria-checked`. */
export function interruptor({ ativa, rotulo, aoAlternar, dados = {} }) {
  return h("button", {
    class: "interruptor", type: "button", role: "switch", "aria-checked": String(ativa), "aria-label": rotulo, onclick: aoAlternar, ...dados,
  }, h("span", { class: "interruptor-bola", "aria-hidden": "true" }));
}

let contadorDeMenus = 0;

/**
 * Botão que abre um menu. `botao`: `{ classe, conteudo }`; `itens`: `{ rotulo, descricao, icone, href | aoClicar }`.
 * Setas movem entre os itens, Esc fecha e devolve o foco, clicar fora ou Tab fecha.
 */
export function menuDeAcoes({ rotulo, botao: aparencia, itens, classe = "" }) {
  const id = `menu-acoes-${++contadorDeMenus}`;
  const botao = h("button", {
    class: aparencia.classe, type: "button", "aria-haspopup": "menu", "aria-expanded": "false", "aria-controls": id,
    onclick: () => (lista.hidden ? abrir() : fechar(true)),
    onkeydown: (evento) => {
      if (evento.key !== "ArrowDown" || !lista.hidden) return;
      evento.preventDefault();
      abrir();
    },
  }, aparencia.conteudo);
  const entradas = itens.map((item) =>
    h(item.href ? "a" : "button", {
      class: "item-menu", role: "menuitem", tabindex: "-1", href: item.href, type: item.href ? null : "button",
      onclick: () => {
        fechar(!item.href);
        item.aoClicar?.();
      },
    },
      icone(item.icone),
      h("span", { class: "textos" }, h("strong", {}, item.rotulo), item.descricao ? h("span", { class: "texto-3" }, item.descricao) : null),
    ),
  );
  const lista = h("div", { class: "menu-acoes", id, role: "menu", "aria-label": rotulo, hidden: true }, entradas);
  const raiz = h("div", { class: `menu-acoes-raiz ${classe}` }, botao, lista);

  function aoClicarFora(evento) {
    if (!raiz.isConnected || !raiz.contains(evento.target)) fechar(false);
  }

  function aoTeclar(evento) {
    if (evento.key === "Escape") {
      evento.preventDefault();
      fechar(true);
    } else if (evento.key === "ArrowDown" || evento.key === "ArrowUp") {
      evento.preventDefault();
      const passo = evento.key === "ArrowDown" ? 1 : -1;
      const indice = entradas.indexOf(document.activeElement);
      const destino = indice === -1 ? (passo === 1 ? 0 : entradas.length - 1) : (indice + passo + entradas.length) % entradas.length;
      entradas[destino].focus();
    } else if (evento.key === "Tab") {
      fechar(false);
    }
  }

  function abrir() {
    lista.hidden = false;
    botao.setAttribute("aria-expanded", "true");
    document.addEventListener("mousedown", aoClicarFora);
    document.addEventListener("keydown", aoTeclar);
    entradas[0].focus();
  }

  function fechar(devolverFoco) {
    lista.hidden = true;
    botao.setAttribute("aria-expanded", "false");
    document.removeEventListener("mousedown", aoClicarFora);
    document.removeEventListener("keydown", aoTeclar);
    if (devolverFoco) botao.focus();
  }

  return raiz;
}

/**
 * Consulta a automação a cada 3 s até a última execução sair de "rodando" (no máximo 5 minutos).
 * `aoAtualizar(automacao)` recebe cada resposta; `aoDemorar()` avisa quando passa do limite. Devolve a função que para.
 */
export function acompanharExecucao(id, { aoAtualizar, aoDemorar }) {
  const inicio = Date.now();
  let parado = false;
  let temporizador = null;

  async function consultar() {
    if (parado) return;
    try {
      const automacao = await api.automacao(id);
      if (parado) return;
      aoAtualizar(automacao);
      if (automacao.ultima_execucao?.situacao !== "rodando") return;
    } catch (erro) {
      if (erro.status && erro.status < 500) return;
    }
    if (Date.now() - inicio >= LIMITE_DA_CONSULTA_MS) return aoDemorar?.();
    temporizador = setTimeout(consultar, INTERVALO_DA_CONSULTA_MS);
  }

  temporizador = setTimeout(consultar, INTERVALO_DA_CONSULTA_MS);
  return () => {
    parado = true;
    clearTimeout(temporizador);
  };
}

/**
 * Pergunta antes de apagar. `aoApagar()` roda depois que o back-end apagou; a janela fecha sozinha.
 * Devolve a janela (com `fechar`), para a tela fechá-la se a pessoa sair antes.
 */
export function confirmarExclusao(automacao, aoApagar) {
  const erro = h("div", { class: "erro-caixa", role: "alert", hidden: true });
  const botaoApagar = h("button", { class: "botao perigo", type: "button", "data-foco-inicial": true,
    onclick: async () => {
      botaoApagar.disabled = true;
      try {
        await api.apagarAutomacao(automacao.id);
      } catch (e) {
        erro.textContent = e.message;
        erro.hidden = false;
        botaoApagar.disabled = false;
        return;
      }
      dialogo.fechar();
      aoApagar();
    } }, "Apagar");
  const dialogo = abrirDialogo({
    titulo: "Apagar esta automação?",
    conteudo: h("div", { class: "formulario-dialogo" },
      h("p", {}, `"${automacao.nome}" deixa de rodar. As conversas que ela já gerou continuam no seu Chat.`),
      automacao.pendencias ? h("p", { class: "caixa-aviso" }, "As prévias que ainda esperam a sua resposta são descartadas e nada será enviado.") : null,
      erro,
      h("div", { class: "linha acoes-dialogo" }, h("button", { class: "botao", type: "button", onclick: () => dialogo.fechar() }, "Cancelar"), botaoApagar),
    ),
  });
  return dialogo;
}
