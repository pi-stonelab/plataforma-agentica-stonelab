// Lista de automações: uma linha por automação (nome, resumo, estado e próxima execução), sugestões e a caixa "Aguardando você".
// Rotas: GET /automacoes, GET /automacoes/pendencias, GET /automacoes/sugestoes e GET /agentes (para "Conversar para criar").
import { api } from "../api.js";
import { h } from "../util.js";
import { icone } from "../icones.js";
import { carregando, caixaErro, listaPendencias } from "./componentes.js";
import {
  TEXTO_PARA_CRIAR_PELO_CHAT, acompanharExecucao, criadaPeloChat, estadoDaAutomacao, menuDeAcoes, pausadaComProblema, seloDoEstado,
  textoDaAgenda, textoDoMomento,
} from "./automacaoPecas.js";

const DONO_DO_AGENTE_GERAL = "plataforma";

/** O agente geral ou, sem ele, o primeiro que a pessoa pode usar: `criar_automacao` vale em qualquer conversa. */
function agenteParaConversar(agentes) {
  const usaveis = agentes.filter((a) => a.ativo && a.acoes.includes("EXECUTAR"));
  return usaveis.find((a) => a.dono?.id === DONO_DO_AGENTE_GERAL) ?? usaveis[0] ?? null;
}

