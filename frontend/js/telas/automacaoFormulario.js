// Nova automação e edição: um formulário com nome, agente, instrução e agenda. Na criação, "Descrever em uma frase"
// preenche os campos, e uma sugestão (#/automacoes/nova?sugestao=<id>) já chega preenchida.
// Rotas: GET /agentes, GET /automacoes/sugestoes, POST /automacoes/interpretar, GET /automacoes/{id}, POST /automacoes,
// PATCH /automacoes/{id}, POST /automacoes/{id}/rodar.
import { api } from "../api.js";
import { h } from "../util.js";
import { icone } from "../icones.js";
import { carregando, caixaErro } from "./componentes.js";
import { DIAS_DA_SEMANA, FREQUENCIAS, hojeEmBrasilia, textoDaAgenda } from "./automacaoPecas.js";

const MAXIMO_DA_FRASE = 500;
const MAXIMO_DA_INSTRUCAO = 1000;
const MAXIMO_DO_NOME = 80;
const PREFIXO_DO_ENTENDIMENTO = /^\s*Entendi assim:\s*/i;

const valoresIniciais = () => ({ nome: "", agente_id: "", instrucao: "", frequencia: "dias_uteis", dias_semana: [0], hora: "09:00", data: "" });

const comInicialMaiuscula = (texto) => texto.charAt(0).toUpperCase() + texto.slice(1);

const mesmaLista = (a, b) => JSON.stringify([...a].sort()) === JSON.stringify([...b].sort());

