// Tema da interface: "auto" segue o sistema; "claro" e "escuro" ficam guardados neste navegador.
// O index.html aplica a escolha antes da primeira pintura (sem piscar); aqui ela é aplicada de novo e trocada.
const CHAVE = "stonelab.tema";
export const TEMAS = ["auto", "claro", "escuro"];

export function temaEscolhido() {
  try {
    const valor = localStorage.getItem(CHAVE);
    return TEMAS.includes(valor) ? valor : "auto";
  } catch {
    return "auto";
  }
}

export function aplicarTema(escolha = temaEscolhido()) {
  if (escolha === "auto") delete document.documentElement.dataset.tema;
  else document.documentElement.dataset.tema = escolha;
}

export function guardarTema(escolha) {
  try {
    localStorage.setItem(CHAVE, escolha);
  } catch {
    // sem armazenamento no navegador, a escolha vale só até recarregar
  }
  aplicarTema(escolha);
}
