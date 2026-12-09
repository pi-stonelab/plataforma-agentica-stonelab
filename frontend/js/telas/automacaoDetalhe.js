// Detalhe de uma automação: resumo, instrução, agenda, saúde e o histórico das execuções. É aqui que ficam as ações.
// Rotas: GET /automacoes/{id}, PATCH /automacoes/{id}, POST /automacoes/{id}/rodar, DELETE /automacoes/{id}.
import { api } from "../api.js";
import { h } from "../util.js";
import { icone } from "../icones.js";
import { carregando, caixaErro } from "./componentes.js";
import {
  FALHAS, MAXIMO_DE_FALHAS, execucaoUnicaEncerrada, MOTIVOS_DA_EXECUCAO, MOTIVOS_DA_PAUSA, ORIGENS_DA_EXECUCAO, SITUACOES, acompanharExecucao, confirmarExclusao,
  criadaPeloChat, duracao, estadoDaAutomacao, interruptor, pausadaComProblema, selo, seloDaSituacao, seloDoEstado, textoDoMomento,
} from "./automacaoPecas.js";

export function telaDetalheDeAutomacao({ automacaoId, consulta, ir, atualizarSelo }) {
  const estado = { automacao: null, parar: null, dialogo: null };
  const foiSalva = consulta?.get("salva") === "1";
  if (foiSalva) history.replaceState(null, "", `#/automacoes/${automacaoId}`);

  const aviso = h("div", { role: "status" });
  const corpo = h("div", { class: "detalhe-automacao" }, carregando("Carregando a automação…"));

  const elemento = h("div", { class: "conteudo" },
    h("a", { class: "botao fantasma pequeno voltar-automacoes", href: "#/automacoes" }, icone("voltar"), "Automações"),
    aviso,
    corpo,
  );

  function mostrarAviso(tipo, texto) {
    aviso.replaceChildren(
      h("div", { class: `retorno-conector ${tipo}` },
        icone(tipo === "erro" ? "erro" : "check"),
        h("span", {}, texto),
        h("button", { class: "botao fantasma pequeno", type: "button", "aria-label": "Fechar aviso", onclick: () => aviso.replaceChildren() }, icone("x")),
      ),
    );
  }

  const devolverFoco = (controle) => corpo.querySelector(`[data-controle="${controle}"]`)?.focus();

  // ---------- dados ----------
  /** Junta a resposta de PATCH (sem histórico) ao que a tela já tinha. */
  const atualizar = (nova) => { estado.automacao = { ...estado.automacao, ...nova }; };

  function acompanhar() {
    estado.parar?.();
    estado.parar = acompanharExecucao(automacaoId, {
      aoAtualizar: (nova) => {
        const terminou = nova.ultima_execucao?.situacao !== "rodando";
        if (!terminou && JSON.stringify(nova.execucoes) === JSON.stringify(estado.automacao.execucoes)) return;
        estado.automacao = nova;
        desenhar();
        if (terminou) {
          mostrarAviso("ok", `Terminou de rodar: ${SITUACOES[nova.ultima_execucao.situacao]?.rotulo.toLowerCase() ?? "pronto"}.`);
          atualizarSelo();
        }
      },
      aoDemorar: () => mostrarAviso("erro", "Está demorando mais que o normal. Ela continua rodando: o resultado aparece no histórico."),
    });
  }

  async function carregar() {
    corpo.replaceChildren(carregando("Carregando a automação…"));
    try {
      estado.automacao = await api.automacao(automacaoId);
    } catch (erro) {
      corpo.replaceChildren(caixaErro(erro, carregar), h("a", { class: "botao", href: "#/automacoes" }, "Voltar às automações"));
      return;
    }
    desenhar();
    if (foiSalva) avisarSalva();
    if (estado.automacao.ultima_execucao?.situacao === "rodando") acompanhar();
  }

  function avisarSalva() {
    const { ativa, proxima_execucao: proxima } = estado.automacao;
    mostrarAviso("ok", `Automação salva.${ativa && proxima ? ` Próxima execução: ${textoDoMomento(proxima)}.` : ""}`);
  }

  // ---------- ações ----------
  async function executar(tarefa, controle) {
    aviso.replaceChildren();
    try {
      await tarefa();
    } catch (e) {
      mostrarAviso("erro", e.message);
    }
    desenhar();
    devolverFoco(controle);
  }

  const alternar = (ativa) => executar(async () => atualizar(await api.editarAutomacao(automacaoId, { ativa })), "interruptor");

  const rodar = () => executar(async () => {
    const execucao = await api.rodarAutomacao(automacaoId);
    const { automacao } = estado;
    estado.automacao = {
      ...automacao,
      ultima_execucao: { id: execucao.id, situacao: "rodando", inicio: execucao.inicio, conversa_id: execucao.conversa_id },
      execucoes: [execucao, ...(automacao.execucoes ?? [])],
    };
    acompanhar();
  }, "rodar");

  function apagar() {
    estado.dialogo = confirmarExclusao(estado.automacao, () => {
      atualizarSelo();
      ir("automacoes?apagada=1");
    });
  }

  // ---------- peças ----------
  const dado = (rotulo, valor) => [h("dt", {}, rotulo), h("dd", {}, valor)];

  function resumo(a) {
    return h("section", { class: "cartao resumo-automacao", "aria-label": "Resumo" },
      h("p", { class: "resumo-texto" }, `${a.agenda_texto}, o agente ${a.agente_nome} faz o pedido abaixo com o seu acesso e deixa o resultado numa conversa.`),
      criadaPeloChat(a) ? selo("info", "Criada pelo chat", "chat") : null,
    );
  }

  function cartaoDaInstrucao(a) {
    return h("section", { class: "cartao", "aria-labelledby": "titulo-instrucao" },
      h("div", { class: "cartao-titulo" }, h("h2", { id: "titulo-instrucao" }, "Instrução"), h("span", { class: "dica" }, "O texto que o agente recebe em cada execução")),
      h("p", { class: "instrucao-automacao" }, a.instrucao),
      h("p", { class: "texto-3 nota-instrucao" }, a.envio?.sozinho
        ? "Sem você olhando, o agente lê e prepara. Só o envio que você fixou sai sozinho. Qualquer outra alteração espera a sua confirmação."
        : "Sem você olhando, o agente só lê e prepara. Qualquer envio ou alteração espera a sua confirmação."),
    );
  }

  const situacaoSemProxima = (a) => ({ concluida: "Já rodou", perdida: "Não rodou" })[a.motivo_pausa] ?? "Pausada";

  /** Para onde o resultado vai e se sai sozinho ou espera na fila. O e-mail aparece mascarado: a API nunca devolve o endereço inteiro. */
  function cartaoDoEnvio(a) {
    if (!a.envio) return null;
    return h("section", { class: "cartao", "aria-labelledby": "titulo-envio" },
      h("div", { class: "cartao-titulo" }, h("h2", { id: "titulo-envio" }, "Envio do resultado")),
      h("p", { class: "resumo-envio" }, a.envio.resumo),
      h("p", { class: "texto-3" }, a.envio.sozinho
        ? "Só as execuções da agenda enviam sozinhas. \"Rodar agora\" sempre deixa o envio na fila. O que tem dado sensível também espera você."
        : "Cada envio espera na caixa \"Aguardando você\" até você conferir e enviar."),
    );
  }

  function cartaoDaAgenda(a) {
    return h("section", { class: "cartao", "aria-labelledby": "titulo-agenda" },
      h("div", { class: "cartao-titulo" }, h("h2", { id: "titulo-agenda" }, "Agenda")),
      h("dl", { class: "dados" },
        dado("Quando", a.agenda_texto),
        dado("Próxima execução", a.ativa && a.proxima_execucao ? textoDoMomento(a.proxima_execucao) : situacaoSemProxima(a)),
        dado("Fuso", "Horário de Brasília"),
      ),
    );
  }

  function cartaoDeSaude(a) {
    const ultimaFalha = (a.execucoes ?? []).find((e) => FALHAS.includes(e.situacao));
    const falhas = a.falhas_seguidas ?? 0;
    const problema = pausadaComProblema(a);
    const situacao = problema ? selo("erro", "Pausada", "alerta") : falhas > 0 ? selo("aviso", "Atenção", "alerta") : selo("ok", "Tudo certo", "check");
    return h("section", { class: "cartao", "aria-labelledby": "titulo-saude" },
      h("div", { class: "cartao-titulo" }, h("h2", { id: "titulo-saude" }, "Saúde"), situacao),
      a.ativa ? null : h("div", { class: `aviso-pausa grande ${problema ? "erro" : ""}`, role: "note" },
        icone(problema ? "alerta" : "info"),
        h("span", { class: "texto-faixa" }, MOTIVOS_DA_PAUSA[a.motivo_pausa] ?? "Pausada."),
        execucaoUnicaEncerrada(a)
          ? h("a", { class: "botao pequeno primario", href: `#/automacoes/${a.id}/editar`, "data-controle": "agendar-de-novo" }, "Agendar de novo")
          : h("button", { class: "botao pequeno primario", type: "button", "data-controle": "retomar", onclick: () => alternar(true) }, "Retomar"),
      ),
      h("dl", { class: "dados" },
        dado("Falhas seguidas", `${falhas} de ${MAXIMO_DE_FALHAS}`),
        dado("Última falha", ultimaFalha
          ? `${textoDoMomento(ultimaFalha.inicio)}${ultimaFalha.motivo ? `. ${MOTIVOS_DA_EXECUCAO[ultimaFalha.motivo] ?? ""}` : ""}`
          : "nenhuma nas últimas execuções"),
      ),
      h("p", { class: "texto-3" }, `Depois de ${MAXIMO_DE_FALHAS} falhas seguidas a automação pausa sozinha e avisa você aqui.`),
    );
  }

  function linhaDaExecucao(e) {
    const abre = e.conversa_id ? `#/chat/${e.conversa_id}` : null;
    const motivo = e.motivo ? MOTIVOS_DA_EXECUCAO[e.motivo] : null;
    const duracaoTexto = e.situacao === "rodando" ? "" : duracao(e.inicio, e.fim);
    return h("li", { class: "execucao" },
      seloDaSituacao(e.situacao),
      h("div", { class: "textos" },
        h("div", {}, textoDoMomento(e.inicio)),
        h("div", { class: "texto-3" }, [ORIGENS_DA_EXECUCAO[e.origem], duracaoTexto && `levou ${duracaoTexto}`, motivo].filter(Boolean).join(" · ")),
      ),
      abre && e.situacao !== "rodando"
        ? h("a", { class: `botao pequeno ${e.situacao === "aguardando_voce" ? "primario" : ""}`, href: abre }, e.situacao === "aguardando_voce" ? "Responder" : "Abrir conversa")
        : null,
    );
  }

  function historico(a) {
    const execucoes = a.execucoes ?? [];
    return h("section", { class: "cartao", "aria-labelledby": "titulo-historico" },
      h("div", { class: "cartao-titulo" }, h("h2", { id: "titulo-historico" }, "Histórico"), h("span", { class: "dica" }, "Últimas 20 execuções")),
      execucoes.length
        ? h("ul", { class: "execucoes" }, execucoes.map(linhaDaExecucao))
        : h("p", { class: "texto-2" }, "Ainda não rodou. Use Rodar agora para testar, ou espere a próxima execução da agenda."),
    );
  }

  function desenhar() {
    const a = estado.automacao;
    const rodando = a.ultima_execucao?.situacao === "rodando";
    corpo.replaceChildren(
      h("header", { class: "cabecalho-tela" },
        h("div", { class: "linha titulo-detalhe" }, h("h1", {}, a.nome), seloDoEstado(estadoDaAutomacao(a))),
        h("div", { class: "linha" },
          h("label", { class: "chave-ativa" },
            interruptor({ ativa: a.ativa, rotulo: `Ativar ou pausar ${a.nome}`, aoAlternar: () => alternar(!a.ativa), dados: { "data-controle": "interruptor" } }),
            h("span", {}, a.ativa ? "Ativa" : "Pausada"),
          ),
          h("button", {
            class: "botao primario", type: "button", "data-controle": "rodar", "aria-disabled": rodando ? "true" : null,
            onclick: () => !rodando && rodar(),
          }, rodando ? h("span", { class: "girando pequeno claro", "aria-hidden": "true" }) : icone("play"), rodando ? "Rodando agora…" : "Rodar agora"),
          h("a", { class: "botao", href: `#/automacoes/${a.id}/editar` }, icone("editar"), "Editar"),
          h("button", { class: "botao perigo", type: "button", onclick: apagar }, icone("lixo"), "Apagar"),
        ),
      ),
      resumo(a),
      cartaoDaInstrucao(a),
      h("div", { class: "grade-detalhe" }, cartaoDaAgenda(a), cartaoDeSaude(a)),
      cartaoDoEnvio(a),
      historico(a),
    );
  }

  carregar();
  return {
    elemento,
    limpar: () => {
      estado.parar?.();
      estado.dialogo?.fechar();
    },
  };
}
