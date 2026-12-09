// Cartão de confirmação de uma escrita (prévia): o chat e a caixa "Aguardando você" das automações usam o mesmo.
// Rota: POST /conversas/{id}/confirmacoes/{confirmacao_id} (api.confirmarAcao).
import { api } from "../api.js";
import { h, formatar } from "../util.js";
import { icone } from "../icones.js";

const ROTULO_DE_CONFIRMAR = {
  criar_automacao: "Confirmar e criar",
  enviar_email: "Enviar",
  enviar_mensagem_slack: "Enviar",
  enviar_aviso_telegram: "Enviar",
};

/** `c` é a `Confirmacao` (§4.9), `conversa` precisa só de `id`, e `aoConfirmar(resposta, c, aprovou)` roda depois da decisão. */
export function cartaoConfirmacao(c, conversa, aoConfirmar) {
  const situacao = h("div", { class: "linha" });
  const erro = h("div", { class: "erro-caixa", hidden: true });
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
  const botaoConfirmar = h("button", { class: "botao primario pequeno", type: "button", onclick: () => decidir(true) }, icone("check"), ROTULO_DE_CONFIRMAR[c.ferramenta] ?? "Confirmar e executar");
  const botaoCancelar = h("button", { class: "botao pequeno", type: "button", onclick: () => decidir(false) }, "Cancelar");
  let enviando = false;

  function atualizarBotoes() {
    botaoConfirmar.disabled = enviando || (exigeConferencia && !conferi.checked) || (exigeEndereco && !endereco.value.trim());
    botaoCancelar.disabled = enviando;
  }

  async function decidir(aprovar) {
    enviando = true;
    atualizarBotoes();
    erro.hidden = true;
    try {
      const r = await api.confirmarAcao(conversa.id, c.id, aprovar, aprovar && conferi.checked, aprovar && exigeEndereco ? endereco.value : null);
      c.situacao = aprovar ? "aprovada" : "cancelada";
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
    if (pendente) {
      situacao.replaceChildren(botaoConfirmar, botaoCancelar);
      atualizarBotoes();
    } else {
      situacao.replaceChildren(
        h("span", { class: `selo ${c.situacao === "aprovada" ? "ok" : ""}` }, c.situacao === "aprovada" ? "Confirmado por você" : "Cancelado"),
      );
    }
  }
  desenhar();

  return h("div", { class: "cartao-confirmacao" },
    h("strong", {}, c.titulo || c.ferramenta),
    linhaDaValidade,
    c.aviso ? h("div", { class: `aviso-confirmacao ${destinatarioExterno ? "destaque" : ""}`, role: "note" }, icone("alerta"), c.aviso) : null,
    h("dl", {}, (c.campos || []).flatMap((campo) => [h("dt", {}, campo.rotulo), h("dd", {}, campo.valor)])),
    erro,
    conferencia,
    digitarEndereco,
    situacao,
  );
}
