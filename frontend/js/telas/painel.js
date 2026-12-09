// Painel inicial: acesso aos agentes e às principais informações da plataforma (slide 9).
// Rotas: GET /agentes, GET /conversas, GET /me (já carregado), GET /monitoramento/alertas, GET /automacoes/pendencias.
import { api } from "../api.js";
import { h, formatar, ROTULOS } from "../util.js";
import { icone } from "../icones.js";
import { carregando, caixaErro, vazio, listaPendencias } from "./componentes.js";
import { usaAutomacoes } from "./automacoes.js";

const PENDENCIAS_NO_PAINEL = 3;
const CONVERSAS_RECENTES = 5;

const agenteUsavel = (a) => a.ativo && a.acoes.includes("EXECUTAR");
const daPlataforma = (a) => a.dono?.id === "plataforma"; // o agente geral: sem área e sem dono pessoa

export function telaPainel({ usuario, ir }) {
  const ehGestor = usuario.perfil === "GestorDeAcessos";
  const primeiroNome = usuario.nome.split(" ")[0];

  const lugarDoResumo = h("p", { class: "resumo-inicio" });
  const lugarDasPendencias = h("div", {});
  const listaAgentes = h("div", {}, carregando("Carregando agentes…"));
  const recentes = h("div", {}, carregando());
  const pergunta = perguntaRapida(ir);
  const filtro = { area: "todas", busca: "" };
  let agentes = [];

  const elemento = h("div", { class: "conteudo" },
    h("header", { class: "cabecalho-tela" },
      h("div", {},
        h("h1", {}, `Olá, ${primeiroNome}`),
        h("p", { class: "sub" }, ehGestor
          ? "Seu perfil administra os acessos da plataforma e não usa agentes."
          : "Em que um agente pode ajudar hoje?"),
      ),
      ehGestor ? null : h("a", { class: "botao", href: "#/criar" }, icone("mais"), "Criar agente"),
    ),
    ehGestor ? painelGestor() : [
      pergunta.form,
      lugarDasPendencias,
      lugarDoResumo,
      h("section", { class: "secao-inicio", "aria-labelledby": "titulo-seus-agentes" },
        h("div", { class: "secao-cabeca" },
          h("h2", { id: "titulo-seus-agentes" }, "Seus agentes"),
          h("div", { class: "linha" },
            h("input", {
              class: "entrada busca-agente", type: "search", placeholder: "Buscar agente", "aria-label": "Buscar agente",
              oninput: (e) => { filtro.busca = e.target.value.toLowerCase(); desenharAgentes(); },
            }),
            h("select", {
              class: "entrada filtro-area", "aria-label": "Filtrar por área",
              onchange: (e) => { filtro.area = e.target.value; desenharAgentes(); },
            },
              h("option", { value: "todas" }, "Todas as áreas"),
              Object.entries(ROTULOS.area).map(([valor, rotulo]) => h("option", { value: valor }, rotulo)),
            ),
          ),
        ),
        listaAgentes,
      ),
      h("section", { class: "secao-inicio", "aria-labelledby": "titulo-conversas-recentes" },
        h("div", { class: "secao-cabeca" }, h("h2", { id: "titulo-conversas-recentes" }, "Conversas recentes"), h("a", { href: "#/chat", class: "texto-3" }, "Ver todas")),
        recentes,
      ),
    ],
  );

  function desenharAgentes() {
    const visiveis = agentes.filter((a) =>
      (filtro.area === "todas" || a.area === filtro.area) &&
      (!filtro.busca || `${a.nome} ${a.objetivo}`.toLowerCase().includes(filtro.busca)),
    );
    if (!agentes.length) {
      listaAgentes.replaceChildren(vazio("robo", "Nenhum agente por aqui ainda",
        "Você vê os agentes que criou, os da sua área (supervisores) e aqueles para os quais foi convidado.",
        h("a", { class: "botao primario", href: "#/criar" }, "Criar meu primeiro agente")));
      return;
    }
    if (!visiveis.length) {
      listaAgentes.replaceChildren(vazio("lupa", "Nenhum agente encontrado", "Tente outro filtro."));
      return;
    }
    listaAgentes.replaceChildren(h("ul", { class: "lista-agentes" }, visiveis.map((a) => linhaAgente(a, ir))));
  }

  function desenharPendencias(pendencias) {
    if (!pendencias?.total) return lugarDasPendencias.replaceChildren();
    const restantes = pendencias.total - PENDENCIAS_NO_PAINEL;
    lugarDasPendencias.replaceChildren(
      h("section", { class: "cartao caixa-aguardando", "aria-labelledby": "titulo-aguardando-painel" },
        h("div", { class: "cartao-titulo" },
          h("h2", { id: "titulo-aguardando-painel" }, `Aguardando você (${pendencias.total})`),
          h("a", { href: "#/automacoes", class: "texto-3" }, restantes > 0 ? `Ver todas (mais ${restantes})` : "Ver em Automações"),
        ),
        listaPendencias(pendencias.itens.slice(0, PENDENCIAS_NO_PAINEL)),
      ),
    );
  }

  async function carregar() {
    if (ehGestor) return;
    try {
      const [listaA, listaC, alertas, pendencias] = await Promise.all([
        api.agentes(),
        api.conversas(),
        api.alertas().catch(() => []),
        usaAutomacoes(usuario) ? api.pendenciasAutomacoes().catch(() => null) : null,
      ]);
      agentes = listaA;
      desenharAgentes();
      desenharPendencias(pendencias);
      pergunta.liberar(listaA);
      lugarDoResumo.replaceChildren(...frasesDoResumo(listaA, listaC, alertas, usuario.uso_mes));

      recentes.replaceChildren(
        listaC.length
          ? h("div", { class: "lista-conversas" }, listaC.slice(0, CONVERSAS_RECENTES).map((c) => itemConversa(c)))
          : vazio("chat", "Nenhuma conversa ainda", "Escreva uma pergunta acima ou escolha um agente e clique em Conversar."),
      );
    } catch (erro) {
      listaAgentes.replaceChildren(caixaErro(erro, carregar));
      recentes.replaceChildren();
    }
  }

  carregar();
  return { elemento };
}

