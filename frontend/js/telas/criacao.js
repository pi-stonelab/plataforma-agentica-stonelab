// Criação guiada de agentes em quatro passos: descrever, revisar a proposta, testar e publicar.
// A plataforma devolve o agente pronto (nome, objetivo, roteiro em linguagem comum e ferramentas com o motivo de cada uma);
// a pessoa edita, testa de verdade e escolhe quem pode usar.
// Rotas: POST /rascunhos, GET /rascunhos/{id}, POST /rascunhos/{id}/respostas, POST /rascunhos/{id}/ajustes,
//        PATCH /rascunhos/{id}, POST /rascunhos/{id}/simulacao, POST /rascunhos/{id}/aprovar, GET /ferramentas.
import { api } from "../api.js";
import { h, formatar, ROTULOS } from "../util.js";
import { icone } from "../icones.js";
import { carregando, caixaErro, trajetoria, textoUso, vazio } from "./componentes.js";
import { usaAutomacoes } from "./automacoes.js";
import { passosDoRoteiro, roteiroDosPassos, LIMITE_DO_ROTEIRO, LIMITE_DO_PASSO, MAXIMO_DE_PASSOS, PASSOS_RECOMENDADOS } from "../roteiro.js";

const ETAPAS = ["Descrever", "Proposta", "Testar", "Publicar"];
const ETAPA_DA_VISAO = { descrever: 0, proposta: 1, testar: 2, publicar: 3, pronto: 4 };
// Editar um agente que já existe: sem a descrição, e o último passo é salvar a versão nova.
const ETAPAS_DA_EDICAO = ["Editar", "Testar", "Salvar"];
const ETAPA_NA_EDICAO = { proposta: 0, testar: 1, publicar: 2, pronto: 3 };
const QUEM_USA_NA_EDICAO = {
  privado: ["Só você", "O agente continua só seu. A versão nova vale na próxima conversa."],
  publico: ["Toda a Stone", "O agente continua aberto para os funcionários da Stone. A versão nova vale na próxima conversa de cada pessoa."],
  convidados: ["Convidados", "O agente continua aberto só para as pessoas convidadas. A versão nova vale na próxima conversa de cada uma."],
};
const FERRAMENTA_QUE_FALTA = "solicitar_ferramenta_ausente";

const EXEMPLOS = [
  "Antes de ligar para um lojista, preciso ver o cadastro dele e listar os chamados abertos, para não perguntar o que ele já informou.",
  "Todo dia recebo pedidos de lojistas perguntando quanto vão pagar de multa por uma fatura atrasada. Quero calcular multa e juros.",
  "Toda semana monto um resumo da receita e dos chamados para o time. Quero que o agente junte os números.",
];

/** Textarea que cresce com o texto, sem barra de rolagem dentro do cartão do passo. */
function ajustarAltura(campo) {
  campo.style.height = "auto";
  campo.style.height = `${campo.scrollHeight}px`;
}

const RISCO_EM_PALAVRAS = {
  baixo: "O agente só lê e calcula dados que o seu perfil já pode ver.",
  medio: "O agente mexe com dados pessoais ou sigilosos. CPF, cartão e dados bancários chegam mascarados ao modelo.",
  alto: "O agente tem ferramenta de escrita. Cada uso pede a sua confirmação antes de executar.",
};

// Admin, Auditor e Gestor de Acessos não usam ferramentas, então não criam agente (a API responde 403): a tela diz isso
// em vez de deixar a pessoa escrever uma descrição e só então receber o erro.
const podeCriarAgente = usaAutomacoes;