export function telaListaDeAutomacoes({ ir, consulta, atualizarSelo }) {
  const estado = { automacoes: [], pendencias: null, sugestoes: [], acompanhando: new Map() };
  const foiApagada = consulta?.get("apagada") === "1";
  if (foiApagada) history.replaceState(null, "", "#/automacoes");

  const aviso = h("div", { class: "retorno-conector-lugar", role: "status" });
  const faixas = h("div", { class: "faixas-automacao" });
  const lista = h("div", {}, carregando("Carregando automações…"));
  const sugestoes = h("div", {});

  const formasDeCriar = [
    { rotulo: "Conversar para criar", descricao: "Conte o que quer e o agente monta com você.", icone: "chat", destaque: true, aoClicar: conversarParaCriar },
    { rotulo: "Configurar manualmente", descricao: "Preencha nome, agenda e instrução.", icone: "editar", href: "#/automacoes/nova" },
  ];

  const elemento = h("div", { class: "conteudo" },
    h("header", { class: "cabecalho-tela" },
      h("div", {},
        h("h1", {}, "Automações"),
        h("p", { class: "sub" }, "Agentes que trabalham sozinhos, na agenda que você escolher"),
      ),
      menuDeAcoes({
        rotulo: "Nova automação",
        classe: "menu-nova",
        botao: { classe: "botao destaque", conteudo: [icone("mais"), "Nova automação", icone("baixo")] },
        itens: formasDeCriar,
      }),
    ),
    aviso,
    faixas,
    lista,
    sugestoes,
  );

  // ---------- avisos ----------
  function mostrarAviso(tipo, texto) {
    aviso.replaceChildren(
      h("div", { class: `retorno-conector ${tipo}` },
        icone(tipo === "erro" ? "erro" : "check"),
        h("span", {}, texto),
        h("button", { class: "botao fantasma pequeno", type: "button", "aria-label": "Fechar aviso", onclick: () => aviso.replaceChildren() }, icone("x")),
      ),
    );
  }

  // ---------- dados ----------
  async function recarregarPendencias() {
    estado.pendencias = await api.pendenciasAutomacoes().catch(() => null);
    estado.automacoes = await api.automacoes().catch(() => estado.automacoes);
    atualizarSelo();
    desenhar();
  }

  /** A prévia foi enviada ou descartada na própria caixa: mostra o resultado e, um instante depois, tira o item da fila. */
  function aoDecidirPrevia(resposta, _cartao, aprovou) {
    mostrarAviso("ok", aprovou ? resposta.resposta : "Prévia descartada. Nada foi enviado.");
    setTimeout(recarregarPendencias, 1200);
  }

  /** Uma automação que está rodando é consultada até terminar; então a linha e a caixa "Aguardando você" se atualizam. */
  function acompanhar(automacao) {
    estado.acompanhando.set(automacao.id, acompanharExecucao(automacao.id, {
      aoAtualizar: (nova) => {
        estado.automacoes = estado.automacoes.map((a) => (a.id === nova.id ? nova : a));
        if (nova.ultima_execucao?.situacao === "rodando") return desenhar();
        estado.acompanhando.delete(nova.id);
        recarregarPendencias();
      },
    }));
  }

  async function carregar() {
    lista.replaceChildren(carregando("Carregando automações…"));
    try {
      const [automacoes, pendencias, sugeridas] = await Promise.all([
        api.automacoes(),
        api.pendenciasAutomacoes().catch(() => null),
        api.sugestoesAutomacoes().catch(() => []),
      ]);
      Object.assign(estado, { automacoes, pendencias, sugestoes: sugeridas });
    } catch (erro) {
      lista.replaceChildren(caixaErro(erro, carregar));
      return;
    }
    desenhar();
    if (foiApagada) mostrarAviso("ok", "Automação apagada.");
    estado.automacoes.filter((a) => a.ultima_execucao?.situacao === "rodando").forEach(acompanhar);
  }

  // ---------- criar ----------
  let abrindoConversa = false;

  async function conversarParaCriar() {
    if (abrindoConversa) return;
    abrindoConversa = true;
    try {
      const agente = agenteParaConversar(await api.agentes());
      if (!agente) return mostrarAviso("erro", "Você ainda não pode usar nenhum agente. Peça um convite ao dono de um agente ou crie o seu.");
      ir(`chat/novo/${agente.id}?texto=${encodeURIComponent(TEXTO_PARA_CRIAR_PELO_CHAT)}`);
    } catch (erro) {
      mostrarAviso("erro", erro.message);
    } finally {
      abrindoConversa = false;
    }
  }

  // ---------- peças ----------
  function faixaDePausa(automacao) {
    const porFalhas = automacao.motivo_pausa === "falhas_seguidas";
    return h("div", { class: "alerta-automacao", role: "group", "aria-label": `Alerta: ${automacao.nome}` },
      icone("alerta"),
      h("span", { class: "texto-faixa" }, porFalhas
        ? `"${automacao.nome}" foi pausada depois de 3 falhas seguidas.`
        : `"${automacao.nome}" foi pausada porque você perdeu o acesso ao agente.`),
      h("a", { class: "botao pequeno", href: `#/automacoes/${automacao.id}`, "aria-label": `Ver ${automacao.nome}` }, "Ver"),
    );
  }

  function caixaAguardando() {
    const { total = 0, itens = [] } = estado.pendencias ?? {};
    if (!total) return null;
    return h("section", { class: "cartao caixa-aguardando", "aria-labelledby": "titulo-aguardando" },
      h("div", { class: "cartao-titulo" },
        h("h2", { id: "titulo-aguardando" }, `Aguardando você (${total})`),
        h("span", { class: "dica" }, "Sem prazo. As próximas execuções seguem normalmente."),
      ),
      listaPendencias(itens, { aoDecidir: aoDecidirPrevia }),
    );
  }

  function linha(automacao) {
    const proxima = automacao.ativa && automacao.proxima_execucao ? `Próxima: ${textoDoMomento(automacao.proxima_execucao)}` : "";
    return h("li", {},
      h("a", { class: `item-automacao ${automacao.ativa ? "" : "pausada"}`, href: `#/automacoes/${automacao.id}` },
        h("span", { class: "agente-icone" }, icone("automacao")),
        h("span", { class: "textos" },
          h("strong", { class: "nome" }, automacao.nome),
          h("span", { class: "resumo" }, `${automacao.agenda_texto} · ${automacao.agente_nome}${criadaPeloChat(automacao) ? " · Criada pelo chat" : ""}`),
        ),
        h("span", { class: "estado" },
          seloDoEstado(estadoDaAutomacao(automacao)),
          proxima ? h("span", { class: "proxima" }, proxima) : null,
        ),
        icone("direita"),
      ),
    );
  }

  function acaoGrande(forma) {
    const classe = `acao-grande ${forma.destaque ? "destaque" : ""}`;
    const conteudo = [icone(forma.icone), h("span", { class: "textos" }, h("strong", {}, forma.rotulo), h("span", {}, forma.descricao))];
    return forma.href
      ? h("a", { class: classe, href: forma.href }, conteudo)
      : h("button", { class: classe, type: "button", onclick: forma.aoClicar }, conteudo);
  }

  function blocoVazio() {
    return h("section", { class: "cartao vazio-automacoes", "aria-labelledby": "titulo-vazio-automacoes" },
      icone("automacao"),
      h("h2", { id: "titulo-vazio-automacoes" }, "Nenhuma automação ainda"),
      h("p", { class: "texto-2" }, "Uma automação é um agente que trabalha sozinho no horário que você escolher, com o seu acesso, e deixa cada resultado numa conversa."),
      h("div", { class: "acoes-grandes" }, formasDeCriar.map(acaoGrande)),
    );
  }

  function secaoDeSugestoes(destaque) {
    const novas = estado.sugestoes.filter((s) => !estado.automacoes.some((a) => a.nome === s.nome));
    if (!novas.length) return null;
    return h("section", { class: `sugestoes-automacao ${destaque ? "destaque" : ""}`, "aria-labelledby": "titulo-sugestoes" },
      h("div", { class: "cartao-titulo" },
        h("h2", { id: "titulo-sugestoes" }, destaque ? "Comece por uma sugestão" : "Sugestões"),
        h("span", { class: "dica" }, "O formulário abre já preenchido."),
      ),
      h("div", { class: "grade-sugestoes" }, novas.map((s) =>
        h("a", { class: "cartao-sugestao", href: `#/automacoes/nova?sugestao=${encodeURIComponent(s.id)}` },
          h("strong", {}, s.titulo),
          h("span", { class: "texto-2" }, s.descricao),
          h("span", { class: "texto-3 rodape-sugestao" }, icone("relogio"), `${textoDaAgenda(s)} · ${s.agente_nome}`),
        ),
      )),
    );
  }

  function desenhar() {
    const caixa = caixaAguardando();
    const vazia = !estado.automacoes.length;
    faixas.replaceChildren(...estado.automacoes.filter(pausadaComProblema).map(faixaDePausa), ...(caixa ? [caixa] : []));
    lista.replaceChildren(vazia ? blocoVazio() : h("ul", { class: "cartao lista-automacoes" }, estado.automacoes.map(linha)));
    sugestoes.replaceChildren(...[secaoDeSugestoes(vazia)].filter(Boolean));
  }

  carregar();
  return { elemento, limpar: () => estado.acompanhando.forEach((parar) => parar()) };
}
