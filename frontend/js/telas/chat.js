// Chat: enviar solicitações, ver respostas e acompanhar a execução (slide 9).
// Rotas: GET /conversas, POST /conversas, GET /conversas/{id}, POST /conversas/{id}/mensagens,
//        POST /conversas/{id}/confirmacoes/{cid} (Sprint 3), GET /agentes (para nova conversa).
// Conversas de automação (origem "automacao") ganham uma faixa no topo e, enquanto uma prévia espera decisão,
// a caixa de texto fica bloqueada: a automação só continua depois que a pessoa responde ao cartão.
// #/chat/novo/<agenteId>?texto=... abre a conversa com o texto já na caixa (a pessoa completa e envia).
import { api, ErroApi } from "../api.js";
import { CONFIG } from "../config.js";
import { h, formatar, iniciais } from "../util.js";
import { icone } from "../icones.js";
import { carregando, caixaErro, vazio, trajetoria, itemPasso, textoUso } from "./componentes.js";
import { itemConversa } from "./painel.js";
import { textoDoMomento } from "./automacaoPecas.js";

const SUGESTOES = {
  consultar_cliente: "Qual a situação do cliente CLI-0001?",
  consultar_transacoes_cliente: "Mostre as transações do CLI-0002",
  calcular_multa_atraso: "Calcule a multa de uma fatura de R$ 1.250,00 com 15 dias de atraso",
  consultar_endereco_cep: "Qual o endereço do CEP 01310-100?",
  enviar_email: "Envie o resumo da semana por e-mail para contador@escritorio.example",
  resumir_receita_periodo: "Qual foi a receita da última semana?",
  listar_tickets_cliente: "Liste os chamados abertos do CLI-0003",
};

const ROTULO_DE_CONFIRMAR = { criar_automacao: "Confirmar e criar" };

const AJUDA_DA_PREVIA = "Responda ao cartão acima para a automação continuar";
const AJUDA_DA_PERGUNTA = "Responda para a automação continuar";

export function telaChat({ usuario, parametros, consulta, ir, atualizarUsuario, atualizarSelo }) {
  const [primeiro, segundo] = parametros;
  const texto = consulta?.get("texto") ?? "";

  // #/chat/novo/<agenteId>: cria a conversa e troca a URL (o texto inicial segue junto)
  if (primeiro === "novo" && segundo) {
    const elemento = h("div", { class: "conteudo" }, carregando("Abrindo conversa…"));
    api.abrirConversa(segundo)
      .then((c) => {
        const rota = `chat/${c.id}${texto ? `?texto=${encodeURIComponent(texto)}` : ""}`;
        history.replaceState(null, "", `#/${rota}`);
        ir(rota);
      })
      .catch((erro) => elemento.replaceChildren(caixaErro(erro), h("a", { class: "botao", href: "#/painel" }, "Voltar ao painel")));
    return { elemento };
  }

  const conversaId = primeiro || null;
  if (texto) history.replaceState(null, "", `#/chat/${conversaId ?? ""}`);
  const lista = h("div", { class: "itens" }, carregando());
  const area = h("section", { class: "chat-area", "aria-label": "Conversa" });
  const elemento = h("div", { class: `chat ${conversaId ? "" : "sem-conversa"}` },
    h("aside", { class: "chat-lista", "aria-label": "Conversas" },
      h("div", { class: "cabeca" }, h("h2", {}, "Conversas"), seletorNovaConversa(ir)),
      lista,
    ),
    area,
  );

  const carregarLista = () => api.conversas()
    .then((cs) => lista.replaceChildren(
      cs.length ? h("div", { class: "lista-conversas" }, cs.map((c) => itemConversa(c, conversaId))) : h("p", { class: "texto-3", style: { padding: "8px" } }, "Nenhuma conversa ainda."),
    ))
    .catch((erro) => lista.replaceChildren(caixaErro(erro)));
  carregarLista();

  if (!conversaId) {
    area.append(vazio("chat", "Escolha uma conversa", "Ou comece uma nova escolhendo um agente acima."));
    return { elemento };
  }

  area.append(carregando("Carregando conversa…"));
  let ativo = true;
  api.conversa(conversaId)
    .then((conversa) => ativo && montarConversa(area, conversa, usuario, () => { atualizarUsuario(); carregarLista(); atualizarSelo(); }, texto))
    .catch((erro) => area.replaceChildren(h("div", { class: "conteudo" }, caixaErro(erro), h("a", { class: "botao", href: "#/chat" }, "Voltar"))));

  return { elemento, limpar: () => { ativo = false; } };
}