/**
 * Caixa de pergunta direto do Início: abre a conversa com o agente escolhido e já envia o texto.
 * Fica escondida até chegar a lista de agentes e se a pessoa não puder conversar com nenhum.
 */
function perguntaRapida(ir) {
  const campo = h("input", {
    class: "pergunta-campo", type: "text", maxlength: 2000, autocomplete: "off",
    placeholder: "Escreva sua pergunta…", "aria-label": "Sua pergunta",
  });
  const escolha = h("select", { class: "pergunta-agente", "aria-label": "Agente que vai responder" });
  const form = h("form", {
    class: "pergunta-rapida", hidden: true,
    onsubmit: (evento) => {
      evento.preventDefault();
      const texto = campo.value.trim();
      if (texto && escolha.value) ir(`chat/novo/${escolha.value}?texto=${encodeURIComponent(texto)}&enviar=1`);
    },
  }, campo, escolha, h("button", { class: "botao primario", type: "submit" }, "Perguntar"));

  function liberar(agentes) {
    const usaveis = agentes.filter(agenteUsavel).sort((a, b) => Number(daPlataforma(b)) - Number(daPlataforma(a)));
    escolha.replaceChildren(...usaveis.map((a) => h("option", { value: a.id }, a.nome)));
    form.hidden = !usaveis.length;
  }
  return { form, liberar };
}

