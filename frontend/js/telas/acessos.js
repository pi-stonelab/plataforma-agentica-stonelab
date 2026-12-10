// Acessos: o Gestor de acessos atribui e remove o perfil de cada pessoa e cria contas novas. Rotas: GET e POST /acessos,
// PUT e DELETE /acessos/{id} (CONTRATO_API.md, 6.8). Quem decide é o back-end: a tela só mostra o que ele devolve em
// `perfis_possiveis` e `perfis_para_conta_nova` e nunca oferece mudar o próprio perfil (o back-end também recusa).
import { api } from "../api.js";
import { h, iniciais, ROTULOS } from "../util.js";
import { icone } from "../icones.js";
import { carregando, caixaErro, vazio } from "./componentes.js";
import { abrirDialogo } from "./dialogo.js";

// Perfis que administram a plataforma: a confirmação pede atenção redobrada.
const PERFIS_DE_ADMINISTRACAO = ["AdminGlobal", "GestorDeAcessos"];
const normalizar = (texto) => String(texto ?? "").normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
const rotuloDoPerfil = (perfil) => ROTULOS.perfil[perfil] ?? perfil;
const primeiroNome = (nome) => String(nome).split(" ")[0];

export function telaAcessos() {
  const estado = { pessoas: null, perfisNovos: [], busca: "", ocupado: null };
  const aviso = h("div", {});
  const lista = h("section", { class: "cartao lista-acessos-cartao", "aria-labelledby": "titulo-pessoas" }, carregando("Carregando pessoas…"));
  const contagem = h("span", { class: "texto-3" });

  const elemento = h("div", { class: "conteudo" },
    h("header", { class: "cabecalho-tela" },
      h("div", {},
        h("h1", {}, "Acessos"),
        h("p", { class: "sub" }, "Atribua ou remova o perfil de cada pessoa. A mudança vale na hora e fica registrada na auditoria."),
      ),
      h("div", { class: "linha" },
        h("input", {
          class: "entrada busca-conector", type: "search", placeholder: "Buscar pessoa", "aria-label": "Buscar por nome ou e-mail",
          oninput: (e) => { estado.busca = normalizar(e.target.value.trim()); if (estado.pessoas) desenhar(); },
        }),
        h("button", { class: "botao primario", type: "button", onclick: () => abrirContaNova() }, icone("mais"), "Nova conta"),
      ),
    ),
    aviso,
    lista,
    h("p", { class: "texto-3" }, "O perfil decide o que a pessoa faz com agentes. Os dados de lojista que ela vê continuam vindo do cargo."),
  );

  // ---------- avisos ----------
  function mostrarAviso(tipo, texto) {
    aviso.replaceChildren(
      h("div", { class: `retorno-conector ${tipo}`, role: tipo === "erro" ? "alert" : "status" },
        icone(tipo === "erro" ? "erro" : "check"),
        h("span", {}, texto),
        h("button", { class: "botao fantasma pequeno", type: "button", "aria-label": "Fechar aviso", onclick: () => aviso.replaceChildren() }, icone("x")),
      ),
    );
  }

  // ---------- dados ----------
  async function carregar() {
    lista.replaceChildren(carregando("Carregando pessoas…"));
    try {
      const resposta = await api.acessos();
      estado.pessoas = resposta.pessoas;
      estado.perfisNovos = resposta.perfis_para_conta_nova ?? [];
      desenhar();
    } catch (erro) {
      lista.replaceChildren(caixaErro(erro, carregar));
    }
  }

  function trocarPessoa(nova) {
    estado.pessoas = estado.pessoas.map((p) => (p.id === nova.id ? nova : p));
  }

  async function executar(pessoa, acao, sucesso) {
    estado.ocupado = pessoa.id;
    desenhar();
    try {
      const nova = await acao();
      trocarPessoa(nova);
      mostrarAviso("ok", sucesso(nova));
    } catch (erro) {
      mostrarAviso("erro", erro.message);
    } finally {
      estado.ocupado = null;
      desenhar();
      document.getElementById(`perfil-${pessoa.id}`)?.focus();
    }
  }

  // ---------- confirmações ----------
  function confirmarMudanca(pessoa, novoPerfil, seletor) {
    const de = pessoa.perfil ? rotuloDoPerfil(pessoa.perfil) : "sem acesso";
    const para = rotuloDoPerfil(novoPerfil);
    let confirmou = false;
    const dialogo = abrirDialogo({
      titulo: pessoa.perfil ? "Mudar o perfil?" : "Devolver o acesso?",
      aoFechar: () => { if (!confirmou) seletor.value = pessoa.perfil ?? ""; },
      conteudo: h("div", { class: "formulario-dialogo" },
        h("p", {}, h("strong", {}, pessoa.nome), ` passa de ${de} para ${para}.`),
        h("p", { class: "texto-2" }, "Vale no próximo clique dessa pessoa na plataforma e fica registrado na auditoria."),
        PERFIS_DE_ADMINISTRACAO.includes(novoPerfil)
          ? h("div", { class: "aviso-pausa" }, icone("alerta"), h("span", {}, `${para} administra a plataforma. Confira se é a pessoa certa.`))
          : null,
        h("div", { class: "linha acoes-dialogo" },
          h("button", { class: "botao fantasma", type: "button", "data-foco-inicial": "", onclick: () => dialogo.fechar() }, "Cancelar"),
          h("button", {
            class: "botao primario", type: "button",
            onclick: () => {
              confirmou = true;
              dialogo.fechar();
              executar(pessoa, () => api.atribuirPerfil(pessoa.id, novoPerfil), (nova) => `${primeiroNome(nova.nome)} agora é ${rotuloDoPerfil(nova.perfil)}.`);
            },
          }, `Mudar para ${para}`),
        ),
      ),
    });
  }

  function confirmarRemocao(pessoa) {
    const dialogo = abrirDialogo({
      titulo: "Remover o acesso?",
      conteudo: h("div", { class: "formulario-dialogo" },
        h("p", {}, h("strong", {}, pessoa.nome), " sai da plataforma na hora e não entra mais até receber um perfil de novo."),
        h("p", { class: "texto-2" }, "Os agentes e as conversas dessa pessoa continuam guardados. A remoção fica registrada na auditoria."),
        h("div", { class: "linha acoes-dialogo" },
          h("button", { class: "botao fantasma", type: "button", "data-foco-inicial": "", onclick: () => dialogo.fechar() }, "Cancelar"),
          h("button", {
            class: "botao perigo", type: "button",
            onclick: () => {
              dialogo.fechar();
              executar(pessoa, () => api.removerAcesso(pessoa.id), (nova) => `${primeiroNome(nova.nome)} está sem acesso.`);
            },
          }, "Remover acesso"),
        ),
      ),
    });
  }

  // ---------- conta nova ----------
  function abrirContaNova() {
    if (!estado.pessoas) return;
    const erro = h("div", { class: "erro-caixa", role: "alert", hidden: true });
    const nome = h("input", { class: "entrada", id: "conta-nome", required: true, maxlength: 120, autocomplete: "off", "data-foco-inicial": "" });
    const email = h("input", { class: "entrada", id: "conta-email", type: "email", required: true, maxlength: 254, autocomplete: "off" });
    const perfil = h("select", { class: "entrada", id: "conta-perfil" },
      estado.perfisNovos.map((p) => h("option", { value: p }, rotuloDoPerfil(p))),
    );
    const aviso = h("div", {});
    const avisarAdministracao = () => aviso.replaceChildren(
      PERFIS_DE_ADMINISTRACAO.includes(perfil.value)
        ? h("div", { class: "aviso-pausa" }, icone("alerta"), h("span", {}, `${rotuloDoPerfil(perfil.value)} administra a plataforma. Confira se é a pessoa certa.`))
        : "",
    );
    perfil.addEventListener("change", avisarAdministracao);
    avisarAdministracao();
    const criar = h("button", { class: "botao primario", type: "submit" }, "Criar conta");

    async function enviar(evento) {
      evento.preventDefault();
      erro.hidden = true;
      criar.disabled = true;
      criar.textContent = "Criando…";
      try {
        const nova = await api.criarConta({ nome: nome.value.trim(), email: email.value.trim(), perfil: perfil.value });
        estado.pessoas = [...estado.pessoas, nova].sort((a, b) => a.nome.localeCompare(b.nome, "pt-BR"));
        dialogo.fechar();
        desenhar();
        mostrarAviso("ok", `Conta de ${primeiroNome(nova.nome)} criada como ${rotuloDoPerfil(nova.perfil)}. Ela entra pelo link de acesso enviado ao e-mail.`);
      } catch (e) {
        erro.textContent = e.message;
        erro.hidden = false;
        criar.disabled = false;
        criar.textContent = "Criar conta";
      }
    }

    const dialogo = abrirDialogo({
      titulo: "Nova conta",
      conteudo: h("form", { class: "formulario-dialogo", onsubmit: enviar },
        erro,
        h("div", { class: "campo" }, h("label", { for: "conta-nome" }, "Nome"), nome),
        h("div", { class: "campo" }, h("label", { for: "conta-email" }, "E-mail"), email),
        h("div", { class: "campo" }, h("label", { for: "conta-perfil" }, "Perfil"), perfil,
          h("span", { class: "dica" }, "Conta nova não tem cargo no diretório de funcionários, então não recebe Colaborador nem Supervisor."),
        ),
        aviso,
        h("p", { class: "texto-2" }, "Ninguém define senha: a pessoa entra pelo link de acesso enviado ao e-mail. A criação fica registrada na auditoria."),
        h("div", { class: "linha acoes-dialogo" },
          h("button", { class: "botao fantasma", type: "button", onclick: () => dialogo.fechar() }, "Cancelar"),
          criar,
        ),
      ),
    });
  }

  // ---------- desenho ----------
  function linha(pessoa) {
    const ocupada = estado.ocupado === pessoa.id;
    const selos = [
      pessoa.voce ? h("span", { class: "selo info" }, "Você") : null,
      pessoa.perfil ? null : h("span", { class: "selo erro" }, "Sem acesso"),
      pessoa.situacao === "inativo" ? h("span", { class: "selo aviso" }, "Inativo no diretório") : null,
    ];
    const area = pessoa.area ? ROTULOS.area[pessoa.area] ?? pessoa.area : "Sem área";

    let controles;
    if (pessoa.voce) {
      controles = h("div", { class: "acesso-controles" },
        h("span", { class: "acesso-perfil-fixo" }, rotuloDoPerfil(pessoa.perfil)),
        h("span", { class: "texto-3" }, "Seu perfil só muda por outro gestor."),
      );
    } else {
      const opcoes = [...new Set([...(pessoa.perfil ? [pessoa.perfil] : []), ...pessoa.perfis_possiveis])];
      const seletor = h("select", {
        class: "entrada", id: `perfil-${pessoa.id}`, "aria-label": `Perfil de ${pessoa.nome}`, disabled: ocupada,
        onchange: (e) => { if (e.target.value) confirmarMudanca(pessoa, e.target.value, e.target); },
      },
        pessoa.perfil ? null : h("option", { value: "", disabled: true }, "Escolha um perfil"),
        opcoes.map((perfil) => h("option", { value: perfil }, rotuloDoPerfil(perfil))),
      );
      seletor.value = pessoa.perfil ?? "";
      controles = h("div", { class: "acesso-controles" },
        seletor,
        pessoa.perfil
          ? h("button", {
              class: "botao perigo pequeno", type: "button", disabled: ocupada,
              "aria-label": `Remover o acesso de ${pessoa.nome}`, onclick: () => confirmarRemocao(pessoa),
            }, "Remover acesso")
          : null,
        ocupada ? h("span", { class: "girando pequeno", role: "status", "aria-label": "Salvando" }) : null,
      );
    }

    return h("li", { class: "acesso" },
      h("span", { class: "avatar", "aria-hidden": "true" }, iniciais(pessoa.nome)),
      h("div", { class: "acesso-pessoa" },
        h("div", { class: "linha" }, h("strong", {}, pessoa.nome), ...selos),
        h("span", { class: "texto-3" }, `${pessoa.email} · ${area}`),
      ),
      controles,
    );
  }

  function desenhar() {
    const visiveis = estado.pessoas.filter((p) => !estado.busca || normalizar(`${p.nome} ${p.email}`).includes(estado.busca));
    const semAcesso = estado.pessoas.filter((p) => !p.perfil).length;
    contagem.textContent = `${estado.pessoas.length} pessoas${semAcesso ? ` · ${semAcesso} sem acesso` : ""}`;
    lista.replaceChildren(
      h("div", { class: "cartao-titulo" }, h("h2", { id: "titulo-pessoas" }, "Pessoas"), contagem),
      visiveis.length
        ? h("ul", { class: "lista-acessos" }, visiveis.map(linha))
        : vazio("lupa", "Ninguém encontrado", "Confira o nome ou o e-mail."),
    );
  }

  carregar();
  return { elemento };
}
