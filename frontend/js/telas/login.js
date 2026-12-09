// Tela de login por link (magic link), sem senha.
//
// 1. A pessoa digita o e-mail: POST /auth/link. A resposta é a mesma para e-mail cadastrado ou não.
// 2. "Verifique seu e-mail": mostra o endereço, deixa reenviar (com espera visível) e trocar o e-mail.
// 3. O link do e-mail abre #/login?token=...; o app.js tira o token da barra de endereço e passa para cá
//    (tokenDoLink). POST /auth/link/entrar troca o token do link pelo token da sessão; depois o app chama GET /me.
// 4. Link vencido ou já usado: diz o que fazer e oferece pedir outro.
import { api } from "../api.js";
import { CONFIG } from "../config.js";
import { sessao } from "../sessao.js";
import { h, iniciais, ROTULOS } from "../util.js";
import { icone } from "../icones.js";
import { carregando, caixaErro } from "./componentes.js";

const ESPERA_PARA_REENVIAR_S = 60;
const VALIDADE_PADRAO_MIN = 15;

export function telaLogin({ aoEntrar, tokenDoLink = null }) {
  const forma = h("section", { class: "login-forma" });
  let temporizador = null;

  function mostrar(caixa) {
    clearInterval(temporizador);
    forma.replaceChildren(caixa);
    // Leitor de tela: a cada etapa nova, o foco vai para o título dela.
    caixa.querySelector("h1")?.focus();
  }

  function titulo(texto, subtitulo) {
    return h("div", {}, h("h1", { tabindex: "-1" }, texto), subtitulo ? h("p", { class: "texto-2" }, subtitulo) : null);
  }

  // ---------- 1. pedir o link ----------
  function pedirEmail(emailAnterior = "") {
    const erro = h("div", { class: "erro-caixa", role: "alert", hidden: true });
    const email = h("input", {
      class: "entrada", id: "email", type: "email", autocomplete: "username", inputmode: "email",
      required: true, placeholder: "voce@stonelab.test",
    });
    email.value = emailAnterior;
    const botao = h("button", { class: "botao primario", type: "submit" }, "Enviar link de acesso");

    async function enviar(evento) {
      evento.preventDefault();
      const endereco = email.value.trim();
      erro.hidden = true;
      botao.disabled = true;
      botao.textContent = "Enviando…";
      try {
        const resposta = await api.pedirLink(endereco);
        verificarEmail(endereco, resposta?.validade_minutos);
      } catch (e) {
        erro.textContent = e.message;
        erro.hidden = false;
        botao.disabled = false;
        botao.textContent = "Enviar link de acesso";
      }
    }

    mostrar(h("form", { class: "login-caixa", onsubmit: enviar },
      titulo("Entrar", "Digite seu e-mail corporativo. Enviamos um link para você entrar, sem senha."),
      erro,
      h("div", { class: "campo" }, h("label", { for: "email" }, "E-mail"), email),
      botao,
      CONFIG.MOCK ? contasDeDemonstracao(email) : null,
    ));
  }

  // ---------- 2. verifique seu e-mail ----------
  function verificarEmail(endereco, validade = VALIDADE_PADRAO_MIN) {
    const aviso = h("p", { class: "texto-2", role: "status" });
    const erro = h("div", { class: "erro-caixa", role: "alert", hidden: true });
    const reenviar = h("button", { class: "botao", type: "button", onclick: pedirDeNovo });

    function esperar() {
      let restante = ESPERA_PARA_REENVIAR_S;
      reenviar.disabled = true;
      reenviar.textContent = `Reenviar em ${restante} s`;
      clearInterval(temporizador);
      temporizador = setInterval(() => {
        restante -= 1;
        if (restante > 0) {
          reenviar.textContent = `Reenviar em ${restante} s`;
          return;
        }
        clearInterval(temporizador);
        reenviar.disabled = false;
        reenviar.textContent = "Reenviar link";
      }, 1000);
    }

    async function pedirDeNovo() {
      erro.hidden = true;
      aviso.textContent = "";
      reenviar.disabled = true;
      reenviar.textContent = "Enviando…";
      try {
        await api.pedirLink(endereco);
        aviso.textContent = "Link reenviado. O anterior continua valendo até vencer.";
        esperar();
      } catch (e) {
        erro.textContent = e.message;
        erro.hidden = false;
        reenviar.disabled = false;
        reenviar.textContent = "Reenviar link";
      }
    }

    mostrar(h("div", { class: "login-caixa" },
      h("div", {},
        h("h1", { tabindex: "-1" }, "Verifique seu e-mail"),
        h("p", { class: "texto-2" },
          "Se ", h("strong", {}, endereco), " tiver uma conta, enviamos um link para entrar. ",
          `Ele vale por ${validade} minutos e só funciona uma vez.`,
        ),
      ),
      h("p", { class: "texto-3" }, "Não chegou? Confira a caixa de spam ou peça de novo."),
      aviso,
      erro,
      reenviar,
      h("button", { class: "botao fantasma", type: "button", onclick: () => pedirEmail(endereco) }, "Usar outro e-mail"),
      CONFIG.MOCK ? emailDeDemonstracao(endereco) : null,
    ));
    esperar();
  }

  // ---------- 3. entrar com o link ----------
  async function trocarToken(token) {
    mostrar(h("div", { class: "login-caixa" }, titulo("Entrando"), carregando("Conferindo o link…")));
    try {
      const resposta = await api.entrarComLink(token);
      sessao.token = resposta.token;
      sessao.usuario = null;
      aoEntrar();
    } catch (e) {
      if (e.status === 401) linkInvalido();
      else naoEntrou(e, token);
    }
  }

  /** Falha que não é do link (rede, diretório fora do ar): o link continua valendo, dá para tentar de novo. */
  function naoEntrou(erro, token) {
    mostrar(h("div", { class: "login-caixa" },
      titulo("Não foi possível entrar agora"),
      caixaErro(erro, () => trocarToken(token)),
      h("button", { class: "botao fantasma", type: "button", onclick: () => pedirEmail() }, "Pedir outro link"),
    ));
  }

  // ---------- 4. link vencido ou já usado ----------
  function linkInvalido() {
    mostrar(h("div", { class: "login-caixa" },
      titulo("Este link não vale mais"),
      h("div", { class: "erro-caixa", role: "alert" }, "O link venceu ou já foi usado."),
      h("p", { class: "texto-2" }, "Cada link vale por alguns minutos e entra uma vez só. Peça um novo para entrar."),
      h("button", { class: "botao primario", type: "button", onclick: () => pedirEmail() }, "Pedir outro link"),
    ));
  }

  if (tokenDoLink) trocarToken(tokenDoLink);
  else pedirEmail();

  const tela = h("div", { class: "login" },
    h("section", { class: "login-marca" },
      h("div", {},
        h("div", { class: "logo-texto" }, "stone", h("span", { style: { color: "var(--marca)" } }, "lab")),
        h("h2", {}, "Agentes de IA com governança, para Atendimento e Financeiro."),
        h("p", {}, "Crie e use agentes sem programar. O acesso é conferido pelo seu perfil, e cada ação fica registrada."),
      ),
      h("ul", {},
        h("li", {}, icone("escudo"), h("span", {}, "Modelo local: os dados não saem da Stone.")),
        h("li", {}, icone("cadeado"), h("span", {}, "Permissão conferida duas vezes: no pedido e na ferramenta.")),
        h("li", {}, icone("moeda"), h("span", {}, "Limite de gasto por pessoa, com aviso em 80%.")),
      ),
      h("p", { class: "texto-3" }, "Projeto BIA1102 · PUC-Rio · somente dados sintéticos"),
    ),
    forma,
  );
  return { elemento: tela, limpar: () => clearInterval(temporizador) };
}

