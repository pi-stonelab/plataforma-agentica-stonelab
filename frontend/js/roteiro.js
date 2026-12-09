// O roteiro do agente viaja como texto numerado ("1. Peça o código.\n2. Consulte o cadastro.") e é assim que o back-end o guarda
// e o agente o lê. A tela de criação mostra um cartão por passo; estas funções convertem de um formato para o outro.

export const LIMITE_DO_ROTEIRO = 2000; // o mesmo de LIMITE_DAS_INSTRUCOES em agentes/criacao/proposta.py
export const LIMITE_DO_PASSO = 300;
export const MAXIMO_DE_PASSOS = 12;
export const PASSOS_RECOMENDADOS = { minimo: 3, maximo: 7 };

// "1." ou "1)" no começo da linha. Decimal como "10.5%" não conta: depois do ponto não pode vir outro dígito.
const NUMERO_NO_INICIO = /^\d+[.)](?!\d)\s*/;

/** "1. A\n2. B" vira ["A", "B"]. Linha sem número continua o passo de cima, e linha vazia some. */
export function passosDoRoteiro(roteiro) {
  const passos = [];
  for (const linha of String(roteiro ?? "").split("\n")) {
    const texto = linha.trim();
    if (!texto) continue;
    const semNumero = texto.replace(NUMERO_NO_INICIO, "");
    const numerada = semNumero !== texto;
    if (numerada || passos.length === 0) passos.push(semNumero.trim());
    else passos[passos.length - 1] += ` ${texto}`;
  }
  return passos;
}

/** ["A", "B"] vira "1. A\n2. B". Passo vazio fica de fora e a numeração segue sem buraco. */
export function roteiroDosPassos(passos) {
  return passos
    .map((passo) => passo.replace(/\s*\n\s*/g, " ").trim())
    .filter(Boolean)
    .map((passo, indice) => `${indice + 1}. ${passo}`)
    .join("\n");
}
