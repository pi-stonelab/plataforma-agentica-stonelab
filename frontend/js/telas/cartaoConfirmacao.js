// Folha de revisão de uma escrita (prévia): o chat e a caixa "Aguardando você" das automações usam a mesma.
// Rota: POST /conversas/{id}/confirmacoes/{confirmacao_id} (api.confirmarAcao).
import { api } from "../api.js";
import { h, formatar } from "../util.js";
import { icone } from "../icones.js";

const ROTULO_DE_CONFIRMAR = {
  criar_automacao: "Confirmar e criar",
  enviar_email: "Enviar e-mail",
  enviar_mensagem_slack: "Enviar no Slack",
  enviar_aviso_telegram: "Enviar no Telegram",
};
const VERBO_DA_REVISAO = {
  criar_automacao: "criar",
  enviar_email: "enviar",
  enviar_mensagem_slack: "enviar",
  enviar_aviso_telegram: "enviar",
};
const TAMANHO_DO_CAMPO_CURTO = 80;

const ehCampoLongo = (campo) => {
  const valor = String(campo.valor ?? "");
  return valor.length > TAMANHO_DO_CAMPO_CURTO || valor.includes("\n");
};

/** `c` é a `Confirmacao` (§4.9), `conversa` precisa só de `id`, e `aoConfirmar(resposta, c, aprovou)` roda depois da decisão. */
export function cartaoConfirmacao(c, conversa, aoConfirmar) {
  const erro = h("div", { class: "erro-caixa", role: "alert", hidden: true });
  const dica = h("span", { class: "conf-dica", role: "status" });
  // Endereço digitado: a pessoa marca que conferiu. Se o texto leva dado sensível, digita o endereço no lugar da caixa.
  const destinatarioExterno = c.destinatario_externo === true;
  const exigeEndereco = c.exige_endereco_digitado === true;
  const exigeConferencia = destinatarioExterno && !exigeEndereco;
  const conferi = h("input", { type: "checkbox", id: `conferi-${c.id}`, onchange: () => atualizarBotoes() });
  const conferencia = exigeConferencia
    ? h("label", { class: "conferencia-destinatario", for: `conferi-${c.id}` }, conferi, "Conferi o destinatário")
    : null;
  const endereco = h("input", {
    class: "entrada", type: "text", id: `endereco-${c.id}`, autocomplete: "off", spellcheck: "false", maxlength: "254",
    placeholder: "Digite o endereço do destinatário", oninput: () => atualizarBotoes(),
  });
  const digitarEndereco = exigeEndereco
    ? h("label", { class: "digitar-endereco", for: `endereco-${c.id}` }, "Para confirmar, digite o endereço do destinatário", endereco)
    : null;
  const validade = c.expira_em === null
    ? "Sem prazo para decidir"
    : typeof c.expira_em === "string" ? `Vale até ${formatar.hora(c.expira_em)}` : null;
  const linhaDaValidade = validade ? h("div", { class: "validade-confirmacao" }, icone("relogio"), validade) : null;
  const botaoConfirmar = h("button", { class: "botao primario", type: "button", onclick: () => decidir(true) }, ROTULO_DE_CONFIRMAR[c.ferramenta] ?? "Confirmar e executar");
  const botaoCancelar = h("button", { class: "botao fantasma", type: "button", onclick: () => decidir(false) }, "Cancelar");
  const acoes = h("div", { class: "conf-acoes" }, dica, botaoCancelar, botaoConfirmar);
  const recibo = h("div", { class: "conf-recibo", role: "status", hidden: true });
  let enviando = false;
  let decididoEm = null;

  function atualizarBotoes() {
    const faltaConferir = exigeConferencia && !conferi.checked;
    const faltaEndereco = exigeEndereco && !endereco.value.trim();
    botaoConfirmar.disabled = enviando || faltaConferir || faltaEndereco;
    botaoCancelar.disabled = enviando;
    // Quem vê o botão apagado precisa saber o que falta.
    dica.textContent = enviando ? "" : faltaConferir ? "Marque a conferência para continuar." : faltaEndereco ? "Digite o endereço para continuar." : "";
  }

  async function decidir(aprovar) {
    enviando = true;
    atualizarBotoes();
    erro.hidden = true;
    try {
      const r = await api.confirmarAcao(conversa.id, c.id, aprovar, aprovar && conferi.checked, aprovar && exigeEndereco ? endereco.value : null);
      c.situacao = aprovar ? "aprovada" : "cancelada";
      decididoEm = new Date().toISOString();
      desenhar();
      aoConfirmar(r, c, aprovar);
    } catch (e) {
      erro.textContent = e.message;
      erro.hidden = false;
    } finally {
      enviando = false;
      atualizarBotoes();
    }
  }

  function desenhar() {
    const pendente = c.situacao === "pendente";
    if (linhaDaValidade) linhaDaValidade.hidden = !pendente;
    if (conferencia) conferencia.hidden = !pendente;
    if (digitarEndereco) digitarEndereco.hidden = !pendente;
    acoes.hidden = !pendente;
    recibo.hidden = pendente;
    if (pendente) {
      atualizarBotoes();
      return;
    }
    const aprovada = c.situacao === "aprovada";
    recibo.replaceChildren(
      icone(aprovada ? "check" : "x"),
      aprovada
        ? `Confirmado por você${decididoEm ? ` às ${formatar.hora(decididoEm)}` : ""}`
        : "Cancelado por você. Nada foi feito.",
    );
  }
  desenhar();

  const campos = c.campos || [];
  const camposCurtos = campos.filter((campo) => !ehCampoLongo(campo));
  const textosLongos = campos.filter(ehCampoLongo);

  return h("section", { class: "cartao-confirmacao", "aria-label": `Revisar: ${c.titulo || c.ferramenta}` },
    h("div", { class: "conf-cabeca" },
      h("h3", {}, icone("cadeado"), `Revise antes de ${VERBO_DA_REVISAO[c.ferramenta] ?? "executar"}`),
      linhaDaValidade,
    ),
    h("div", { class: "conf-corpo" },
      c.titulo ? h("strong", {}, c.titulo) : null,
      camposCurtos.length
        ? h("dl", { class: "conf-campos" }, camposCurtos.flatMap((campo) => [h("dt", {}, campo.rotulo), h("dd", {}, campo.valor)]))
        : null,
      textosLongos.map((campo) => h("div", { class: "conf-texto" },
        h("span", { class: "conf-rotulo" }, campo.rotulo),
        h("div", { class: "conf-valor" }, campo.valor),
      )),
      c.aviso ? h("div", { class: "aviso-confirmacao", role: "note" }, icone("alerta"), c.aviso) : null,
      digitarEndereco,
      erro,
    ),
    h("div", { class: "conf-rodape" }, conferencia, acoes, recibo),
  );
}
