// Caixa de pergunta do Início: a pessoa escolhe o agente, escreve e já recebe a resposta.
// Não chama a API: abre #/chat/novo/<agenteId>?texto=...&enviar=1, e o chat cria a conversa e envia o texto.
import { h } from "../util.js";
import { icone } from "../icones.js";

const AGENTES_A_VISTA = 4;
const MAXIMO_DE_EXEMPLOS = 3;
const EXEMPLO_GERAL = "O que você consegue fazer por mim?";
// Só ferramentas cujo exemplo não depende de um código de lojista ou cliente, que muda entre o mock e o banco real.
const EXEMPLOS_POR_FERRAMENTA = {
  calcular_multa_atraso: "Calcule a multa de uma fatura de R$ 1.250,00 com 15 dias de atraso",
  consultar_endereco_cep: "Qual o endereço do CEP 01310-100?",
};

const inicial = (agente) => agente.nome.trim()[0]?.toUpperCase() ?? "?";
const exemplosDoAgente = (agente) =>
  [EXEMPLO_GERAL, ...agente.ferramentas.map((f) => EXEMPLOS_POR_FERRAMENTA[f]).filter(Boolean)].slice(0, MAXIMO_DE_EXEMPLOS);

/**
 * Fica escondida até chegar a lista de agentes e se a pessoa não puder conversar com nenhum.
 * `liberar` recebe só os agentes que a pessoa pode executar, o da plataforma primeiro.
 */
export function perguntaRapida(ir) {
  let usaveis = [];
  let escolhido = null;

  const campo = h("textarea", {
    class: "entrada pergunta-campo", id: "pergunta-inicio", rows: 3, maxlength: 2000,
    placeholder: "Escreva sua pergunta aqui…", "aria-label": "Sua pergunta",
    onkeydown: (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
    },
  });
  const opcoes = h("div", { class: "pergunta-agentes" });
  const objetivo = h("p", { class: "pergunta-objetivo" });
  const exemplos = h("div", { class: "sugestoes" });
  const form = h("form", {
    class: "pergunta-rapida",
    onsubmit: (evento) => {
      evento.preventDefault();
      const texto = campo.value.trim();
      if (!texto) return campo.focus();
      if (escolhido) ir(`chat/novo/${escolhido}?texto=${encodeURIComponent(texto)}&enviar=1`);
    },
  },
    h("fieldset", { class: "pergunta-escolha" },
      h("legend", {}, "Perguntar para"),
      opcoes,
      objetivo,
    ),
    campo,
    h("div", { class: "pergunta-rodape" },
      h("span", { class: "texto-3 so-teclado" }, "Enter envia · Shift+Enter quebra linha"),
      h("button", { class: "botao primario grande", type: "submit" }, icone("enviar"), "Perguntar"),
    ),
  );
  const elemento = h("section", { class: "pergunta-inicio", hidden: true, "aria-label": "Fazer uma pergunta" }, form, exemplos);

  function escolher(id) {
    escolhido = id;
    const agente = usaveis.find((a) => a.id === id);
    objetivo.textContent = agente?.objetivo ?? "";
    exemplos.replaceChildren(...(agente ? exemplosDoAgente(agente) : []).map((texto) =>
      h("button", { class: "chip", type: "button", onclick: () => { campo.value = texto; campo.focus(); } }, texto),
    ));
  }

  function opcaoDeAgente(agente) {
    return h("label", { class: "opcao-agente" },
      h("input", {
        type: "radio", name: "agente-da-pergunta", value: agente.id,
        checked: agente.id === escolhido ? "" : null, onchange: () => escolher(agente.id),
      }),
      h("span", { class: "monograma", "aria-hidden": "true" }, inicial(agente)),
      h("span", { class: "opcao-nome" }, agente.nome),
      h("span", { class: "opcao-marca", "aria-hidden": "true" }, icone("check")),
    );
  }

  /** Quatro agentes à vista; o resto entra num seletor, e quem for escolhido ali ocupa o último lugar à vista. */
  function desenharOpcoes() {
    const aVista = usaveis.slice(0, AGENTES_A_VISTA);
    const escolhidoDoSeletor = usaveis.slice(AGENTES_A_VISTA).find((a) => a.id === escolhido);
    if (escolhidoDoSeletor) aVista[AGENTES_A_VISTA - 1] = escolhidoDoSeletor;
    const noSeletor = usaveis.filter((a) => !aVista.includes(a));

    const seletor = noSeletor.length
      ? h("select", {
        class: "pergunta-outros", "aria-label": "Outros agentes",
        onchange: (e) => {
          if (!e.target.value) return;
          escolher(e.target.value);
          desenharOpcoes();
          opcoes.querySelector("input:checked")?.focus();
        },
      },
        h("option", { value: "" }, `Mais ${noSeletor.length} ${noSeletor.length === 1 ? "agente" : "agentes"}`),
        noSeletor.map((a) => h("option", { value: a.id }, a.nome)),
      )
      : null;
    opcoes.replaceChildren(...[...aVista.map(opcaoDeAgente), seletor].filter(Boolean));
  }

  function liberar(agentes) {
    usaveis = agentes;
    elemento.hidden = !usaveis.length;
    if (!usaveis.length) return;
    escolhido = usaveis.some((a) => a.id === escolhido) ? escolhido : usaveis[0].id;
    escolher(escolhido);
    desenharOpcoes();
  }
  return { elemento, liberar };
}