export function telaCriacao({ usuario, parametros, ir }) {
  if (!podeCriarAgente(usuario)) return telaSemPermissao();
  const estado = {
    rascunho: null, visao: "descrever", agente: null, visibilidade: "privado",
    teste: [], catalogo: null, catalogoAberto: false,
    gravandoRoteiro: null, // fila de envios do roteiro; o passo seguinte da tela espera por ela
    focarAjuste: false, // depois de um ajuste a tela se redesenha e o cursor volta para o campo da conversa
  };
  const etapas = h("ol", { class: "etapas", "aria-label": "Etapas da criação" });
  const principal = h("div", { style: { display: "flex", flexDirection: "column", gap: "16px", minWidth: 0 } });
  const lateral = h("aside", { style: { display: "flex", flexDirection: "column", gap: "16px" } });
  const faixaErro = h("div", { class: "erro-caixa", role: "alert", hidden: true });

  const textoDaCriacao = `Conte o problema em linguagem comum. A plataforma monta o agente, você revisa, testa e escolhe quem pode usar. Ele será da área ${ROTULOS.area[usuario.area]}.`;
  const titulo = h("h1", {}, "Criar agente");
  const subtitulo = h("p", { class: "sub" }, textoDaCriacao);
  const emEdicao = () => Boolean(estado.rascunho?.edicao_de);

  const elemento = h("div", { class: "conteudo" },
    h("header", { class: "cabecalho-tela" },
      h("div", {}, titulo, subtitulo),
    ),
    etapas,
    h("div", { class: "criacao" }, principal, lateral),
  );

  const mostrarErro = (err) => {
    faixaErro.textContent = err.message;
    faixaErro.hidden = false;
    faixaErro.scrollIntoView?.({ block: "nearest" });
  };
  const limparErro = () => { faixaErro.hidden = true; };

  function desenhar() {
    const edicao = emEdicao();
    titulo.textContent = edicao ? "Editar agente" : "Criar agente";
    subtitulo.textContent = edicao
      ? "Você mexe numa cópia de trabalho. O agente só muda quando você salva a nova versão, e a versão de hoje fica guardada no histórico."
      : textoDaCriacao;
    const atual = (edicao ? ETAPA_NA_EDICAO : ETAPA_DA_VISAO)[estado.visao];
    etapas.replaceChildren(...(edicao ? ETAPAS_DA_EDICAO : ETAPAS).map((nome, i) => {
      const feita = i < atual;
      const ehAtual = i === atual;
      return h("li", { class: `etapa ${feita ? "feita" : ""} ${ehAtual ? "atual" : ""}`, "aria-current": ehAtual ? "step" : null },
        h("span", { class: "num" }, feita ? icone("check") : String(i + 1)), nome);
    }));
    limparErro();
    const visoes = { descrever: visaoDescrever, proposta: visaoProposta, testar: visaoTestar, publicar: visaoPublicar, pronto: visaoPronto };
    principal.replaceChildren(visoes[estado.visao](), faixaErro);
    mostrarPainelLateral();
  }

  function mostrarPainelLateral() {
    const mostraPainel = estado.rascunho?.ficha && estado.visao !== "descrever" && estado.visao !== "pronto";
    lateral.replaceChildren(mostraPainel ? painelFicha(estado.rascunho.ficha, estado.rascunho.testado) : painelComoFunciona(emEdicao()));
  }

  function trocarRascunho(r, visao) {
    estado.rascunho = r;
    if (visao) estado.visao = visao;
    if (location.hash !== `#/criar/${r.id}`) history.replaceState(null, "", `#/criar/${r.id}`);
    desenhar();
  }

  /** Roda uma chamada que devolve o rascunho novo; erro vai para a faixa, sem perder o que a pessoa digitou. */
  async function salvar(chamada, visao) {
    try {
      limparErro();
      await estado.gravandoRoteiro; // o passo que a pessoa acabou de digitar chega ao servidor antes deste pedido
      trocarRascunho(await chamada(), visao);
      return true;
    } catch (err) {
      mostrarErro(err);
      return false;
    }
  }

  // ---------- 1. Descrever ----------
  function visaoDescrever() {
    const campo = h("textarea", { class: "entrada", id: "descricao", rows: 6, maxlength: 2000, placeholder: "Ex.: Todo dia preciso calcular a multa de faturas atrasadas e…" });
    const botao = h("button", { class: "botao primario", type: "submit" }, "Montar o agente", icone("brilho"));

    async function enviar(e) {
      e.preventDefault();
      botao.disabled = true;
      botao.textContent = "Montando…";
      const ok = await salvar(() => api.criarRascunho(campo.value), "proposta");
      if (!ok) {
        botao.disabled = false;
        botao.textContent = "Montar o agente";
      }
    }

    return h("form", { class: "cartao", onsubmit: enviar, style: { display: "flex", flexDirection: "column", gap: "14px" } },
      h("div", { class: "campo" },
        h("label", { for: "descricao" }, "Qual problema o agente deve resolver?"),
        h("p", { class: "texto-3" }, "Conte o que você faz hoje, quando isso acontece e quais dados usa. Não escreva CPF, e-mail nem telefone de ninguém. Para falar de um lojista, use o código dele (M00001)."),
        campo,
      ),
      h("div", {},
        h("p", { class: "texto-3", style: { marginBottom: "8px" } }, "Ou comece por um exemplo:"),
        h("div", { class: "sugestoes" }, EXEMPLOS.map((t) => h("button", { class: "chip", type: "button", onclick: () => { campo.value = t; campo.focus(); } }, `${t.slice(0, 64)}…`))),
      ),
      h("div", { class: "linha" }, h("span", { class: "espaco" }), botao),
    );
  }

  // ---------- 2. Proposta ----------
  function visaoProposta() {
    const r = estado.rascunho;
    const f = r.ficha;
    const aviso = r.mensagem && r.mensagem !== r.conversa?.at(-1)?.texto // a resposta de um ajuste já aparece na conversa
      ? h("div", { class: "cartao", style: { padding: "12px 16px" }, role: "status" }, h("div", { class: "linha" }, icone("brilho"), r.mensagem))
      : null;
    return h("div", { style: { display: "flex", flexDirection: "column", gap: "16px" } },
      emEdicao() ? blocoEdicao(r) : aviso,
      r.perguntas.length ? blocoPerguntas(r) : null,
      blocoAgente(f),
      blocoRoteiro(f),
      blocoFerramentas(f),
      f.removidas.length ? blocoRemovidas(f.removidas) : null,
      f.permissoes.avisos.length ? blocoAvisos(f) : null,
      blocoAjuste(),
      h("div", { class: "linha" },
        emEdicao()
          ? h("a", { class: "botao fantasma", href: "#/painel" }, icone("voltar"), "Cancelar a edição")
          : h("button", { class: "botao fantasma", type: "button", onclick: () => { estado.visao = "descrever"; desenhar(); } }, icone("voltar"), "Reescrever a descrição"),
        h("span", { class: "espaco" }),
        h("button", { class: "botao primario", type: "button", onclick: async () => { await estado.gravandoRoteiro; estado.visao = "testar"; desenhar(); } }, "Testar o agente", icone("play")),
      ),
    );
  }

  /** Faixa da edição: qual agente, quem é alcançado pela mudança e o que fazer antes de salvar. */
  function blocoEdicao(r) {
    const e = r.edicao_de;
    const [, quemUsa] = QUEM_USA_NA_EDICAO[e.visibilidade] ?? QUEM_USA_NA_EDICAO.privado;
    return h("section", { class: "cartao", style: { display: "flex", flexDirection: "column", gap: "8px" }, role: "status" },
      h("div", { class: "cartao-titulo", style: { marginBottom: 0 } }, h("h2", {}, `Editando ${e.nome}`), e.versao ? selo("info", `versão ${e.versao}`) : null),
      h("p", { class: "texto-2" }, e.visibilidade === "privado" ? quemUsa : `${quemUsa} Para salvar, teste o agente com as mudanças.`),
      e.automacoes_suas
        ? h("p", { class: "texto-2" }, `Você tem ${e.automacoes_suas} ${e.automacoes_suas === 1 ? "automação ativa com este agente: ela passa" : "automações ativas com este agente: elas passam"} a rodar o roteiro novo na próxima execução.`)
        : null,
    );
  }

  function blocoPerguntas(r) {
    const respostas = {};
    for (const p of r.perguntas) respostas[p.id] = r.respostas?.[p.id] ?? p.sugestao ?? (p.multipla ? [] : null);
    const botao = h("button", { class: "botao primario", type: "submit" }, "Atualizar a proposta");

    const grupos = r.perguntas.map((p) => {
      const grupo = h("div", { class: "sugestoes", role: "group", "aria-labelledby": `p-${p.id}` });
      const desenharOpcoes = () => grupo.replaceChildren(...p.opcoes.map((o) => {
        const marcado = p.multipla ? respostas[p.id].includes(o.valor) : respostas[p.id] === o.valor;
        return h("button", {
          class: "chip", type: "button", "aria-pressed": String(marcado),
          onclick: () => {
            respostas[p.id] = p.multipla
              ? (marcado ? respostas[p.id].filter((v) => v !== o.valor) : [...respostas[p.id], o.valor])
              : o.valor;
            desenharOpcoes();
          },
        }, marcado ? "✓ " : "", o.rotulo);
      }));
      desenharOpcoes();
      return h("div", { class: "pergunta-guiada" },
        h("h3", { id: `p-${p.id}` }, p.texto, p.multipla ? h("span", { class: "texto-3" }, " (pode marcar várias)") : null),
        grupo,
      );
    });

    const enviar = async (e) => {
      e.preventDefault();
      const vazia = r.perguntas.find((p) => (p.multipla ? !respostas[p.id].length : respostas[p.id] === null));
      if (vazia) return mostrarErro(new Error("Escolha uma opção em cada pergunta."));
      botao.disabled = true;
      if (!(await salvar(() => api.responderRascunho(r.id, respostas)))) botao.disabled = false;
    };

    return h("form", { class: "cartao", onsubmit: enviar },
      h("div", { class: "cartao-titulo" }, h("h2", {}, r.perguntas.length > 1 ? "Algumas perguntas rápidas" : "Uma pergunta rápida")),
      grupos,
      h("div", { class: "linha", style: { marginTop: "12px" } }, h("span", { class: "espaco" }), botao),
    );
  }

  function blocoAgente(f) {
    const nome = h("input", { class: "entrada", id: "nome-agente", value: f.nome, maxlength: 80 });
    const objetivo = h("textarea", { class: "entrada", id: "objetivo-agente", rows: 2, maxlength: 300 }, f.objetivo);
    const gravar = () => {
      if (nome.value === f.nome && objetivo.value === f.objetivo) return;
      salvar(() => api.editarFicha(estado.rascunho.id, { nome: nome.value, objetivo: objetivo.value }));
    };
    nome.addEventListener("change", gravar);
    objetivo.addEventListener("change", gravar);
    return h("section", { class: "cartao", style: { display: "flex", flexDirection: "column", gap: "14px" } },
      h("div", { class: "cartao-titulo", style: { marginBottom: 0 } }, h("h2", {}, "O agente"), h("span", { class: "dica" }, "Edite à vontade")),
      h("div", { class: "campo" }, h("label", { for: "nome-agente" }, "Nome"), nome),
      h("div", { class: "campo" }, h("label", { for: "objetivo-agente" }, "Objetivo"), objetivo),
    );
  }

  /**
   * O roteiro como cartões ligados por uma linha, do pedido até a resposta. Cada passo se edita no lugar, sobe, desce ou some;
   * Enter abre o próximo e Backspace num passo vazio o apaga. Por baixo segue o texto numerado que o back-end guarda.
   * Os passos ficam na tela e só o texto vai ao servidor, sem redesenhar a página: redesenhar no meio da digitação
   * tiraria o foco de quem está escrevendo o passo seguinte.
   */
  function blocoRoteiro(f) {
    let passos = passosDoRoteiro(f.instrucoes);
    if (!passos.length) passos = [""];
    let ultimoSalvo = roteiroDosPassos(passos);
    let anterior = null; // os passos antes da última mudança de estrutura, para o "Desfazer"
    let fila = Promise.resolve();

    const lista = h("ol", { style: { listStyle: "none", margin: 0, padding: 0 } });
    const contagem = h("span", { class: "dica", role: "status" });
    const botaoMais = h("button", { class: "botao pequeno", type: "button", onclick: () => inserirApos(passos.length - 1) }, icone("mais"), "Adicionar passo");
    const botaoDesfazer = h("button", { class: "botao fantasma pequeno", type: "button", onclick: () => desfazer() }, "Desfazer");

    const tamanhoDoRoteiro = () => roteiroDosPassos(passos).length;
    const podeAcrescentar = () => passos.length < MAXIMO_DE_PASSOS && tamanhoDoRoteiro() < LIMITE_DO_ROTEIRO - 40;

    const enviar = async () => {
      const roteiro = roteiroDosPassos(passos);
      if (!roteiro || roteiro === ultimoSalvo) return;
      if (roteiro.length > LIMITE_DO_ROTEIRO) return mostrarErro(new Error("O roteiro passou de 2.000 caracteres. Encurte algum passo."));
      try {
        limparErro();
        estado.rascunho = await api.editarFicha(estado.rascunho.id, { instrucoes: roteiro });
        ultimoSalvo = roteiro;
        mostrarPainelLateral();
      } catch (err) {
        mostrarErro(err);
      }
    };
    // Um envio por vez, na ordem em que a pessoa mexeu; `Testar o agente` espera esta fila acabar.
    const gravar = () => {
      fila = fila.then(enviar);
      estado.gravandoRoteiro = fila;
    };

    const mudar = (novos, foco) => {
      anterior = passos;
      passos = novos;
      desenharPassos(foco);
      gravar();
    };
    const mover = (i, sentido) => {
      const novos = [...passos];
      [novos[i], novos[i + sentido]] = [novos[i + sentido], novos[i]];
      mudar(novos, { indice: i + sentido, acao: sentido < 0 ? "subir" : "descer" });
    };
    const apagar = (i) => mudar(passos.filter((_, k) => k !== i), { indice: Math.max(0, i - 1), acao: "texto" });
    const inserirApos = (i) => {
      passos = [...passos.slice(0, i + 1), "", ...passos.slice(i + 1)];
      desenharPassos({ indice: i + 1, acao: "texto" });
      gravar(); // o passo digitado antes de apertar Enter não dispara `change` quando o campo some da tela
    };
    const desfazer = () => {
      passos = anterior;
      anterior = null;
      desenharPassos();
      gravar();
    };

    const atualizarRodape = () => {
      const tamanho = tamanhoDoRoteiro();
      const quantos = passos.filter((p) => p.trim()).length;
      const { minimo, maximo } = PASSOS_RECOMENDADOS;
      let texto = `${quantos} ${quantos === 1 ? "passo" : "passos"}`;
      if (quantos < minimo || quantos > maximo) texto += ` (o ideal é de ${minimo} a ${maximo})`;
      if (tamanho > LIMITE_DO_ROTEIRO) texto += ` · ${tamanho - LIMITE_DO_ROTEIRO} caracteres a mais que o limite`;
      else if (tamanho > LIMITE_DO_ROTEIRO - 300) texto += ` · ${LIMITE_DO_ROTEIRO - tamanho} caracteres restantes`;
      contagem.textContent = texto;
      contagem.style.color = tamanho > LIMITE_DO_ROTEIRO ? "var(--erro)" : "";
      botaoMais.disabled = !podeAcrescentar();
      botaoDesfazer.style.display = anterior ? "" : "none";
    };

    const no = (conteudo, numerado = false) => h("span", {
      "aria-hidden": "true",
      style: {
        width: "26px", height: "26px", flex: "none", borderRadius: "50%", display: "grid", placeItems: "center",
        fontSize: "0.8rem", fontWeight: 700, color: "var(--verde-700)", border: "1.5px solid var(--borda-forte)",
        background: numerado ? "var(--verde-100)" : "var(--superficie)",
      },
    }, conteudo);

    const linhaDoFluxo = (noDoTrilho, conteudo, { indice = null, ultima = false } = {}) => h("li", { style: { display: "flex", gap: "12px" }, dataset: indice === null ? null : { passo: indice } },
      h("div", { style: { display: "flex", flexDirection: "column", alignItems: "center" } },
        noDoTrilho,
        ultima ? null : h("div", { style: { flex: "1", width: "2px", minHeight: "10px", background: "var(--borda-forte)" } }),
      ),
      h("div", { style: { flex: "1", minWidth: 0, paddingBottom: ultima ? 0 : "10px" } }, conteudo),
    );

    const pontaDoFluxo = (texto) => h("span", { class: "texto-3", style: { display: "flex", alignItems: "center", minHeight: "26px" } }, texto);

    const botaoDoPasso = (i, acao, rotulo, nomeIcone, aoClicar, { desligado = false, girado = false, perigo = false } = {}) => {
      const figura = icone(nomeIcone);
      if (girado) figura.style.transform = "rotate(180deg)";
      return h("button", {
        class: `botao fantasma pequeno${perigo ? " perigo" : ""}`, type: "button", title: rotulo, "aria-label": `${rotulo} (passo ${i + 1})`,
        disabled: desligado, dataset: { acao }, onclick: aoClicar,
      }, figura);
    };

    const cartaoDoPasso = (texto, i) => {
      const campo = h("textarea", {
        class: "entrada", rows: 1, maxlength: LIMITE_DO_PASSO, "aria-label": `Passo ${i + 1}`, placeholder: "Escreva o que o agente faz neste passo",
        dataset: { acao: "texto" }, style: { flex: "1 1 220px", minWidth: 0, minHeight: "0", resize: "none", overflow: "hidden", lineHeight: "1.45" }, // minHeight: o estilo geral de textarea.entrada fixa 96px
      }, texto);
      campo.addEventListener("input", () => {
        passos[i] = campo.value.replace(/\s*\n\s*/g, " ");
        anterior = null; // digitar depois de uma mudança encerra o "Desfazer", que não conhece o texto novo
        ajustarAltura(campo);
        atualizarRodape();
      });
      campo.addEventListener("change", gravar);
      campo.addEventListener("keydown", (e) => {
        if (e.isComposing) return;
        if (e.key === "Enter") {
          e.preventDefault();
          if (podeAcrescentar()) inserirApos(i);
        } else if (e.key === "Backspace" && campo.value === "" && passos.length > 1) {
          e.preventDefault();
          apagar(i);
        }
      });
      return h("div", { style: { display: "flex", flexWrap: "wrap", alignItems: "flex-start", gap: "6px", padding: "8px", background: "var(--superficie)", border: "1px solid var(--borda)", borderRadius: "var(--raio-p)" } },
        campo,
        h("div", { style: { display: "flex", gap: "2px" } },
          botaoDoPasso(i, "subir", "Subir o passo", "baixo", () => mover(i, -1), { desligado: i === 0, girado: true }),
          botaoDoPasso(i, "descer", "Descer o passo", "baixo", () => mover(i, 1), { desligado: i === passos.length - 1 }),
          botaoDoPasso(i, "apagar", "Apagar o passo", "lixo", () => apagar(i), { desligado: passos.length === 1, perigo: true }),
        ),
      );
    };

    function desenharPassos(foco = null) {
      lista.replaceChildren(
        linhaDoFluxo(no(icone("chat")), pontaDoFluxo("A pessoa faz o pedido")),
        ...passos.map((texto, i) => linhaDoFluxo(no(String(i + 1), true), cartaoDoPasso(texto, i), { indice: i })),
        linhaDoFluxo(no(icone("check")), pontaDoFluxo("O agente responde"), { ultima: true }),
      );
      if (foco) {
        const doPasso = `[data-passo="${foco.indice}"]`;
        (lista.querySelector(`${doPasso} [data-acao="${foco.acao}"]:not(:disabled)`) ?? lista.querySelector(`${doPasso} [data-acao="texto"]`))?.focus();
      }
      requestAnimationFrame(() => lista.querySelectorAll("textarea").forEach(ajustarAltura));
      atualizarRodape();
    }

    desenharPassos();
    return h("section", { class: "cartao", style: { display: "flex", flexDirection: "column", gap: "10px" } },
      h("div", { class: "cartao-titulo", style: { marginBottom: 0 } }, h("h2", {}, "Como ele vai trabalhar"), h("span", { class: "dica" }, "Edite, reordene, acrescente")),
      h("p", { class: "texto-2" }, "É o passo a passo que o agente segue, em linguagem comum. Mude o texto, use as setas para reordenar, apague o que não precisa e acrescente o que faltar. Ele não dá acesso a nada: o que o agente pode ver e fazer depende sempre de quem o usa."),
      lista,
      h("div", { class: "linha", style: { alignItems: "center", gap: "10px" } }, botaoMais, botaoDesfazer, h("span", { class: "espaco" }), contagem),
      h("p", { class: "texto-3", style: { margin: 0 } }, "Dica: Enter cria o próximo passo, e Backspace num passo vazio o apaga."),
    );
  }

  function blocoFerramentas(f) {
    const remover = (nome) => salvar(() => api.editarFicha(estado.rascunho.id, { ferramentas: f.ferramentas.map((x) => x.nome).filter((x) => x !== nome) }));
    const abrir = () => { estado.catalogoAberto = true; desenhar(); };
    const catalogo = estado.catalogoAberto ? seletorFerramentas() : null;
    return h("section", { class: "cartao" },
      h("div", { class: "cartao-titulo" },
        h("h2", {}, "O que ele usa"),
        h("button", { class: "botao pequeno", type: "button", onclick: abrir }, icone("mais"), "Escolher ferramentas"),
      ),
      h("div", {}, f.ferramentas.map((ferr) => itemFerramenta(ferr, ferr.nome === FERRAMENTA_QUE_FALTA ? null : () => remover(ferr.nome)))),
      catalogo,
    );
  }

  function blocoRemovidas(removidas) {
    return h("section", { class: "cartao" },
      h("div", { class: "cartao-titulo" }, h("h2", {}, "Ficou de fora"), selo("aviso", "Seu cargo não usa")),
      h("p", { class: "texto-2", style: { marginBottom: "6px" } }, "Combinam com o que você descreveu, mas a plataforma tirou da proposta para o agente não prometer o que não entrega."),
      h("ul", { style: { margin: 0, paddingLeft: "20px", display: "flex", flexDirection: "column", gap: "6px" } },
        removidas.map((x) => h("li", {}, h("span", { class: "nome", style: { fontFamily: "var(--mono)", fontWeight: 600 } }, x.nome), `: ${x.motivo}`)),
      ),
    );
  }

  function blocoAvisos(f) {
    return h("section", { class: "cartao" },
      h("div", { class: "cartao-titulo" }, h("h2", {}, "Para ficar atento"), selo(f.permissoes.ok ? "ok" : "erro", f.permissoes.ok ? "Tudo liberado" : "Há bloqueios")),
      h("ul", { class: "avisos" }, f.permissoes.avisos.map((a) => h("li", { class: a.nivel }, icone(a.nivel === "erro" ? "erro" : a.nivel === "aviso" ? "alerta" : "info"), a.texto))),
    );
  }

  /** A conversa sobre a proposta: a pessoa pede, a plataforma muda a ficha e responde (ou pergunta, se o pedido for vago). */
  function blocoAjuste() {
    const balao = (autor, texto) => h("div", {
      style: {
        alignSelf: autor === "pessoa" ? "flex-end" : "flex-start", maxWidth: "85%", padding: "8px 12px", whiteSpace: "pre-wrap",
        overflowWrap: "anywhere", borderRadius: "var(--raio)", border: "1px solid var(--borda)",
        background: autor === "pessoa" ? "var(--verde-100)" : "var(--superficie-2)",
      },
    }, texto);
    const conversa = estado.rascunho.conversa ?? [];
    const fio = h("div", {
      role: "log", "aria-live": "polite", "aria-label": "Conversa sobre o agente",
      style: { display: conversa.length ? "flex" : "none", flexDirection: "column", gap: "8px", maxHeight: "260px", overflowY: "auto", marginBottom: "10px" },
    }, conversa.map((m) => balao(m.autor, m.texto)));
    const campo = h("textarea", {
      class: "entrada", id: "campo-ajuste", rows: 2, maxlength: 500, "aria-label": "Conversar sobre o agente",
      placeholder: 'Ex.: "ficou comprido" ou "tire a consulta de transações"',
      style: { minHeight: "0", maxHeight: "140px", resize: "none" },
    });
    const botao = h("button", { class: "botao", type: "submit" }, "Enviar");
    const pedir = async (e) => {
      e.preventDefault();
      const texto = campo.value.trim();
      if (!texto || botao.disabled) return;
      const enviadas = [balao("pessoa", texto), balao("plataforma", "Pensando…")];
      fio.style.display = "flex";
      fio.append(...enviadas);
      fio.scrollTop = fio.scrollHeight;
      botao.disabled = true;
      campo.disabled = true;
      estado.focarAjuste = true;
      if (await salvar(() => api.ajustarRascunho(estado.rascunho.id, texto))) return; // a tela se redesenha com a conversa nova
      enviadas.forEach((no) => no.remove());
      fio.style.display = fio.children.length ? "flex" : "none";
      botao.disabled = false;
      campo.disabled = false;
      estado.focarAjuste = false;
    };
    campo.addEventListener("input", () => ajustarAltura(campo));
    campo.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); formulario.requestSubmit(); }
    });
    const comeco = (frase) => { campo.value = frase; ajustarAltura(campo); campo.focus(); };
    const formulario = h("form", { class: "cartao", onsubmit: pedir },
      h("div", { class: "cartao-titulo" }, h("h2", {}, "Ajustar conversando")),
      h("p", { class: "texto-2", style: { marginBottom: "10px" } }, "Diga o que mudar do jeito que falaria com um colega. Se o pedido ficar vago, a plataforma pergunta o que você quer."),
      fio,
      h("div", { class: "linha", style: { flexWrap: "nowrap", alignItems: "flex-end" } }, campo, botao),
      h("div", { class: "sugestoes", style: { marginTop: "10px" } },
        ["Deixe o roteiro mais curto", "Fale de um jeito mais simples", "Sempre peça o código do lojista"].map((frase) =>
          h("button", { class: "chip", type: "button", onclick: () => comeco(frase) }, frase))),
    );
    if (estado.focarAjuste) {
      estado.focarAjuste = false;
      requestAnimationFrame(() => { fio.scrollTop = fio.scrollHeight; campo.focus(); });
    }
    return formulario;
  }

  function seletorFerramentas() {
    const caixa = h("div", { class: "cartao", style: { marginTop: "12px", boxShadow: "none", background: "var(--superficie-2)" } }, carregando("Carregando catálogo…"));
    const filtro = { area: "todas", soAtivas: true };
    const desenharCatalogo = () => {
      const r = estado.rascunho;
      const escolhidas = new Set(r.ficha.ferramentas.map((f) => f.nome));
      const areas = [...new Set(estado.catalogo.map((f) => f.area))];
      const visiveis = estado.catalogo.filter((f) =>
        f.nome !== FERRAMENTA_QUE_FALTA && (filtro.area === "todas" || f.area === filtro.area) && (!filtro.soAtivas || f.status === "ativa"));
      caixa.replaceChildren(
        h("div", { class: "cartao-titulo" },
          h("h3", {}, "Catálogo de ferramentas"),
          h("button", { class: "botao fantasma pequeno", type: "button", onclick: () => { estado.catalogoAberto = false; desenhar(); } }, "Fechar"),
        ),
        h("div", { class: "catalogo-filtro" },
          h("select", { class: "entrada", "aria-label": "Área", style: { width: "auto", padding: "6px 10px" }, onchange: (e) => { filtro.area = e.target.value; desenharCatalogo(); } },
            h("option", { value: "todas" }, "Todas as áreas"),
            areas.map((a) => h("option", { value: a, selected: filtro.area === a }, ROTULOS.areaFerramenta[a] ?? a)),
          ),
          h("label", { class: "linha", style: { gap: "6px" } },
            h("input", { type: "checkbox", checked: filtro.soAtivas, onchange: (e) => { filtro.soAtivas = e.target.checked; desenharCatalogo(); } }),
            "Só as ativas",
          ),
          h("span", { class: "texto-3" }, `${visiveis.length} de ${estado.catalogo.length}`),
        ),
        h("div", { class: "catalogo" }, visiveis.map((f) => h("label", { class: "ferramenta-item", style: { cursor: f.liberada ? "pointer" : "not-allowed" } },
          h("input", {
            type: "checkbox", checked: escolhidas.has(f.nome), disabled: !f.liberada, "aria-label": f.nome,
            onchange: (e) => {
              const nomes = [...escolhidas];
              salvar(() => api.editarFicha(r.id, { ferramentas: e.target.checked ? [...nomes, f.nome] : nomes.filter((n) => n !== f.nome) }));
            },
          }),
          h("div", { style: { flex: 1, minWidth: 0 } },
            h("div", { class: "linha", style: { gap: "6px" } }, h("span", { class: "nome" }, f.nome), h("span", { class: "selo" }, ROTULOS.acesso[f.acesso] ?? f.acesso), seloStatusFerramenta(f)),
            h("div", { class: "desc" }, f.liberada ? f.descricao : `${f.descricao} (${f.motivo})`),
          ),
        ))),
      );
    };
    if (estado.catalogo) desenharCatalogo();
    else {
      api.ferramentas()
        .then((lista) => { estado.catalogo = lista; desenharCatalogo(); })
        .catch((err) => caixa.replaceChildren(caixaErro(err)));
    }
    return caixa;
  }

  // ---------- 3. Testar ----------
  function visaoTestar() {
    const r = estado.rascunho;
    const campo = h("input", { class: "entrada", placeholder: "Ex.: Veja o cadastro do lojista M00001", "aria-label": "Pedido de exemplo", maxlength: 2000 });
    const conversa = h("div", { style: { display: "flex", flexDirection: "column", gap: "14px" }, "aria-live": "polite" });
    const botao = h("button", { class: "botao primario", type: "submit" }, icone("play"), "Enviar");
    const nomes = r.ficha.ferramentas.map((f) => f.nome);
    const sugestoes = [
      nomes.includes("consultar_cliente") && "Veja o cadastro do lojista M00001",
      nomes.includes("calcular_multa_atraso") && "Calcule a multa de R$ 800,00 com 10 dias de atraso",
      nomes.includes("consultar_transacoes_cliente") && "Mostre as últimas transações do lojista M00002",
    ].filter(Boolean);

    const desenharConversa = () => conversa.replaceChildren(...estado.teste.map((t) => h("div", { style: { display: "flex", flexDirection: "column", gap: "10px" } },
      h("div", { class: "mensagem usuario" }, h("div", { class: "corpo" }, h("div", { class: "balao" }, t.pergunta))),
      h("div", { class: "mensagem agente", style: { maxWidth: "none" } },
        h("div", { class: "avatar", "aria-hidden": "true" }, icone("robo")),
        h("div", { class: "corpo" },
          h("span", { class: "etiqueta-tipo" }, icone("escudo"), "Teste: nada foi alterado de verdade"),
          h("div", { class: "balao" }, t.resposta),
          trajetoria(t.trajetoria, { aberta: false }),
          h("div", { class: "meta" }, textoUso(t.uso)),
        ),
      ),
    )));
    desenharConversa();

    async function rodar(e) {
      e.preventDefault();
      const pergunta = campo.value.trim();
      if (!pergunta) return;
      botao.disabled = true;
      limparErro();
      const espera = carregando("O agente está trabalhando…");
      conversa.append(espera);
      try {
        const s = await api.simularRascunho(r.id, pergunta);
        estado.teste.push({ pergunta, resposta: s.resposta, trajetoria: s.trajetoria, uso: s.uso });
        estado.rascunho = { ...estado.rascunho, testado: true };
        campo.value = "";
        desenhar();
        return;
      } catch (err) {
        espera.remove();
        mostrarErro(err);
      }
      botao.disabled = false;
    }

    return h("div", { style: { display: "flex", flexDirection: "column", gap: "16px" } },
      h("section", { class: "cartao", style: { display: "flex", flexDirection: "column", gap: "12px" } },
        h("div", { class: "cartao-titulo", style: { marginBottom: 0 } }, h("h2", {}, emEdicao() ? "Converse com a versão nova" : "Converse com o rascunho"), r.testado ? selo("ok", "Testado") : selo("aviso", "Ainda não testado")),
        h("p", { class: "texto-2" }, "O agente roda de verdade, com o roteiro e as ferramentas desta proposta e as suas permissões. Só leitura e cálculo: ferramentas de escrita não executam no teste. Mudou a proposta? Teste de novo."),
        conversa,
        sugestoes.length ? h("div", { class: "sugestoes" }, sugestoes.map((t) => h("button", { class: "chip", type: "button", onclick: () => { campo.value = t; campo.focus(); } }, t))) : null,
        h("form", { class: "linha", style: { flexWrap: "nowrap" }, onsubmit: rodar }, campo, botao),
      ),
      h("div", { class: "linha" },
        h("button", { class: "botao fantasma", type: "button", onclick: () => { estado.visao = "proposta"; desenhar(); } }, icone("voltar"), emEdicao() ? "Voltar à edição" : "Voltar à proposta"),
        h("span", { class: "espaco" }),
        h("button", { class: "botao primario", type: "button", onclick: () => { estado.visao = "publicar"; desenhar(); } }, emEdicao() ? "Continuar para salvar" : "Continuar para publicar"),
      ),
    );
  }

  // ---------- 4. Publicar ----------
  function visaoPublicar() {
    if (emEdicao()) return visaoSalvar();
    const r = estado.rascunho;
    const f = r.ficha;
    const botao = h("button", { class: "botao destaque", type: "button", disabled: !f.permissoes.ok }, icone("check"), "Criar agente");
    if (!r.testado && estado.visibilidade === "publico") estado.visibilidade = "privado";

    const opcao = (valor, titulo, texto, desabilitada, aviso) => h("label", { class: "ferramenta-item", style: { cursor: desabilitada ? "not-allowed" : "pointer", opacity: desabilitada ? 0.7 : 1 } },
      h("input", {
        type: "radio", name: "visibilidade", value: valor, checked: estado.visibilidade === valor, disabled: desabilitada,
        style: { width: "18px", height: "18px", marginTop: "2px", accentColor: "var(--verde-600)" },
        onchange: () => { estado.visibilidade = valor; desenhar(); },
      }),
      h("div", { style: { flex: 1 } }, h("div", { class: "nome", style: { fontFamily: "inherit" } }, titulo), h("div", { class: "desc" }, texto), aviso ? h("div", { class: "texto-3" }, aviso) : null),
    );

    const usos = h("input", { class: "entrada", id: "usos-mes", type: "number", min: 1, max: 1000, value: f.usos_mes_estimados, style: { width: "110px" } });
    usos.addEventListener("change", () => salvar(() => api.editarFicha(r.id, { usos_mes_estimados: Number(usos.value) })));

    botao.addEventListener("click", async () => {
      botao.disabled = true;
      try {
        limparErro();
        estado.agente = await api.aprovarRascunho(r.id, estado.visibilidade);
        estado.visao = "pronto";
        desenhar();
      } catch (err) {
        mostrarErro(err);
        botao.disabled = !f.permissoes.ok;
      }
    });

    return h("div", { style: { display: "flex", flexDirection: "column", gap: "16px" } },
      h("section", { class: "cartao" },
        h("div", { class: "cartao-titulo" }, h("h2", {}, "Quem pode usar")),
        opcao("privado", "Só eu", "O agente aparece só para você. Dá para abrir depois.", false, null),
        opcao("publico", "Todos os funcionários da Stone", "Qualquer pessoa das duas áreas passa a ver e usar o agente.", !r.testado, r.testado ? null : "Teste o agente ao menos uma vez para liberar esta opção."),
        h("p", { class: "texto-3", style: { marginTop: "8px" } }, "Quem usa o agente roda com as próprias permissões: ele nunca dá acesso a algo que a pessoa não tenha."),
      ),
      h("section", { class: "cartao", style: { display: "flex", flexDirection: "column", gap: "10px" } },
        h("div", { class: "cartao-titulo", style: { marginBottom: 0 } }, h("h2", {}, "O que isso significa"), selo(f.risco === "alto" ? "erro" : f.risco === "medio" ? "aviso" : "ok", ROTULOS.risco[f.risco] ?? f.risco)),
        h("p", { class: "texto-2" }, RISCO_EM_PALAVRAS[f.risco]),
        h("div", { class: "linha", style: { gap: "8px" } },
          h("label", { for: "usos-mes", class: "texto-2" }, "Quantas vezes por mês, mais ou menos, vão usá-lo?"), usos),
        h("p", { class: "texto-2" }, `Custo estimado de ${formatar.moeda(f.custo_estimado_mes)} por mês (preço simulado) e cerca de ${f.economia_horas_mes} h de trabalho poupadas. São contas ilustrativas.`),
      ),
      f.permissoes.ok ? null : h("div", { class: "erro-caixa" }, "A proposta tem ferramentas que o seu cargo não usa. Volte e remova-as."),
      h("div", { class: "linha" },
        h("button", { class: "botao fantasma", type: "button", onclick: () => { estado.visao = "testar"; desenhar(); } }, icone("voltar"), "Voltar ao teste"),
        h("span", { class: "espaco" }),
        botao,
      ),
    );
  }

  // ---------- 3. Salvar (edição de um agente que já existe) ----------
  function visaoSalvar() {
    const r = estado.rascunho;
    const f = r.ficha;
    const e = r.edicao_de;
    const [rotuloQuemUsa, textoQuemUsa] = QUEM_USA_NA_EDICAO[e.visibilidade] ?? QUEM_USA_NA_EDICAO.privado;
    const faltaTeste = e.visibilidade !== "privado" && !r.testado;
    const bloqueado = !f.permissoes.ok || faltaTeste || e.mudancas.length === 0;
    const botao = h("button", { class: "botao destaque", type: "button", disabled: bloqueado }, icone("check"), "Salvar nova versão");
    botao.addEventListener("click", async () => {
      botao.disabled = true;
      try {
        limparErro();
        await estado.gravandoRoteiro;
        estado.agente = await api.salvarEdicao(r.id);
        estado.visao = "pronto";
        desenhar();
      } catch (err) {
        mostrarErro(err);
        botao.disabled = bloqueado;
      }
    });
    // Nome de ferramenta (listar_tickets_cliente) fica como está; as outras frases começam com maiúscula.
    const comMaiuscula = (texto) => (/^[a-z0-9]+(_[a-z0-9]+)+\s/.test(texto) ? texto : texto.charAt(0).toUpperCase() + texto.slice(1));

    return h("div", { style: { display: "flex", flexDirection: "column", gap: "16px" } },
      h("section", { class: "cartao", style: { display: "flex", flexDirection: "column", gap: "10px" } },
        h("div", { class: "cartao-titulo", style: { marginBottom: 0 } }, h("h2", {}, "O que muda ao salvar"), selo("info", `versão ${e.versao + 1}`)),
        e.mudancas.length
          ? h("ul", { class: "texto-2", style: { paddingLeft: "18px", margin: 0 } }, e.mudancas.map((m) => h("li", {}, comMaiuscula(m))))
          : h("p", { class: "texto-2" }, "Nada mudou ainda. Volte à edição e altere o nome, o roteiro ou as ferramentas."),
        h("p", { class: "texto-3" }, "A versão de hoje fica guardada no histórico do agente."),
      ),
      h("section", { class: "cartao", style: { display: "flex", flexDirection: "column", gap: "10px" } },
        h("div", { class: "cartao-titulo", style: { marginBottom: 0 } }, h("h2", {}, "Quem usa a versão nova"), selo(e.visibilidade === "privado" ? "ok" : "info", rotuloQuemUsa)),
        h("p", { class: "texto-2" }, textoQuemUsa),
        e.automacoes_suas
          ? h("p", { class: "texto-2" }, `${e.automacoes_suas === 1 ? "Sua automação ativa com este agente passa" : `Suas ${e.automacoes_suas} automações ativas com este agente passam`} a rodar o roteiro novo na próxima execução.`)
          : null,
        h("p", { class: "texto-2" }, RISCO_EM_PALAVRAS[f.risco]),
      ),
      faltaTeste
        ? h("div", { class: "cartao", style: { padding: "12px 16px" }, role: "status" }, h("div", { class: "linha" }, icone("alerta"), "O agente está aberto para outras pessoas. Teste-o com as mudanças para poder salvar."))
        : null,
      f.permissoes.ok ? null : h("div", { class: "erro-caixa" }, "A edição tem ferramentas que o seu cargo não usa. Volte e remova-as."),
      h("div", { class: "linha" },
        h("button", { class: "botao fantasma", type: "button", onclick: () => { estado.visao = "testar"; desenhar(); } }, icone("voltar"), "Voltar ao teste"),
        h("span", { class: "espaco" }),
        botao,
      ),
    );
  }

  function visaoPronto() {
    const a = estado.agente;
    if (emEdicao()) return visaoEdicaoSalva(a);
    return h("section", { class: "cartao vazio" },
      h("div", { class: "agente-icone", style: { width: "56px", height: "56px" } }, icone("check")),
      h("h2", {}, a ? `${a.nome} foi criado` : "Este rascunho já virou um agente"),
      h("p", {}, estado.visibilidade === "publico" ? "Ele já está aberto para os funcionários da Stone." : "Ele já aparece no seu Painel, só para você."),
      h("div", { class: "linha", style: { justifyContent: "center" } },
        a ? h("button", { class: "botao primario", type: "button", onclick: () => ir(`chat/novo/${a.id}`) }, "Conversar agora") : null,
        h("a", { class: "botao", href: "#/automacoes/nova" }, "Agendar uma rotina"),
        h("a", { class: "botao", href: "#/painel" }, "Ver no painel"),
        h("button", { class: "botao fantasma", type: "button", onclick: () => {
          history.replaceState(null, "", "#/criar");
          Object.assign(estado, { rascunho: null, agente: null, visibilidade: "privado", teste: [], visao: "descrever" });
          desenhar();
        } }, "Criar outro"),
      ),
    );
  }

  function visaoEdicaoSalva(a) {
    const versao = estado.rascunho.edicao_de.versao + 1;
    return h("section", { class: "cartao vazio" },
      h("div", { class: "agente-icone", style: { width: "56px", height: "56px" } }, icone("check")),
      h("h2", {}, a ? `${a.nome} foi atualizado` : "Esta edição já foi salva"),
      h("p", {}, `A versão ${versao} já vale: quem usa o agente recebe o roteiro novo na próxima conversa. A anterior fica no histórico.`),
      h("div", { class: "linha", style: { justifyContent: "center" } },
        a ? h("button", { class: "botao primario", type: "button", onclick: () => ir(`chat/novo/${a.id}`) }, "Conversar agora") : null,
        h("a", { class: "botao", href: "#/painel" }, "Ver no painel"),
      ),
    );
  }

  // ---------- início ----------
  const [primeiroParametro, agenteParaEditar] = parametros;
  const rascunhoId = primeiroParametro === "agente" ? null : primeiroParametro;
  if (primeiroParametro === "agente" && agenteParaEditar) {
    principal.append(carregando("Abrindo o agente para edição…"));
    api.abrirEdicaoDeAgente(agenteParaEditar)
      .then((r) => trocarRascunho(r, "proposta"))
      .catch((err) => principal.replaceChildren(caixaErro(err), h("a", { class: "botao", href: "#/painel" }, "Voltar ao Painel")));
  } else if (rascunhoId) {
    principal.append(carregando("Carregando rascunho…"));
    api.rascunho(rascunhoId)
      .then((r) => trocarRascunho(r, r.etapa === "aprovado" ? "pronto" : "proposta"))
      .catch((err) => principal.replaceChildren(caixaErro(err), h("a", { class: "botao", href: "#/criar" }, "Começar de novo")));
  } else {
    desenhar();
  }

  return { elemento };
}

