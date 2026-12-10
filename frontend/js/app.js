// Ponto de entrada: rotas por hash, barra lateral e sessão.
//
// Rotas:
//   #/login                     tela de login (pede o link de acesso por e-mail)
//   #/login?token=<token>       volta do link do e-mail: o token sai da barra de endereço na hora e vira a sessão
//   #/painel                    Painel inicial (agentes e resumo)
//   #/chat                      lista de conversas
//   #/chat/<conversaId>         uma conversa
//   #/chat/novo/<agenteId>      abre conversa nova com o agente (?texto=... já deixa o texto na caixa de mensagem, sem enviar)
//   #/criar                     criação guiada de agentes
//   #/criar/<rascunhoId>        continua um rascunho
//   #/monitoramento             custos, desempenho e alertas
//   #/acessos                   gestão de acessos: atribuir e remover perfis (só o Gestor de acessos)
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
import { abrirDialogo } from "./telas/dialogo.js";
import { medidorGasto, avisoDeLimite, linhaDeTema } from "./telas/componentes.js";
import { aplicarTema } from "./tema.js";
import { telaLogin } from "./telas/login.js";
import { telaPainel } from "./telas/painel.js";
import { telaChat } from "./telas/chat.js";
import { telaCriacao } from "./telas/criacao.js";
import { telaMonitoramento } from "./telas/monitoramento.js";
import { telaConectores } from "./telas/conectores.js";
import { telaAutomacoes, usaAutomacoes } from "./telas/automacoes.js";
import { telaAcessos } from "./telas/acessos.js";

aplicarTema();
const raiz = document.getElementById("app");
let limparTelaAnterior = null;

// `separado` abre um grupo novo na barra lateral; `secundario` vai para "Mais" no celular.
const NAVEGACAO = [
  { rota: "painel", rotulo: "Início", icone: "painel" },
  { rota: "chat", rotulo: "Conversas", icone: "chat" },
  { rota: "acessos", rotulo: "Acessos", icone: "usuarios", esconder: (u) => u.perfil !== "GestorDeAcessos" },
  { rota: "automacoes", rotulo: "Automações", icone: "automacao", esconder: (u) => !usaAutomacoes(u), selo: "selo-automacoes" },
  { rota: "criar", rotulo: "Criar agente", icone: "criar", esconder: (u) => u.perfil === "GestorDeAcessos", separado: true },
  { rota: "conectores", rotulo: "Conectores", icone: "conectores", esconder: (u) => u.perfil === "GestorDeAcessos", secundario: true },
  { rota: "monitoramento", rotulo: "Monitoramento", icone: "monitor", esconder: (u) => u.perfil === "GestorDeAcessos", secundario: true },
];

const TELAS = {
  painel: telaPainel, chat: telaChat, criar: telaCriacao, monitoramento: telaMonitoramento, conectores: telaConectores, automacoes: telaAutomacoes, acessos: telaAcessos,
};

const INTERVALO_DO_SELO_MS = 60000;
let temporizadorDoSelo = null;
let rotaDaTela = null;

export function ir(rota) {
  if (location.hash === `#/${rota}`) roteador();
  else location.hash = `#/${rota}`;
}

/** Atualiza o perfil (ex.: gasto do mês depois de uma mensagem) e o uso do mês na barra lateral. */
export async function atualizarUsuario() {
  try {
    sessao.usuario = await api.me();
    desenharUsoDoMes();
  } catch {
    // a tela atual mostra o próprio erro
  }
}

const podeVerUso = () => sessao.usuario?.perfil !== "GestorDeAcessos";

/**
 * O uso do mês fica sempre visível na barra lateral (âmbar a partir de 80%, vermelho em 100%).
 * Só em 100% aparece o aviso por extenso: no topo da tela, ou em cima da caixa de mensagem quando a tela é a conversa.
 */
