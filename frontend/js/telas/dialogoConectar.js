// Quadro "Conectar <serviço>": antes de ir ao login do serviço, a pessoa escolhe o que mais permite além do básico.
// As caixas vêm desmarcadas: permitir criar e editar, ou ler a caixa de e-mail, é uma escolha ativa, e quem não marca
// conecta só com o básico (os botões "Permitir ..." do cartão continuam oferecendo cada acesso depois).
// Quais caixas aparecem vem das ações do cartão: `conectar_com_escrita` e `conectar_com_leitura_de_emails`, e, nos cartões com
// `acessos_opcionais` (o Slack), uma caixa para cada acesso listado, com `conectar_com_acessos` ou `permitir_acessos`.
import { h } from "../util.js";
import { abrirDialogo } from "./dialogo.js";

const INTRODUCAO = {
  padrao: "Você vai entrar na sua conta e voltar para cá. Por padrão, a plataforma só lê.",
  soEnvio: "Você vai entrar na sua conta e voltar para cá. Por padrão, a plataforma só envia e-mails pela sua conta, depois da sua confirmação no chat, e não lê a sua caixa.",
  soEnvioDeMensagens: "Você vai entrar na sua conta e voltar para cá. Por padrão, a plataforma só envia mensagens pela sua conta, depois da sua confirmação no chat, e não lê os canais.",
  maisAcessos: "Você vai entrar na sua conta de novo para confirmar. Os acessos que você já permitiu continuam valendo.",
};

const OPCOES = [
  {
    acao: "conectar_com_escrita",
    chave: "escrita",
    rotulo: "Também permitir criar e editar",
    dica: "Os seus agentes poderão criar e alterar itens nesta conta. Cada alteração ainda espera a sua confirmação no chat. Você pode permitir depois, no cartão.",
  },
  {
    acao: "conectar_com_leitura_de_emails",
    chave: "leituraDeEmails",
    rotulo: "Também permitir ler meus e-mails",
    dica: "Os seus agentes poderão buscar e ler e-mails da sua caixa de entrada. É só leitura: nada é apagado nem movido. Só um trecho de cada e-mail chega ao agente, com CPF e cartão mascarados, e texto escondido é descartado. Você pode permitir depois, no cartão.",
  },
];

function introducao(cartao, acoes, soAcessos) {
  if (soAcessos) return INTRODUCAO.maisAcessos;
  if (acoes.has("conectar_com_escrita")) return INTRODUCAO.padrao;
  return acoes.has("conectar_com_acessos") ? INTRODUCAO.soEnvioDeMensagens : INTRODUCAO.soEnvio;
}

/** Uma caixa por acesso opcional do cartão. Os que a pessoa já permitiu vêm marcados e travados: reconectar os mantém sozinho. */
function opcoesDosAcessos(cartao, acoes) {
  if (!acoes.has("conectar_com_acessos") && !acoes.has("permitir_acessos")) return [];
  return (cartao.acessos_opcionais ?? []).map((acesso) => ({
    chave: `acesso-${acesso.chave}`, acesso: acesso.chave, rotulo: acesso.rotulo, dica: acesso.dica, jaPermitido: acesso.permitido,
  }));
}

/**
 * `aoContinuar({ escrita, leituraDeEmails, acessos })` leva a pessoa ao login do serviço; se falhar, a mensagem aparece na própria
 * janela. `acessos` traz só as chaves que a pessoa acabou de marcar.
 */
export function abrirDialogoConectar({ cartao, aoContinuar }) {
  const acoes = new Set(cartao.acoes);
  const soAcessos = !acoes.has("conectar") && acoes.has("permitir_acessos");
  const opcoes = [...OPCOES.filter((opcao) => acoes.has(opcao.acao)), ...opcoesDosAcessos(cartao, acoes)];
  const caixas = new Map(opcoes.map((opcao) => [opcao.chave, h("input", {
    id: `conectar-${opcao.chave}`, type: "checkbox", checked: Boolean(opcao.jaPermitido), disabled: Boolean(opcao.jaPermitido),
  })]));
  const erro = h("div", { class: "erro-caixa", role: "alert", hidden: true });
  const botaoContinuar = h("button", { class: "botao primario", type: "submit", "data-foco-inicial": true }, "Continuar");
  const botaoCancelar = h("button", { class: "botao", type: "button", onclick: () => dialogo.fechar() }, "Cancelar");

  async function enviar(evento) {
    evento.preventDefault();
    erro.hidden = true;
    botaoContinuar.disabled = true;
    const escolha = { escrita: false, leituraDeEmails: false, acessos: [] };
    for (const opcao of opcoes) {
      const marcada = caixas.get(opcao.chave).checked;
      if (opcao.acesso) {
        if (marcada && !opcao.jaPermitido) escolha.acessos.push(opcao.acesso);
      } else {
        escolha[opcao.chave] = marcada;
      }
    }
    if (soAcessos && !escolha.acessos.length) {
      erro.textContent = "Marque o acesso que você quer permitir.";
      erro.hidden = false;
      botaoContinuar.disabled = false;
      return;
    }
    try {
      await aoContinuar(escolha);
    } catch (e) {
      erro.textContent = e.message;
      erro.hidden = false;
      botaoContinuar.disabled = false;
    }
  }

  const formulario = h("form", { class: "formulario-dialogo", onsubmit: enviar },
    h("p", {}, introducao(cartao, acoes, soAcessos)),
    ...opcoes.map((opcao) => h("div", { class: "campo" },
      h("label", { class: "conferencia-destinatario", for: `conectar-${opcao.chave}` }, caixas.get(opcao.chave), opcao.rotulo),
      h("div", { class: "dica" }, opcao.dica),
    )),
    erro,
    h("div", { class: "linha acoes-dialogo" }, botaoCancelar, botaoContinuar),
  );

  const dialogo = abrirDialogo({ titulo: soAcessos ? `Permitir mais acessos no ${cartao.rotulo}` : `Conectar ${cartao.rotulo}`, conteudo: formulario });
  return dialogo;
}
