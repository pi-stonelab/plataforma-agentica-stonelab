// Caixa de pergunta do Início: a pessoa escolhe o agente, escreve e já recebe a resposta.
// Não chama a API: abre #/chat/novo/<agenteId>?texto=...&enviar=1, e o chat cria a conversa e envia o texto.
import { h } from "../util.js";
import { icone } from "../icones.js";
import { ideiasPossiveis, ordemDasIdeias, ideiasDaRodada, IDEIAS_POR_RODADA } from "./sugestoesDePergunta.js";

const IDEIA_SEM_FERRAMENTA = "O que você consegue fazer por mim?";

/**
 * Fica escondida até chegar a lista de agentes e se a pessoa não puder conversar com nenhum.
 * `liberar` recebe só os agentes que a pessoa pode executar, o da plataforma primeiro (é o que vem marcado),
 * e os nomes das ferramentas que o cargo usa (ou null, se a lista não veio).
 */
export function perguntaRapida(ir) {
  let usaveis = [];
  let liberadas = null;
  let ideias = [];
  let rodada = 0;

  const campo = h("textarea", {
    class: "entrada pergunta-campo", id: "pergunta-inicio", rows: 3, maxlength: 2000,
    placeholder: "Escreva sua pergunta aqui…", "aria-label": "Sua pergunta",
    onkeydown: (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
    },
  });
  const escolha = h("select", { class: "pergunta-agente", "aria-label": "Agente que vai responder", onchange: () => mostrarIdeias() });
  const listaDeIdeias = h("div", { class: "ideias" });
  const maisIdeias = h("button", {
    class: "chip com-icone mais-ideias", type: "button", hidden: true,
    onclick: () => { rodada += 1; desenharIdeias(); },
  }, icone("brilho"), "Outras ideias");
  const exemplos = h("div", { class: "sugestoes" }, listaDeIdeias, maisIdeias);
  const form = h("form", {
    class: "pergunta-rapida",
    onsubmit: (evento) => {
      evento.preventDefault();
      const texto = campo.value.trim();
      if (!texto) return campo.focus();
      if (escolha.value) ir(`chat/novo/${escolha.value}?texto=${encodeURIComponent(texto)}&enviar=1`);
    },
  },
    campo,
    h("div", { class: "pergunta-rodape" },
      h("span", { class: "texto-3 so-teclado" }, "Enter envia · Shift+Enter quebra linha"),
      h("div", { class: "pergunta-acoes" },
        escolha,
        h("button", { class: "botao primario grande", type: "submit" }, icone("enviar"), "Perguntar"),
      ),
    ),
  );
  const elemento = h("section", { class: "pergunta-inicio", hidden: true, "aria-label": "Fazer uma pergunta" }, form, exemplos);

  const chipDeIdeia = (ideia) => h("button", {
    class: `chip ${ideia.automacao ? "com-icone" : ""}`, type: "button", title: ideia.texto === ideia.rotulo ? null : ideia.texto,
    onclick: () => { campo.value = ideia.texto; campo.focus(); },
  }, ideia.automacao ? icone("automacao") : null, ideia.rotulo);

  function desenharIdeias() {
    const daRodada = ideiasDaRodada(ideias, rodada);
    const mostradas = daRodada.length ? daRodada : [{ rotulo: IDEIA_SEM_FERRAMENTA, texto: IDEIA_SEM_FERRAMENTA }];
    listaDeIdeias.replaceChildren(...mostradas.map(chipDeIdeia));
    maisIdeias.hidden = ideias.length <= IDEIAS_POR_RODADA;
  }

  /** O objetivo do agente vai na dica do seletor; as ideias mudam com as ferramentas dele e do cargo. */
  function mostrarIdeias() {
    const agente = usaveis.find((a) => a.id === escolha.value);
    escolha.title = agente?.objetivo ?? "";
    ideias = agente ? ordemDasIdeias(ideiasPossiveis(agente, liberadas)) : [];
    rodada = 0;
    desenharIdeias();
  }

  function liberar(agentes, ferramentasLiberadas = null) {
    usaveis = agentes;
    liberadas = ferramentasLiberadas;
    elemento.hidden = !usaveis.length;
    const anterior = escolha.value;
    escolha.replaceChildren(...usaveis.map((a) => h("option", { value: a.id }, a.nome)));
    if (usaveis.length) escolha.value = usaveis.some((a) => a.id === anterior) ? anterior : usaveis[0].id;
    mostrarIdeias();
  }
  return { elemento, liberar };
}
