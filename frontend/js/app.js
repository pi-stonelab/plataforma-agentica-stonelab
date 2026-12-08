// Ponto de entrada: rotas por hash, barra lateral e sessão.
//
// Rotas:
//   #/login                     tela de login
//   #/painel                    Painel inicial (agentes e resumo)
//   #/chat                      lista de conversas
//   #/chat/<conversaId>         uma conversa
//   #/chat/novo/<agenteId>      abre conversa nova com o agente (?texto=... já deixa o texto na caixa de mensagem, sem enviar)
//   #/criar                     criação guiada de agentes
//   #/criar/<rascunhoId>        continua um rascunho
//   #/monitoramento             custos, desempenho e alertas
//   #/conectores                contas externas de cada pessoa e integrações da plataforma
//   #/automacoes                agentes que rodam sozinhos numa agenda, e o que espera a resposta da pessoa
//   #/automacoes/nova           nova automação pelo formulário (?sugestao=<id> chega preenchido)
//   #/automacoes/<id>           detalhe e histórico; #/automacoes/<id>/editar edita
//   #/conectores?conectado=<conta> ou ?erro=<código>   volta do login no serviço (o back-end redireciona para cá)

import { api, quandoSessaoExpirar, ErroApi } from "./api.js";
import { CONFIG } from "./config.js";
import { sessao } from "./sessao.js";
import { h, limpar, iniciais, ROTULOS, formatar } from "./util.js";
import { icone, logoMarca } from "./icones.js";
import { telaLogin } from "./telas/login.js";
import { telaPainel } from "./telas/painel.js";
import { telaChat } from "./telas/chat.js";
import { telaCriacao } from "./telas/criacao.js";
import { telaMonitoramento } from "./telas/monitoramento.js";
import { telaConectores } from "./telas/conectores.js";
import { telaAutomacoes, usaAutomacoes } from "./telas/automacoes.js";

const raiz = document.getElementById("app");
let limparTelaAnterior = null;

const NAVEGACAO = [
  { rota: "painel", rotulo: "Painel", icone: "painel" },
  { rota: "chat", rotulo: "Chat", icone: "chat" },
  { rota: "criar", rotulo: "Criar agente", icone: "criar", esconder: (u) => u.perfil === "GestorDeAcessos" },
  { rota: "monitoramento", rotulo: "Monitoramento", icone: "monitor", esconder: (u) => u.perfil === "GestorDeAcessos" },
  { rota: "conectores", rotulo: "Conectores", icone: "conectores", esconder: (u) => u.perfil === "GestorDeAcessos" },
  { rota: "automacoes", rotulo: "Automações", icone: "automacao", esconder: (u) => !usaAutomacoes(u), selo: "selo-automacoes" },
];

const TELAS = {
  painel: telaPainel, chat: telaChat, criar: telaCriacao, monitoramento: telaMonitoramento, conectores: telaConectores, automacoes: telaAutomacoes,
};

const INTERVALO_DO_SELO_MS = 60000;
let temporizadorDoSelo = null;

export function ir(rota) {
  if (location.hash === `#/${rota}`) roteador();
  else location.hash = `#/${rota}`;
}

/** Atualiza o perfil (ex.: gasto do mês depois de uma mensagem) e a faixa de aviso. */
export async function atualizarUsuario() {
  try {
    sessao.usuario = await api.me();
    desenharFaixaGasto();
  } catch {
    // a tela atual mostra o próprio erro
  }
}

function desenharFaixaGasto() {
  const lugar = document.getElementById("faixa-gasto");
  if (!lugar) return;
  limpar(lugar);
  const uso = sessao.usuario?.uso_mes;
  if (!uso?.limite) return;
  const fracao = uso.gasto / uso.limite;
  if (fracao < CONFIG.AVISO_GASTO) return;
  const estourou = fracao >= 1;
  lugar.append(
    h("div", { class: `faixa ${estourou ? "erro" : "aviso"}`, role: "status" },
      icone("alerta"),
      h("span", {},
        estourou
          ? `Você atingiu o limite de gasto do mês (${formatar.moeda(uso.gasto)} de ${formatar.moeda(uso.limite)}). Novas mensagens precisam de aprovação do seu gestor.`
          : `Você já usou ${formatar.pct(fracao)} do seu limite do mês (${formatar.moeda(uso.gasto)} de ${formatar.moeda(uso.limite)}). Ao chegar em 100%, novas mensagens precisam de aprovação do gestor.`,
      ),
    ),
  );
}

/** Conta o que espera resposta nas automações e mostra o número no item da barra lateral. */
export async function atualizarSelo() {
  if (!sessao.token || !usaAutomacoes(sessao.usuario)) return;
  let total = 0;
  try {
    total = (await api.pendenciasAutomacoes()).total;
  } catch {
    // sem o número, o selo some e a tela mostra o próprio erro
  }
  const selo = document.getElementById("selo-automacoes");
  if (!selo) return;
  selo.hidden = total === 0;
  selo.replaceChildren(
    h("span", { "aria-hidden": "true" }, total > 9 ? "9+" : String(total)),
    h("span", { class: "sr" }, ` ${total} aguardando você`),
  );
}