function seletorNovaConversa(ir) {
  const select = h("select", { class: "entrada", "aria-label": "Nova conversa com o agente", style: { padding: "8px 10px" } },
    h("option", { value: "" }, "+ Nova conversa com…"),
  );
  select.addEventListener("change", () => select.value && ir(`chat/novo/${select.value}`));
  api.agentes()
    .then((agentes) => {
      const usaveis = agentes.filter((a) => a.acoes.includes("EXECUTAR"));
      select.append(...usaveis.map((a) => h("option", { value: a.id }, a.nome)));
      if (!usaveis.length) select.disabled = true;
    })
    .catch(() => { select.disabled = true; });
  return select;
}

function montarConversa(area, conversa, usuario, atualizarUsuario, textoInicial = "") {
  const agente = conversa.agente;
  const automatica = conversa.origem === "automacao";
  const confirmacoes = conversa.mensagens.map((m) => m.confirmacao).filter(Boolean);
  let tipoDaUltimaResposta = conversa.mensagens.filter((m) => m.autor === "agente").at(-1)?.tipo ?? null;
  const mensagens = h("div", { class: "mensagens", role: "log", "aria-live": "polite", "aria-label": "Mensagens" });
  const avisoComposicao = h("div", { class: "erro-caixa", role: "alert", hidden: true });
  const campo = h("textarea", {
    class: "entrada", rows: 1, maxlength: 2000, placeholder: `Escreva para ${agente.nome}…`, "aria-label": "Mensagem", "aria-describedby": "ajuda-automacao",
  });
  const botao = h("button", { class: "botao primario", type: "submit", title: "Enviar (Enter)" }, icone("enviar"), h("span", { class: "sr" }, "Enviar"));
  const sugestoes = h("div", { class: "sugestoes" });
  const ajudaDaAutomacao = h("div", { class: "ajuda-automacao", id: "ajuda-automacao", role: "status", hidden: true });
  const podeEnviar = agente.pode_executar !== false && agente.ativo !== false;
  const motivoSemPermissao = agente.ativo === false ? "Este agente foi desativado: a conversa fica só para consulta." : "Você não tem mais permissão para usar este agente.";
  let enviando = false;

  /** Liga ou desliga a caixa de texto. Numa conversa automática, uma prévia pendente trava a caixa até a decisão. */
  function atualizarComposicao() {
    const previaPendente = automatica && confirmacoes.some((c) => c.situacao === "pendente");
    const respondendoPergunta = automatica && !previaPendente && tipoDaUltimaResposta === "pergunta";
    const liberada = podeEnviar && !previaPendente;
    campo.disabled = !liberada;
    botao.disabled = !liberada || enviando;
    campo.placeholder = !podeEnviar ? motivoSemPermissao : previaPendente ? "Esperando a sua decisão no cartão" : `Escreva para ${agente.nome}…`;
    const mostrarAjuda = podeEnviar && (previaPendente || respondendoPergunta);
    ajudaDaAutomacao.hidden = !mostrarAjuda;
    ajudaDaAutomacao.classList.toggle("bloqueio", previaPendente);
    ajudaDaAutomacao.replaceChildren(...(mostrarAjuda
      ? [icone(previaPendente ? "cadeado" : "pergunta"), previaPendente ? AJUDA_DA_PREVIA : AJUDA_DA_PERGUNTA]
      : []));
  }

  /** Guarda o que a resposta trouxe (prévia e tipo) para a caixa de texto saber se pode ficar liberada. */
  function registrarResposta(mensagem) {
    if (mensagem.confirmacao) confirmacoes.push(mensagem.confirmacao);
    tipoDaUltimaResposta = mensagem.tipo ?? "final";
  }

  const rolar = () => { mensagens.scrollTop = mensagens.scrollHeight; };

  campo.addEventListener("input", () => {
    campo.style.height = "auto";
    campo.style.height = `${Math.min(campo.scrollHeight, 180)}px`;
  });
  campo.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      form.requestSubmit();
    }
  });

  async function enviar(texto) {
    texto = texto.trim();
    if (!texto || enviando) return;
    enviando = true;
    avisoComposicao.hidden = true;
    botao.disabled = true;
    campo.value = "";
    campo.style.height = "auto";
    sugestoes.replaceChildren();

    mensagens.append(bolhaUsuario({ texto, criada_em: new Date().toISOString() }, usuario));
    const passosAoVivo = h("ol", { class: "passos" });
    const linhaStatus = h("div", { class: "linha" }, h("span", { class: "girando" }), "O agente está trabalhando…");
    const aoVivo = h("div", { class: "mensagem agente" },
      h("div", { class: "avatar", "aria-hidden": "true" }, icone("robo")),
      h("div", { class: "corpo" }, h("div", { class: "ao-vivo" }, linhaStatus, passosAoVivo)),
    );
    mensagens.append(aoVivo);
    rolar();

    try {
      const r = await api.enviarMensagem(conversa.id, texto, {
        aoPasso: (passo) => {
          passosAoVivo.append(itemPasso(passo, passosAoVivo.children.length));
          linhaStatus.lastChild.textContent = `Passo ${passosAoVivo.children.length} de até ${CONFIG.MAX_PASSOS}…`;
          rolar();
        },
      });
      const resposta = paraMensagem(r);
      registrarResposta(resposta);
      aoVivo.replaceWith(bolhaAgente(resposta, conversa, usuario, aoConfirmar));
      atualizarUsuario();
    } catch (erro) {
      aoVivo.remove();
      avisoComposicao.textContent = mensagemDeErro(erro);
      avisoComposicao.hidden = false;
      campo.value = texto;
    } finally {
      enviando = false;
      atualizarComposicao();
      if (!campo.disabled) campo.focus();
      rolar();
    }
  }

  // Chamado pelo cartão de confirmação: o resultado entra como nova mensagem do agente.
  function aoConfirmar(resposta, confirmacao, aprovada) {
    const mensagem = { ...paraMensagem(resposta), verAutomacao: aprovada ? destinoDaAutomacaoCriada(confirmacao, resposta) : null };
    registrarResposta(mensagem);
    mensagens.append(bolhaAgente(mensagem, conversa, usuario, aoConfirmar));
    atualizarComposicao();
    atualizarUsuario();
    rolar();
    if (!campo.disabled) campo.focus();
  }

  const form = h("form", { onsubmit: (e) => { e.preventDefault(); enviar(campo.value); } }, campo, botao);

  // histórico
  for (const m of conversa.mensagens) {
    mensagens.append(m.autor === "usuario" ? bolhaUsuario(m, usuario) : bolhaAgente(m, conversa, usuario, aoConfirmar));
  }
  if (!conversa.mensagens.length) {
    mensagens.append(
      h("div", { class: "vazio" },
        h("div", { class: "agente-icone", style: { width: "56px", height: "56px" } }, icone("robo")),
        h("h2", {}, agente.nome),
        h("p", {}, agente.objetivo),
        h("p", { class: "texto-3" }, "O agente usa só as ferramentas liberadas para você. Ele pode fazer perguntas se faltar algum dado."),
      ),
    );
    const exemplos = textoInicial ? [] : agente.ferramentas.map((f) => SUGESTOES[f]).filter(Boolean).slice(0, 4);
    sugestoes.append(...exemplos.map((t) => h("button", { class: "chip", type: "button", onclick: () => enviar(t) }, t)));
  }
  if (textoInicial && !conversa.mensagens.length) {
    campo.value = textoInicial;
    campo.dispatchEvent(new Event("input"));
  }

  atualizarComposicao();

  area.replaceChildren(
    h("header", { class: "chat-topo" },
      h("a", { class: "botao fantasma pequeno so-mobile", href: "#/chat", title: "Voltar" }, icone("voltar")),
      h("div", { class: "agente-icone", style: { width: "38px", height: "38px" } }, icone("robo")),
      h("div", { style: { minWidth: 0, flex: 1 } },
        h("h2", {}, agente.nome),
        h("div", { class: "objetivo" }, agente.objetivo),
      ),
      h("span", { class: "selo", title: agente.ferramentas.join(", ") }, icone("ferramenta"), `${agente.ferramentas.length} ferramentas`),
      agente.ativo === false ? h("span", { class: "selo aviso" }, "Desativado") : null,
    ),
    ...(automatica ? [faixaDaAutomacao(conversa)] : []),
    mensagens,
    h("div", { class: "compositor" }, avisoComposicao, sugestoes, ajudaDaAutomacao, form,
      h("div", { class: "texto-3" }, "Enter envia · Shift+Enter quebra linha · Não cole senhas nem dados reais."),
    ),
  );
  rolar();
  if (!campo.disabled) {
    campo.focus();
    campo.setSelectionRange(campo.value.length, campo.value.length);
  }
}