function desenharUsoDoMes() {
  const uso = sessao.usuario?.uso_mes;
  const lugarDoUso = document.getElementById("uso-mes");
  if (lugarDoUso) {
    limpar(lugarDoUso);
    if (uso?.limite) {
      const fracao = uso.gasto / uso.limite;
      const situacao = fracao >= 1 ? ["erro", "Limite atingido"] : fracao >= CONFIG.AVISO_GASTO ? ["aviso", "Perto do limite"] : null;
      lugarDoUso.append(
        h("div", { class: "uso-topo" }, h("span", {}, "Uso do mês"), h("strong", {}, formatar.pct(fracao))),
        medidorGasto(uso.gasto, uso.limite),
        h("div", { class: "uso-rodape" },
          h("span", { class: "uso-valores" }, `${formatar.moeda(uso.gasto)} de ${formatar.moeda(uso.limite)}`),
          situacao ? h("span", { class: `uso-situacao ${situacao[0]}` }, situacao[1]) : null,
        ),
      );
    }
  }

  const lugarDoAviso = document.getElementById("faixa-gasto");
  if (!lugarDoAviso) return;
  limpar(lugarDoAviso);
  if (rotaDaTela === "chat") return;
  const aviso = avisoDeLimite(uso, { verUso: podeVerUso() });
  if (aviso) lugarDoAviso.append(h("div", { class: "faixa-limite" }, aviso));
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

/** Pergunta antes de apagar o que foi criado na demonstração (usa o diálogo acessível, não o confirm do navegador). */
function pedirReinicioDaDemo() {
  const dialogo = abrirDialogo({
    titulo: "Reiniciar a demonstração?",
    conteudo: h("div", { class: "formulario-dialogo" },
      h("p", { class: "texto-2" }, "As conversas e os agentes criados nesta demonstração serão apagados deste navegador."),
      h("div", { class: "linha acoes-dialogo" },
        h("button", { class: "botao fantasma", type: "button", "data-foco-inicial": "", onclick: () => dialogo.fechar() }, "Cancelar"),
        h("button", {
          class: "botao primario", type: "button",
          onclick: async () => {
            (await import("./mock/servidor.js")).reiniciarMock();
            location.reload();
          },
        }, "Apagar e reiniciar"),
      ),
    ),
  });
}

/** Botão "Mais" do celular: guarda os destinos que não cabem na barra de baixo. No computador fica escondido. */
function menuMais(secundarios, rotaAtual) {
  const painel = h("div", { class: "mais-painel", id: "mais-painel", hidden: true },
    secundarios.map((n) => h("a", { href: `#/${n.rota}`, "aria-current": rotaAtual === n.rota ? "page" : null }, icone(n.icone), n.rotulo)),
    linhaDeTema(),
  );
  const paginaDentro = secundarios.some((n) => n.rota === rotaAtual);
  const botao = h("button", {
    class: `mais-botao ${paginaDentro ? "ativo" : ""}`, type: "button", "aria-current": paginaDentro ? "page" : null,
    "aria-expanded": "false", "aria-controls": "mais-painel",
    onclick: () => {
      painel.hidden = !painel.hidden;
      botao.setAttribute("aria-expanded", String(!painel.hidden));
    },
  }, icone("reticencias"), "Mais");
  return h("div", { class: "mais" }, botao, painel);
}

function fecharMenuMais() {
  const painel = document.getElementById("mais-painel");
  if (!painel || painel.hidden) return false;
  painel.hidden = true;
  document.querySelector(".mais-botao")?.setAttribute("aria-expanded", "false");
  return true;
}

function barraLateral(usuario, rotaAtual) {
  const visiveis = NAVEGACAO.filter((n) => !n.esconder?.(usuario));
  const secundarios = visiveis.filter((n) => n.secundario);
  const nav = h("nav", { class: "nav", "aria-label": "Principal" },
    visiveis.map((n) =>
      h("a", {
        href: `#/${n.rota}`, class: [n.separado ? "separado" : "", n.secundario ? "secundario" : ""].join(" ").trim() || null,
        "aria-current": rotaAtual === n.rota ? "page" : null,
      },
        icone(n.icone), n.rotulo,
        n.selo ? h("span", { class: "contador-nav", id: n.selo, hidden: true }) : null,
      ),
    ),
    secundarios.length ? menuMais(secundarios, rotaAtual) : null,
  );

  const seloMock = CONFIG.MOCK
    ? h("div", { class: "selo-mock" },
        "Modo demonstração: dados simulados no navegador. ",
        h("button", { type: "button", onclick: pedirReinicioDaDemo }, "Reiniciar demo"),
      )
    : null;

  return h("aside", { class: "lateral" },
    h("a", { class: "logo", href: "#/painel", "aria-label": "Stonelab, ir para o Início" },
      logoMarca(),
      h("span", { class: "logo-texto" }, "stone", h("span", {}, "lab")),
    ),
    nav,
    h("div", { class: "lateral-rodape" },
      h("div", { class: "uso-mes", id: "uso-mes" }),
      seloMock,
      linhaDeTema(),
      h("div", { class: "cartao-usuario" },
        h("div", { class: "avatar", "aria-hidden": "true" }, iniciais(usuario.nome)),
        h("div", { class: "textos" },
          h("div", { class: "nome" }, usuario.nome),
          h("div", { class: "perfil" }, [ROTULOS.perfil[usuario.perfil] ?? usuario.perfil, usuario.area ? ROTULOS.area[usuario.area] ?? usuario.area : null].filter(Boolean).join(" · ")),
        ),
        h("button", { class: "botao-sair", type: "button", onclick: sair, title: "Sair", "aria-label": "Sair" }, icone("sair")),
      ),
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

  // Link de acesso: o token sai da barra de endereço (e do histórico) antes de qualquer outra coisa.
  let tokenDoLink = null;
  if (rota === "login" && consulta.has("token")) {
    tokenDoLink = consulta.get("token");
    history.replaceState(null, "", "#/login");
  }

  if (!sessao.token) {
    const tela = telaLogin({ aoEntrar: () => ir("painel"), tokenDoLink });
    limpar(raiz).append(tela.elemento);
    limparTelaAnterior = tela.limpar;
    document.title = "Entrar · Stonelab";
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
  rotaDaTela = rota;
  desenharUsoDoMes();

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
document.addEventListener("click", (evento) => {
  if (!evento.target.closest?.(".mais")) fecharMenuMais();
});
document.addEventListener("focusin", (evento) => {
  if (!evento.target.closest?.(".mais")) fecharMenuMais();
});
document.addEventListener("keydown", (evento) => {
  if (evento.key === "Escape" && fecharMenuMais()) document.querySelector(".mais-botao")?.focus();
});
roteador();
