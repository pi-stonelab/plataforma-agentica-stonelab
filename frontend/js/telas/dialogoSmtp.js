// Formulário "Conectar seu e-mail com senha de app". POST /conectores/smtp testa o login sem enviar nada e guarda a senha cifrada.
// A pessoa digita só o e-mail e a senha: o servidor vem do domínio do e-mail (`provedores`, de GET /conectores). Domínio
// desconhecido continua com a "Configuração avançada" fechada (a dica manda abri-la), onde ela informa servidor, porta e segurança.
// A senha só existe no campo: ela não vai para o estado da tela, para a URL nem para mensagens, e o campo é limpo a cada tentativa.
import { api } from "../api.js";
import { h } from "../util.js";
import { abrirDialogo } from "./dialogo.js";
import { TUTORIAIS, TUTORIAL_GERAL } from "./tutoriaisSmtp.js";

const SEGURANCAS = [
  { valor: "starttls", rotulo: "STARTTLS (587)", porta: 587 },
  { valor: "ssl", rotulo: "SSL (465)", porta: 465 },
];
const PORTA_MINIMA = 1;
const PORTA_MAXIMA = 65535;

/** `provedores`: `provedores_smtp` de GET /conectores. `aoConectar(conta)` roda depois de o servidor aceitar o login. */
export function abrirDialogoSmtp({ emailSugerido = "", provedores = [], aoConectar }) {
  const campoEmail = h("input", { class: "entrada", id: "smtp-email", type: "email", required: true, autocomplete: "off", value: emailSugerido, "data-foco-inicial": true, onchange: () => reconhecerProvedor() });
  const campoServidor = h("input", { class: "entrada", id: "smtp-servidor", type: "text", autocomplete: "off", placeholder: "smtp.empresa.example" });
  const campoPorta = h("input", { class: "entrada", id: "smtp-porta", type: "number", min: PORTA_MINIMA, max: PORTA_MAXIMA, value: SEGURANCAS[0].porta });
  const campoSeguranca = h("select", {
    class: "entrada", id: "smtp-seguranca",
    onchange: () => ajustarPorta(),
  }, SEGURANCAS.map((s) => h("option", { value: s.valor }, s.rotulo)));
  const campoSenha = h("input", { class: "entrada", id: "smtp-senha", type: "password", required: true, autocomplete: "new-password", spellcheck: "false" });
  const erro = h("div", { class: "erro-caixa", role: "alert", hidden: true });
  const avisoDoProvedor = h("div", { class: "caixa-aviso", hidden: true });
  const dicaDoProvedor = h("div", { class: "dica", hidden: true });
  const botaoEnviar = h("button", { class: "botao primario", type: "submit" }, "Testar e conectar");
  const botaoCancelar = h("button", { class: "botao fantasma", type: "button", onclick: () => dialogo.fechar() }, "Cancelar");
  const botaoTutorial = h("button", { class: "botao-link", type: "button", onclick: () => abrirTutorial() }, "Como gerar a senha de app");
  const avancado = h("details", { class: "avancado" },
    h("summary", {}, "Configuração avançada"),
    h("div", { class: "formulario-dialogo" },
      h("div", { class: "dica" }, "Só preencha se o seu e-mail não for de um provedor conhecido, como o e-mail de uma empresa. Em dúvida, peça ao setor de TI."),
      h("div", { class: "duas-colunas" },
        h("div", { class: "campo" }, h("label", { for: "smtp-servidor" }, "Servidor de saída (SMTP)"), campoServidor),
        h("div", { class: "campo" }, h("label", { for: "smtp-porta" }, "Porta"), campoPorta),
      ),
      h("div", { class: "campo" }, h("label", { for: "smtp-seguranca" }, "Segurança"), campoSeguranca),
    ),
  );
  const painelTutorial = h("div", { class: "tutorial-smtp", hidden: true });

  function ajustarPorta() {
    const padroes = SEGURANCAS.map((s) => String(s.porta));
    if (padroes.includes(campoPorta.value)) campoPorta.value = SEGURANCAS.find((s) => s.valor === campoSeguranca.value).porta;
  }

  /** O provedor conhecido do domínio digitado, ou null (sem "@", ou domínio fora da lista). */
  function provedorDoEmail() {
    const email = campoEmail.value.trim().toLowerCase();
    if (!email.includes("@")) return null;
    const dominio = email.split("@").at(-1);
    return provedores.find((p) => p.dominios.includes(dominio)) ?? null;
  }

  function dominioDesconhecido() {
    const [, dominio = ""] = campoEmail.value.trim().split("@");
    return dominio.includes(".") && !provedorDoEmail();
  }

  /** Roda ao sair do campo de e-mail: diz o que a plataforma já sabe. A configuração avançada fica sempre fechada até a pessoa abrir. */
  function reconhecerProvedor() {
    const provedor = provedorDoEmail();
    const bloqueado = Boolean(provedor?.aviso);
    let dica = "";
    if (provedor && !bloqueado) dica = `${provedor.nome} reconhecido: o servidor já está configurado.`;
    else if (dominioDesconhecido()) dica = "Não reconheço o servidor deste e-mail. Abra a configuração avançada, logo abaixo, e informe o servidor.";
    avisoDoProvedor.textContent = provedor?.aviso ?? "";
    avisoDoProvedor.hidden = !bloqueado;
    dicaDoProvedor.textContent = dica;
    dicaDoProvedor.hidden = !dica;
    botaoEnviar.disabled = bloqueado;
    botaoTutorial.hidden = bloqueado;
  }

  async function enviar(evento) {
    evento.preventDefault();
    reconhecerProvedor();
    const dados = { usuario: campoEmail.value.trim(), senha: campoSenha.value };
    if (campoServidor.value.trim()) {
      const porta = Number(campoPorta.value);
      if (!Number.isInteger(porta) || porta < PORTA_MINIMA || porta > PORTA_MAXIMA) {
        return mostrarErro("Informe uma porta entre 1 e 65535.", campoPorta);
      }
      Object.assign(dados, { host: campoServidor.value.trim(), porta, seguranca: campoSeguranca.value });
    } else if (dominioDesconhecido()) {
      avancado.open = true;
      return mostrarErro("Não conheço o servidor deste e-mail. Preencha a configuração avançada.", campoServidor);
    }
    campoSenha.value = "";
    erro.hidden = true;
    alternarEnvio(true);
    try {
      const resposta = await api.configurarSmtp(dados);
      dialogo.fechar();
      aoConectar(resposta.conta);
    } catch (e) {
      alternarEnvio(false);
      mostrarErro(e.message, campoSenha);
    }
  }

  function mostrarErro(mensagem, campo) {
    erro.textContent = mensagem;
    erro.hidden = false;
    campo.focus();
  }

  function alternarEnvio(enviando) {
    botaoEnviar.disabled = enviando;
    botaoCancelar.disabled = enviando;
    botaoEnviar.textContent = enviando ? "Testando o login…" : "Testar e conectar";
  }

  /** O passo a passo troca de lugar com o formulário dentro da mesma janela, e o e-mail digitado escolhe o provedor. */
  function abrirTutorial() {
    const provedor = provedorDoEmail();
    const tutorial = provedor ? TUTORIAIS[provedor.id] : null;
    const roteiro = tutorial ?? TUTORIAL_GERAL;
    const botaoVoltar = h("button", { class: "botao primario", type: "button", onclick: fecharTutorial }, "Entendi, voltar");
    painelTutorial.replaceChildren(
      h("h3", {}, tutorial ? `Senha de app do ${provedor.nome}` : "Senha de app do seu e-mail"),
      h("p", { class: "dica" }, "É uma senha só para a Stonelab, gerada na sua conta de e-mail. Ela não é a senha que você usa para entrar, e você pode apagá-la quando quiser."),
      h("ol", { class: "tutorial-passos" }, roteiro.passos.map((passo) => h("li", {}, passo))),
      tutorial ? h("a", { class: "botao destaque", href: tutorial.pagina, target: "_blank", rel: "noopener noreferrer" }, `${tutorial.botao} ↗`) : null,
      roteiro.dica ? h("div", { class: "dica" }, roteiro.dica) : null,
      h("div", { class: "linha acoes-dialogo" }, botaoVoltar),
    );
    formulario.hidden = true;
    painelTutorial.hidden = false;
    botaoVoltar.focus();
  }

  function fecharTutorial() {
    painelTutorial.hidden = true;
    formulario.hidden = false;
    campoSenha.focus();
  }

  const formulario = h("form", { class: "formulario-dialogo", onsubmit: enviar },
    h("div", { class: "caixa-info" }, "Use uma senha de app, não a senha do seu e-mail. Ela fica cifrada no servidor e não volta para a tela."),
    h("div", { class: "campo" },
      h("label", { for: "smtp-email" }, "E-mail"),
      campoEmail,
      avisoDoProvedor,
      dicaDoProvedor,
    ),
    h("div", { class: "campo" },
      h("div", { class: "linha-rotulo" }, h("label", { for: "smtp-senha" }, "Senha de app"), botaoTutorial),
      campoSenha,
      h("div", { class: "dica" }, "Antes de salvar, a plataforma testa o login sem enviar nada."),
    ),
    avancado,
    erro,
    h("div", { class: "linha acoes-dialogo" }, botaoCancelar, botaoEnviar),
  );

  reconhecerProvedor();
  const dialogo = abrirDialogo({ titulo: "Conectar seu e-mail com senha de app", conteudo: h("div", {}, formulario, painelTutorial) });
  return dialogo;
}