// ---------- peças ----------
function selo(tom, texto) {
  return h("span", { class: `selo ${tom}` }, texto);
}

function seloStatusFerramenta(f) {
  if (!f.liberada) return selo("erro", "Bloqueada");
  if (f.status !== "ativa") return selo("aviso", f.status === "planejada" ? "Em breve" : "Inativa");
  return null;
}

function itemFerramenta(f, remover) {
  return h("div", { class: "ferramenta-item" },
    h("span", { class: "agente-icone", style: { width: "30px", height: "30px", borderRadius: "8px" } }, icone(f.acesso === "escrita" ? "raio" : "ferramenta")),
    h("div", { style: { flex: 1, minWidth: 0 } },
      h("div", { class: "linha", style: { gap: "6px" } },
        h("span", { class: "nome" }, f.nome),
        h("span", { class: "selo" }, ROTULOS.acesso[f.acesso] ?? f.acesso),
        h("span", { class: "selo" }, ROTULOS.sensibilidade[f.sensibilidade] ?? f.sensibilidade),
        seloStatusFerramenta(f),
      ),
      h("div", { class: "desc" }, f.descricao),
      f.por_que ? h("div", { class: "texto-3" }, `Por que entrou: ${f.por_que}`) : null,
    ),
    remover ? h("button", { class: "botao fantasma pequeno", type: "button", title: `Remover ${f.nome}`, onclick: remover }, icone("x"), h("span", { class: "sr" }, `Remover ${f.nome}`)) : null,
  );
}