export function telaFormularioDeAutomacao({ automacaoId = null, consulta, ir }) {
  const estado = {
    id: automacaoId,
    original: null,
    sugestao: null,
    frase: "",
    interpretacao: null,
    valores: valoresIniciais(),
    agentes: [],
  };
  const corpo = h("div", { class: "formulario-automacao" }, carregando(automacaoId ? "Carregando a automação…" : "Um instante…"));
  const editando = () => estado.original !== null;

  const elemento = h("div", { class: "conteudo" },
    h("header", { class: "cabecalho-tela" },
      h("div", {},
        h("h1", {}, automacaoId ? "Editar automação" : "Nova automação"),
        h("p", { class: "sub" }, automacaoId ? "Ajuste o que quiser e salve." : "Preencha os campos e confira a agenda antes de salvar."),
      ),
    ),
    corpo,
  );

  const voltarPara = () => (automacaoId ? `automacoes/${automacaoId}` : "automacoes");

  function desenhar() {
    const partes = [
      editando() ? null : atalhoDaFrase(),
      estado.interpretacao ? caixaEntendi(estado.interpretacao) : null,
      estado.sugestao ? avisoDaSugestao(estado.sugestao) : null,
      formulario(),
    ];
    corpo.replaceChildren(...partes.filter(Boolean));
    corpo.querySelector("[data-foco-inicial]")?.focus();
  }

  // ---------- "Descrever em uma frase" ----------
  function atalhoDaFrase() {
    const campo = h("textarea", {
      class: "entrada", id: "frase", rows: 3, maxlength: MAXIMO_DA_FRASE, "aria-describedby": "ajuda-frase",
      placeholder: "Ex.: Toda segunda às 9h, liste as faturas em atraso da minha carteira",
      oninput: (e) => { estado.frase = e.target.value; },
    }, estado.frase);
    const erro = h("div", { class: "erro-caixa", role: "alert", hidden: true });
    const espera = h("div", { class: "carregando espera-interpretacao", role: "status", hidden: true }, h("span", { class: "girando" }), "Entendendo o seu pedido…");
    const botao = h("button", { class: "botao", type: "button", onclick: interpretar }, icone("brilho"), "Preencher os campos");

    async function interpretar() {
      const frase = campo.value.trim();
      if (!frase) return campo.focus();
      erro.hidden = true;
      botao.disabled = true;
      espera.hidden = false;
      try {
        const { sugestao, entendimento, deducoes, confianca } = await api.interpretarAutomacao(frase);
        estado.frase = frase;
        estado.interpretacao = { entendimento, deducoes: deducoes ?? [], confianca };
        estado.sugestao = null;
        estado.valores = { ...valoresIniciais(), ...sugestao, dias_semana: sugestao.dias_semana ?? [] };
        manterSoOsAgentesUsaveis();
        desenhar();
      } catch (e) {
        erro.textContent = e.message;
        erro.hidden = false;
        botao.disabled = false;
        espera.hidden = true;
      }
    }

    return h("details", { class: "atalho-frase" },
      h("summary", {}, icone("brilho"), "Descrever em uma frase"),
      h("div", { class: "atalho-corpo" },
        h("label", { for: "frase" }, "O que você quer que aconteça?"),
        h("p", { class: "texto-3", id: "ajuda-frase" }, "Conte o que o agente deve fazer e quando. Eu preencho os campos e você confere. Sem CPF, cartão, e-mail nem telefone: o código do lojista (como M00001) pode."),
        campo,
        erro,
        espera,
        h("div", {}, botao),
      ),
    );
  }

  // ---------- avisos acima do formulário ----------
  function caixaEntendi({ entendimento, deducoes, confianca }) {
    const baixa = confianca === "baixa";
    return h("section", { class: `entendi-assim ${baixa ? "duvida" : ""}`, "aria-labelledby": "titulo-entendi" },
      h("div", { class: "entendi-topo" },
        icone(baixa ? "alerta" : "brilho"),
        h("h2", { id: "titulo-entendi", tabindex: "-1", "data-foco-inicial": true }, "Entendi assim"),
      ),
      h("p", { class: "entendi-texto" }, comInicialMaiuscula(entendimento.replace(PREFIXO_DO_ENTENDIMENTO, ""))),
      baixa ? h("p", { class: "texto-2" }, "Fiquei em dúvida em alguns pontos. Confira o que eu deduzi antes de salvar.") : null,
      deducoes.length
        ? h("ul", { class: "deducoes" }, deducoes.map((d) => h("li", {}, h("span", { class: "selo aviso" }, "deduzido"), h("span", {}, d))))
        : null,
    );
  }

  const avisoDaSugestao = ({ titulo }) =>
    h("p", { class: "caixa-info nota-automacao", role: "note" }, icone("brilho"), `Sugestão: ${titulo}. Confira e ajuste o que quiser antes de salvar.`);

  // ---------- o formulário ----------
  function formulario() {
    const v = estado.valores;
    const erro = h("div", { class: "erro-caixa", role: "alert", hidden: true });
    const mostrarErro = (texto) => {
      erro.textContent = texto;
      erro.hidden = false;
      erro.scrollIntoView({ block: "nearest" });
    };

    const nome = h("input", { class: "entrada", id: "automacao-nome", maxlength: MAXIMO_DO_NOME, required: true, value: v.nome, oninput: (e) => { v.nome = e.target.value; } });
    const agente = h("select", { class: "entrada", id: "automacao-agente", required: true, onchange: (e) => { v.agente_id = e.target.value; } },
      h("option", { value: "" }, "Escolha um agente"),
      estado.agentes.map((a) => h("option", { value: a.id, selected: a.id === v.agente_id }, a.nome)),
      v.agente_id && !estado.agentes.some((a) => a.id === v.agente_id)
        ? h("option", { value: v.agente_id, selected: true }, `${estado.original?.agente_nome ?? "Agente atual"} (você não tem mais acesso)`)
        : null,
    );
    const instrucao = h("textarea", { class: "entrada", id: "automacao-instrucao", rows: 4, maxlength: MAXIMO_DA_INSTRUCAO, required: true, "aria-describedby": "ajuda-instrucao",
      oninput: (e) => { v.instrucao = e.target.value; } }, v.instrucao);
    const hora = h("input", { class: "entrada campo-hora", id: "automacao-hora", type: "time", required: true, value: v.hora, oninput: (e) => { v.hora = e.target.value; atualizarAgenda(); } });

    const data = h("input", { class: "entrada campo-hora", id: "automacao-data", type: "date", min: hojeEmBrasilia(), value: v.data, oninput: (e) => { v.data = e.target.value; atualizarAgenda(); } });
    const blocoDaData = h("div", { class: "campo" }, h("label", { for: "automacao-data" }, "Em que dia?"), data);
    const previaDaAgenda = h("p", { class: "agenda-previa", role: "status" });
    const blocoDosDias = h("fieldset", { class: "grupo-opcoes" },
      h("legend", {}, "Em quais dias?"),
      h("div", { class: "sugestoes" }, DIAS_DA_SEMANA.map((d) =>
        h("label", { class: "chip-opcao", title: d.nome },
          h("input", { type: "checkbox", value: d.valor, checked: v.dias_semana.includes(d.valor), onchange: (e) => {
            v.dias_semana = e.target.checked ? [...v.dias_semana, d.valor] : v.dias_semana.filter((x) => x !== d.valor);
            atualizarAgenda();
          } }),
          h("span", { "aria-hidden": "true" }, d.curto),
          h("span", { class: "sr" }, d.nome),
        ),
      )),
    );
    const blocoDaFrequencia = h("fieldset", { class: "grupo-opcoes" },
      h("legend", {}, "Com que frequência?"),
      h("div", { class: "sugestoes" }, FREQUENCIAS.map((f) =>
        h("label", { class: "chip-opcao" },
          h("input", { type: "radio", name: "frequencia", value: f.valor, checked: v.frequencia === f.valor, onchange: () => {
            v.frequencia = f.valor;
            if (f.valor === "semanal" && !v.dias_semana.length) {
              v.dias_semana = [0];
              blocoDosDias.querySelector("input[value='0']").checked = true;
            }
            atualizarAgenda();
          } }),
          h("span", {}, f.rotulo),
        ),
      )),
    );

    function atualizarAgenda() {
      blocoDosDias.hidden = v.frequencia !== "semanal";
      blocoDaData.hidden = v.frequencia !== "uma_vez";
      previaDaAgenda.textContent = `Vai rodar: ${textoDaAgenda({ ...v, hora: v.hora || "--:--" }).toLowerCase()} (horário de Brasília).`;
    }

    // Só o que mudou, para não reenviar (e revalidar) um agente que a pessoa não pode mais usar.
    function corpoDoPedido() {
      const novo = {
        nome: v.nome.trim(),
        agente_id: v.agente_id,
        instrucao: v.instrucao.trim(),
        frequencia: v.frequencia,
        dias_semana: v.frequencia === "semanal" ? v.dias_semana : [],
        hora: v.hora,
        data: v.frequencia === "uma_vez" ? v.data : null,
      };
      if (!editando()) return novo;
      const mudou = {};
      for (const [campo, valor] of Object.entries(novo)) {
        const antes = estado.original[campo];
        const igual = Array.isArray(valor) ? mesmaLista(valor, antes ?? []) : valor === antes;
        if (!igual) mudou[campo] = valor;
      }
      return mudou;
    }

    async function salvar(testar) {
      erro.hidden = true;
      if (v.frequencia === "semanal" && !v.dias_semana.length) return mostrarErro("Escolha ao menos um dia da semana.");
      if (v.frequencia === "uma_vez" && !v.data) return mostrarErro("Escolha o dia da execução.");
      botoes.forEach((b) => { b.disabled = true; });
      try {
        const pedido = corpoDoPedido();
        let automacao;
        if (estado.id && !Object.keys(pedido).length) automacao = estado.original ?? { id: estado.id };
        else automacao = estado.id ? await api.editarAutomacao(estado.id, pedido) : await api.criarAutomacao(pedido);
        estado.id = automacao.id;
        estado.original = { ...estado.original, ...automacao };
        if (testar) {
          try {
            await api.rodarAutomacao(automacao.id);
          } catch (e) {
            botoes.forEach((b) => { b.disabled = false; });
            return mostrarErro(`A automação foi salva, mas não consegui iniciar o teste: ${e.message}`);
          }
          return ir(`automacoes/${automacao.id}`);
        }
        ir(`automacoes/${automacao.id}?salva=1`);
      } catch (e) {
        mostrarErro(e.message);
        botoes.forEach((b) => { b.disabled = false; });
      }
    }

    const botaoTestar = h("button", { class: "botao", type: "button", onclick: () => form.reportValidity() && salvar(true) }, icone("play"), "Salvar e testar agora");
    const botaoSalvar = h("button", { class: "botao primario", type: "submit" }, "Salvar");
    const botoes = [botaoTestar, botaoSalvar];

    const form = h("form", { class: "cartao formulario-campos", onsubmit: (e) => { e.preventDefault(); salvar(false); } },
      h("div", { class: "campo" }, h("label", { for: "automacao-nome" }, "Nome"), nome),
      h("div", { class: "campo" },
        h("label", { for: "automacao-agente" }, "Qual agente faz isso?"),
        agente,
        estado.agentes.length ? null : h("p", { class: "texto-3" }, "Você ainda não pode usar nenhum agente. Peça um convite ao dono de um agente ou ", h("a", { href: "#/criar" }, "crie o seu"), "."),
      ),
      h("div", { class: "campo" },
        h("label", { for: "automacao-instrucao" }, "Instrução"),
        h("p", { class: "texto-3", id: "ajuda-instrucao" }, "Escreva como um pedido ao agente. Sem CPF, cartão, e-mail nem telefone: o código do lojista (como M00001) pode."),
        instrucao,
      ),
      h("div", { class: "grade-quando" },
        blocoDaFrequencia,
        h("div", { class: "campo" }, h("label", { for: "automacao-hora" }, "Que horas?"), hora),
      ),
      blocoDaData,
      blocoDosDias,
      previaDaAgenda,
      h("p", { class: "caixa-info nota-automacao", role: "note" }, icone("escudo"),
        "Sem você olhando, o agente só lê e prepara. Qualquer envio ou alteração espera a sua confirmação."),
      erro,
      h("div", { class: "linha acoes-formulario" },
        h("a", { class: "botao fantasma", href: `#/${voltarPara()}` }, "Cancelar"),
        h("span", { class: "espaco" }),
        botaoTestar,
        botaoSalvar,
      ),
    );
    if (!estado.agentes.length && !v.agente_id) botoes.forEach((b) => { b.disabled = true; });
    atualizarAgenda();
    return form;
  }

  // ---------- início ----------
  /** Uma sugestão ou uma frase interpretada só vale com um agente que a pessoa pode executar. */
  function manterSoOsAgentesUsaveis() {
    if (!editando() && !estado.agentes.some((a) => a.id === estado.valores.agente_id)) estado.valores.agente_id = "";
  }

  async function iniciar() {
    corpo.replaceChildren(carregando(automacaoId ? "Carregando a automação…" : "Um instante…"));
    const sugestaoId = consulta?.get("sugestao");
    try {
      const [agentes, automacao, sugestoes] = await Promise.all([
        api.agentes(),
        automacaoId ? api.automacao(automacaoId) : null,
        sugestaoId ? api.sugestoesAutomacoes().catch(() => []) : [],
      ]);
      estado.agentes = agentes.filter((a) => a.acoes.includes("EXECUTAR") && a.ativo);
      if (automacao) {
        const { nome, agente_id, instrucao, frequencia, dias_semana, hora, data } = automacao;
        estado.original = automacao;
        estado.valores = { nome, agente_id, instrucao, frequencia, dias_semana: dias_semana ?? [], hora, data: data ?? "" };
      }
      estado.sugestao = sugestoes.find((s) => s.id === sugestaoId) ?? null;
      if (estado.sugestao) {
        const { nome, agente_id, instrucao, frequencia, dias_semana, hora, data } = estado.sugestao;
        estado.valores = { nome, agente_id, instrucao, frequencia, dias_semana: dias_semana ?? [], hora, data: data ?? "" };
      }
    } catch (erro) {
      corpo.replaceChildren(caixaErro(erro, iniciar), h("a", { class: "botao", href: "#/automacoes" }, "Voltar às automações"));
      return;
    }
    manterSoOsAgentesUsaveis();
    if (!estado.valores.agente_id && estado.agentes.length === 1) estado.valores.agente_id = estado.agentes[0].id;
    desenhar();
  }

  iniciar();
  return { elemento };
}