function faixaDaAutomacao(conversa) {
  const quando = textoDoMomento(conversa.criada_em);
  return h("div", { class: "faixa-automatica", role: "note" },
    icone("automacao"),
    h("span", {}, conversa.automacao_nome ? `Execução automática de ${conversa.automacao_nome} · ${quando}` : `Execução automática · ${quando}`),
    conversa.automacao_id ? h("a", { href: `#/automacoes/${conversa.automacao_id}` }, "Ver automação") : null,
  );
}

/**
 * Para onde o botão "Ver automação" leva depois de confirmar `criar_automacao`.
 * `automacao_id: null` quer dizer que nada foi criado; sem o campo (back-end antigo), o botão leva à lista.
 */
function destinoDaAutomacaoCriada(confirmacao, resposta) {
  if (confirmacao.ferramenta !== "criar_automacao" || resposta.automacao_id === null) return null;
  return resposta.automacao_id ? `automacoes/${resposta.automacao_id}` : "automacoes";
}

/** Na sessão em que confirmou vale o destino calculado; no histórico, o `automacao_id` gravado na mensagem. */
function destinoVerAutomacao(m) {
  return m.verAutomacao ?? (m.automacao_id ? `automacoes/${m.automacao_id}` : null);
}

/** Converte a resposta do POST (campo "resposta") no formato do histórico (campo "texto"). */
function paraMensagem(r) {
  return { id: r.id, autor: "agente", texto: r.resposta ?? r.texto, tipo: r.tipo, trajetoria: r.trajetoria, uso: r.uso, confirmacao: r.confirmacao, automacao_id: r.automacao_id ?? null, criada_em: r.criada_em };
}

