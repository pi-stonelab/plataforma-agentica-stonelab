// Caixa de pergunta do Início: a pessoa escolhe o agente, escreve e já recebe a resposta.
// Não chama a API: abre #/chat/novo/<agenteId>?texto=...&enviar=1, e o chat cria a conversa e envia o texto.
import { h } from "../util.js";
import { icone } from "../icones.js";

const MAXIMO_DE_EXEMPLOS = 3;
const EXEMPLO_GERAL = "O que você consegue fazer por mim?";
// Só ferramentas cujo exemplo não depende de um código de lojista ou cliente, que muda entre o mock e o banco.
const EXEMPLOS_POR_FERRAMENTA = {
  calcular_multa_atraso: "Calcule a multa de uma fatura de R$ 1.250,00 com 15 dias de atraso",
  consultar_endereco_cep: "Qual o endereço do CEP 01310-100?",
};

const exemplosDoAgente = (agente) =>
  [EXEMPLO_GERAL, ...agente.ferramentas.map((f) => EXEMPLOS_POR_FERRAMENTA[f]).filter(Boolean)].slice(0, MAXIMO_DE_EXEMPLOS);

/**
 * Fica escondida até chegar a lista de agentes e se a pessoa não puder conversar com nenhum.
 * `liberar` recebe só os agentes que a pessoa pode executar, o da plataforma primeiro (é o que vem marcado).
 */
export function perguntaRapida(ir) {
  let usaveis = [];

  const campo = h("textarea", {
    class: "entrada pergunta-campo", id: "pergunta-inicio", rows: 3, maxlength: 2000,
    placeholder: "Escreva sua pergunta aqui…", "aria-label": "Sua pergunta",
    onkeydown: (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
    },
  });
  const escolha = h("select", { class: "pergunta-agente", "aria-label": "Agente que vai responder", onchange: () => mostrarExemplos() });
  const exemplos = h("div", { class: "sugestoes" });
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

  /** O objetivo do agente vai na dica do seletor; os exemplos mudam com as ferramentas dele. */
  function mostrarExemplos() {
    const agente = usaveis.find((a) => a.id === escolha.value);
    escolha.title = agente?.objetivo ?? "";
    exemplos.replaceChildren(...(agente ? exemplosDoAgente(agente) : []).map((texto) =>
      h("button", { class: "chip", type: "button", onclick: () => { campo.value = texto; campo.focus(); } }, texto),
    ));
  }

  function liberar(agentes) {
    usaveis = agentes;
    elemento.hidden = !usaveis.length;
    const anterior = escolha.value;
    escolha.replaceChildren(...usaveis.map((a) => h("option", { value: a.id }, a.nome)));
    if (usaveis.length) escolha.value = usaveis.some((a) => a.id === anterior) ? anterior : usaveis[0].id;
    mostrarExemplos();
  }
  return { elemento, liberar };
}