function painelFicha(f, testado) {
  return h("section", { class: "cartao", style: { position: "sticky", top: "20px", display: "flex", flexDirection: "column", gap: "12px" } },
    h("div", { class: "linha" },
      h("div", { class: "agente-icone" }, icone("robo")),
      h("div", { style: { minWidth: 0 } }, h("h3", {}, f.nome), h("span", { class: "texto-3" }, ROTULOS.area[f.area] ?? f.area)),
    ),
    h("div", { class: "linha", style: { gap: "6px" } },
      selo(f.risco === "alto" ? "erro" : f.risco === "medio" ? "aviso" : "ok", ROTULOS.risco[f.risco] ?? f.risco),
      selo(f.permissoes.ok ? "ok" : "erro", f.permissoes.ok ? "Permissões ok" : "Bloqueios"),
      selo(testado ? "ok" : "aviso", testado ? "Testado" : "Sem teste"),
    ),
    h("div", { class: "numeros-ficha", style: { gridTemplateColumns: "1fr 1fr" } },
      h("div", {}, h("div", { class: "valor" }, formatar.moeda(f.custo_estimado_mes)), h("div", { class: "rotulo" }, "custo estimado/mês")),
      h("div", {}, h("div", { class: "valor" }, `${f.economia_horas_mes} h`), h("div", { class: "rotulo" }, "economia estimada/mês")),
    ),
    h("p", { class: "texto-3" }, `${f.ferramentas.length} ferramentas · ~${f.usos_mes_estimados} usos por mês. Valores ilustrativos (preço simulado por token).`),
    h("details", {},
      h("summary", { class: "texto-2", style: { cursor: "pointer" } }, "O que a plataforma faz sozinha"),
      h("ul", { class: "texto-2", style: { paddingLeft: "18px", margin: "8px 0 0", fontSize: "0.88rem" } },
        h("li", {}, "Confere a permissão de quem usa a cada ferramenta"),
        h("li", {}, "Mascara CPF, cartão e dados bancários antes do modelo"),
        h("li", {}, "Registra cada criação, teste e uso na auditoria"),
      ),
    ),
  );
}