// ---------- só no modo demonstração ----------
function contasDeDemonstracao(email) {
  const lista = h("div", { class: "contas-demo" }, h("p", { class: "texto-3" }, "Carregando contas de demonstração…"));
  import("../mock/dados.js").then(({ USUARIOS }) => {
    lista.replaceChildren(
      h("p", { class: "texto-3" }, "Modo demonstração. Clique em uma conta para pedir o link dela:"),
      ...USUARIOS.map((u) =>
        h("button", {
          type: "button",
          class: "conta-demo",
          onclick: () => {
            email.value = u.email;
            email.form.requestSubmit();
          },
        },
          h("span", { class: "avatar", "aria-hidden": "true" }, iniciais(u.nome)),
          h("span", {},
            h("strong", {}, u.nome), h("br"),
            h("span", { class: "texto-3" }, `${ROTULOS.perfil[u.perfil]} · ${ROTULOS.area[u.area]}`),
          ),
        ),
      ),
    );
  });
  return lista;
}

/** No modo demonstração não há e-mail de verdade: este botão faz o papel de abrir o link que chegou. */
function emailDeDemonstracao(endereco) {
  const lugar = h("div", { class: "contas-demo" });
  const botao = h("button", {
    class: "botao", type: "button",
    onclick: async () => {
      const { linkDaDemonstracao } = await import("../mock/servidor.js");
      const token = linkDaDemonstracao(endereco);
      if (token) {
        location.hash = `/login?token=${encodeURIComponent(token)}`;
        return;
      }
      lugar.replaceChildren(h("p", { class: "texto-3", role: "status" }, "Nenhum e-mail foi enviado: este endereço não tem conta na demonstração."));
    },
  }, icone("enviar"), "Abrir o e-mail da demonstração");
  lugar.append(h("p", { class: "texto-3" }, "Modo demonstração: o e-mail não sai do navegador."), botao);
  return lugar;
}