/** Quatro frases curtas no lugar dos quatro cartões de números: agentes, conversas, gasto do mês e alertas. */
function frasesDoResumo(agentes, conversas, alertas, uso) {
  const disponiveis = agentes.filter((a) => a.ativo).length;
  const criados = agentes.filter((a) => a.relacao === "dono").length;
  const plural = (n, singular, pluralizado) => `${formatar.numero(n)} ${n === 1 ? singular : pluralizado}`;
  const fracao = uso?.limite ? uso.gasto / uso.limite : 0;
  const tomDoGasto = fracao >= 1 ? "erro" : fracao >= 0.8 ? "aviso" : null;
  const tomDosAlertas = alertas.some((a) => a.nivel === "erro") ? "erro" : alertas.length ? "aviso" : null;

  const frases = [
    h("span", {}, `${plural(disponiveis, "agente disponível", "agentes disponíveis")}${criados ? `, ${plural(criados, "criado", "criados")} por você` : ""}.`),
    conversas.length
      ? h("span", {}, h("a", { href: "#/chat" }, plural(conversas.length, "conversa", "conversas")), `, a última ${formatar.relativo(conversas[0].atualizada_em)}.`)
      : h("span", {}, "Nenhuma conversa ainda."),
  ];
  if (uso?.limite) {
    frases.push(h("span", { class: tomDoGasto ? `tom-${tomDoGasto}` : null }, `Gasto do mês: ${formatar.moeda(uso.gasto)} de ${formatar.moeda(uso.limite)} (${formatar.pct(fracao)}, preço simulado).`));
  }
  frases.push(alertas.length
    ? h("span", { class: tomDosAlertas ? `tom-${tomDosAlertas}` : null }, h("a", { href: "#/monitoramento" }, plural(alertas.length, "alerta", "alertas")), " no Monitoramento.")
    : h("span", {}, "Nenhum alerta."));
  return frases.flatMap((frase, i) => (i ? [" ", frase] : [frase]));
}

/** Uma conversa em duas linhas: título e, abaixo, o agente com o tempo. Conversa de automação leva o ícone de relógio. */
export function itemConversa(c, atual = null) {
  const automatica = c.origem === "automacao";
  return h("a", { class: "item-conversa", href: `#/chat/${c.id}`, "aria-current": c.id === atual ? "page" : null },
    h("span", { class: `icone-conversa ${automatica ? "automatica" : ""}`, "aria-hidden": "true" }, icone(automatica ? "automacao" : "chat")),
    h("span", { class: "textos-conversa" },
      h("span", { class: "titulo" }, c.titulo || "Nova conversa"),
      h("span", { class: "texto-3" }, `${automatica ? "Automática · " : ""}${c.agente.nome} · ${formatar.relativo(c.atualizada_em)}`),
    ),
  );
}

/** Linha de agente: monograma, nome com selos, objetivo e, à direita, as ações que a pessoa pode fazer. */
function linhaAgente(a, ir) {
  const ferramentas = a.ferramentas.length;
  const origem = daPlataforma(a) ? "Da plataforma" : ROTULOS.relacao[a.relacao] ?? a.relacao;
  const detalhes = [
    daPlataforma(a) ? null : ROTULOS.area[a.area] ?? a.area,
    `${ferramentas} ${ferramentas === 1 ? "ferramenta" : "ferramentas"}`,
    `dono: ${a.dono.nome}`,
  ].filter(Boolean).join(" · ");
  return h("li", { class: `linha-agente ${a.ativo ? "" : "inativo"}` },
    h("span", { class: "monograma", "aria-hidden": "true" }, a.nome.trim()[0]?.toUpperCase() ?? "?"),
    h("div", { class: "textos-agente" },
      h("div", { class: "nome-agente" },
        h("h3", {}, a.nome),
        h("span", { class: `selo ${a.relacao === "dono" ? "ok" : ""}` }, origem),
        a.ativo ? null : h("span", { class: "selo aviso" }, "Desativado"),
      ),
      h("p", { class: "objetivo-agente" }, a.objetivo),
      h("div", { class: "texto-3 detalhes-agente", title: a.ferramentas.join(", ") }, detalhes),
    ),
    h("div", { class: "acoes-agente" },
      a.ativo && a.acoes.includes("EDITAR")
        ? h("button", { class: "botao fantasma pequeno", type: "button", onclick: () => ir(`criar/agente/${a.id}`) }, icone("editar"), "Editar")
        : null,
      a.acoes.includes("EXECUTAR")
        ? h("button", { class: "botao primario pequeno", type: "button", onclick: () => ir(`chat/novo/${a.id}`) }, "Conversar")
        : h("span", { class: "texto-3" }, "Só consulta"),
    ),
  );
}

function painelGestor() {
  return h("section", { class: "cartao" },
    vazio("usuarios", "Gestão de acessos",
      "Seu perfil atribui e remove perfis de outras pessoas (nunca o próprio). A tela de gestão de perfis chega na Sprint 3.",
    ),
  );
}