const PASSOS_DA_CRIACAO = [
  ["Descrever:", " você conta o problema."],
  ["Proposta:", " a plataforma devolve o agente pronto, com roteiro e ferramentas. Você muda o que quiser."],
  ["Testar:", " converse com o rascunho de verdade, sem alterar nada."],
  ["Publicar:", " escolha quem pode usar e veja o custo estimado."],
];
const PASSOS_DA_EDICAO = [
  ["Editar:", " mude o roteiro e as ferramentas, no cartão ou conversando."],
  ["Testar:", " converse com a versão nova, sem alterar nada."],
  ["Salvar:", " veja o que muda e grave a versão nova. A de hoje fica no histórico."],
];

function painelComoFunciona(edicao) {
  const passos = edicao ? PASSOS_DA_EDICAO : PASSOS_DA_CRIACAO;
  return h("section", { class: "cartao", style: { display: "flex", flexDirection: "column", gap: "10px" } },
    h("h3", {}, "Como funciona"),
    h("ol", { class: "texto-2", style: { margin: 0, paddingLeft: "20px", display: "flex", flexDirection: "column", gap: "6px", fontSize: "0.9rem" } },
      passos.map(([titulo, texto]) => h("li", {}, h("strong", {}, titulo), texto)),
    ),
  );
}

function telaSemPermissao() {
  return h("div", { class: "conteudo" },
    h("header", { class: "cabecalho-tela" }, h("div", {}, h("h1", {}, "Criar agente"))),
    vazio("escudo", "O seu perfil não cria agentes", "Quem administra a plataforma, audita ou gerencia acessos não usa ferramentas de dados, então não monta agentes. Quem cria é quem trabalha com Atendimento ou Financeiro."),
  );
}