function manterSeloAtualizado() {
  if (temporizadorDoSelo) return;
  temporizadorDoSelo = setInterval(() => {
    if (sessao.token) atualizarSelo();
    else pararSelo();
  }, INTERVALO_DO_SELO_MS);
}

function pararSelo() {
  clearInterval(temporizadorDoSelo);
  temporizadorDoSelo = null;
}

function barraLateral(usuario, rotaAtual) {
  const nav = h("nav", { class: "nav", "aria-label": "Principal" },
    NAVEGACAO.filter((n) => !n.esconder?.(usuario)).map((n) =>
      h("a", { href: `#/${n.rota}`, "aria-current": rotaAtual === n.rota ? "page" : null },
        icone(n.icone), n.rotulo,
        n.selo ? h("span", { class: "contador-nav", id: n.selo, hidden: true }) : null,
      ),
    ),
  );

  const seloMock = CONFIG.MOCK
    ? h("div", { class: "selo-mock" },
        "Modo demonstração: dados simulados no navegador. ",
        h("button", {
          type: "button",
          onclick: async () => {
            if (!confirm("Apagar conversas e agentes criados na demonstração?")) return;
            (await import("./mock/servidor.js")).reiniciarMock();
            location.reload();
          },
        }, "Reiniciar demo"),
      )
    : null;

  return h("aside", { class: "lateral" },
    h("a", { class: "logo", href: "#/painel" },
      logoMarca(),
      h("span", {}, h("span", { class: "logo-texto" }, "stone", h("span", {}, "lab")), h("span", { class: "logo-sub" }, "Plataforma agêntica")),
    ),
    nav,
    h("div", { class: "lateral-rodape" },
      seloMock,
      h("div", { class: "cartao-usuario" },
        h("div", { class: "avatar", "aria-hidden": "true" }, iniciais(usuario.nome)),
        h("div", { class: "textos" },
          h("div", { class: "nome" }, usuario.nome),
          h("div", { class: "perfil" }, `${ROTULOS.perfil[usuario.perfil] ?? usuario.perfil} · ${ROTULOS.area[usuario.area] ?? usuario.area}`),
        ),
      ),
      h("button", { class: "botao-sair", type: "button", onclick: sair, title: "Sair" }, icone("sair"), h("span", { class: "sr" }, "Sair")),
    ),
  );
}

function sair() {
  pararSelo();
  sessao.sair();
  ir("login");
}

async function roteador() {
  limparTelaAnterior?.();
  limparTelaAnterior = null;

  const [caminho, busca = ""] = location.hash.replace(/^#\/?/, "").split("?");
  const [rota = "painel", ...resto] = caminho.split("/").filter(Boolean);
  const consulta = new URLSearchParams(busca);

  if (!sessao.token) {
    limpar(raiz).append(telaLogin({ aoEntrar: () => ir("painel") }));
    if (rota !== "login") history.replaceState(null, "", "#/login");
    return;
  }
  if (rota === "login") return ir("painel");

  if (!sessao.usuario) {
    limpar(raiz).append(h("div", { class: "carregando" }, h("span", { class: "girando" }), "Carregando seu perfil…"));
    try {
      sessao.usuario = await api.me();
    } catch (erro) {
      if (erro instanceof ErroApi && erro.status === 401) return;
      limpar(raiz).append(
        h("div", { class: "conteudo" }, h("div", { class: "erro-caixa" }, erro.message), h("button", { class: "botao", onclick: () => roteador() }, "Tentar de novo")),
      );
      return;
    }
  }

  const usuario = sessao.usuario;
  const item = NAVEGACAO.find((n) => n.rota === rota);
  if (!TELAS[rota] || item?.esconder?.(usuario)) return ir("painel");

  const principal = h("main", { class: "principal", id: "principal" });
  limpar(raiz).append(h("div", { class: "estrutura" }, barraLateral(usuario, rota), principal));
  document.querySelector('.nav [aria-current="page"]')?.scrollIntoView({ inline: "center", block: "nearest" });
  principal.append(h("div", { id: "faixa-gasto" }));
  desenharFaixaGasto();

  const tela = TELAS[rota]({ usuario, parametros: resto, consulta, ir, atualizarUsuario, atualizarSelo });
  principal.append(tela.elemento ?? tela);
  limparTelaAnterior = tela.limpar ?? null;
  document.title = `${item?.rotulo ?? "Stonelab"} · Stonelab`;
  atualizarSelo();
  manterSeloAtualizado();
}

quandoSessaoExpirar(() => {
  pararSelo();
  sessao.sair();
  ir("login");
});
window.addEventListener("hashchange", roteador);
roteador();