function mensagemDeErro(erro) {
  if (!(erro instanceof ErroApi)) return "Algo deu errado ao enviar. Tente de novo.";
  if (erro.codigo === "limite_atingido") return erro.message;
  if (erro.status === 403) return `${erro.message} Se precisar usar este agente, peça um convite ao dono.`;
  if (erro.status === 504 || erro.status === 502) return "O modelo demorou demais para responder. Tente de novo em instantes.";
  return erro.message;
}

function bolhaUsuario(m, usuario) {
  return h("div", { class: "mensagem usuario" },
    h("div", { class: "avatar", "aria-hidden": "true" }, iniciais(usuario.nome)),
    h("div", { class: "corpo" },
      h("div", { class: "balao" }, m.texto),
      h("div", { class: "meta", style: { justifyContent: "flex-end" } }, formatar.dataHora(m.criada_em)),
    ),
  );
}

const ETIQUETAS = {
  pergunta: ["pergunta", "O agente precisa de uma informação"],
  bloqueio: ["escudo", "Pedido barrado pelas travas de segurança"],
  confirmacao: ["cadeado", "Ação de escrita: precisa da sua confirmação"],
};

function bolhaAgente(m, conversa, usuario, aoConfirmar) {
  const tipo = m.tipo || "final";
  const etiqueta = ETIQUETAS[tipo];
  return h("div", { class: `mensagem agente tipo-${tipo}` },
    h("div", { class: "avatar", "aria-hidden": "true" }, icone("robo")),
    h("div", { class: "corpo" },
      etiqueta ? h("span", { class: `etiqueta-tipo ${tipo}` }, icone(etiqueta[0]), etiqueta[1]) : null,
      h("div", { class: "balao" }, m.texto),
      destinoVerAutomacao(m) ? h("a", { class: "botao pequeno primario ver-automacao", href: `#/${destinoVerAutomacao(m)}` }, icone("automacao"), "Ver automação") : null,
      m.confirmacao ? cartaoConfirmacao(m.confirmacao, conversa, aoConfirmar) : null,
      trajetoria(m.trajetoria),
      h("div", { class: "meta" }, formatar.dataHora(m.criada_em), m.uso ? h("span", { title: "Tokens, latência e custo simulado desta resposta" }, `· ${textoUso(m.uso)}`) : null),
    ),
  );
}

function cartaoConfirmacao(c, conversa, aoConfirmar) {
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
