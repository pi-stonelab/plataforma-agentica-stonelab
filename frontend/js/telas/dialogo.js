// Janela de diálogo acessível: o foco fica preso dentro dela, Esc fecha e o foco volta para quem a abriu.
import { h } from "../util.js";

const FOCAVEIS = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
let contador = 0;

/**
 * Abre o diálogo e devolve `{ fechar, caixa }`. `conteudo` é o que vai abaixo do título.
 * O elemento com `data-foco-inicial` recebe o foco ao abrir; sem ele, o foco vai para a própria caixa.
 */
export function abrirDialogo({ titulo, conteudo, aoFechar = () => {} }) {
  const origem = document.activeElement;
  const raiz = document.getElementById("app");
  const idTitulo = `dialogo-titulo-${++contador}`;
  const caixa = h("div", { class: "dialogo", role: "dialog", "aria-modal": "true", "aria-labelledby": idTitulo, tabindex: "-1" },
    h("h2", { id: idTitulo }, titulo),
    conteudo,
  );
  const fundo = h("div", {
    class: "dialogo-fundo",
    onmousedown: (evento) => { if (evento.target === fundo) fechar(); },
  }, caixa);

  function prenderFoco(evento) {
    const focaveis = [...caixa.querySelectorAll(FOCAVEIS)].filter((el) => !el.hidden && el.offsetParent !== null);
    if (!focaveis.length) return evento.preventDefault();
    const primeiro = focaveis[0];
    const ultimo = focaveis.at(-1);
    if (evento.shiftKey && (document.activeElement === primeiro || document.activeElement === caixa)) {
      evento.preventDefault();
      ultimo.focus();
    } else if (!evento.shiftKey && document.activeElement === ultimo) {
      evento.preventDefault();
      primeiro.focus();
    }
  }

  function aoTeclar(evento) {
    if (evento.key === "Escape") {
      evento.preventDefault();
      fechar();
    } else if (evento.key === "Tab") {
      prenderFoco(evento);
    }
  }

  let aberto = true;
  function fechar() {
    if (!aberto) return;
    aberto = false;
    document.removeEventListener("keydown", aoTeclar);
    fundo.remove();
    raiz.inert = false;
    origem?.focus?.();
    aoFechar();
  }

  document.addEventListener("keydown", aoTeclar);
  raiz.inert = true; // o resto da página não recebe foco nem leitor de tela enquanto o diálogo está aberto
  document.body.append(fundo);
  (caixa.querySelector("[data-foco-inicial]") ?? caixa).focus();
  return { fechar, caixa };
}
