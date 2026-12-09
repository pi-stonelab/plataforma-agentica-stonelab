// Chat: enviar solicitações, ver respostas e acompanhar a execução (slide 9).
// Rotas: GET /conversas, POST /conversas, GET /conversas/{id}, POST /conversas/{id}/mensagens,
//        POST /conversas/{id}/confirmacoes/{cid} (Sprint 3), GET /agentes (para nova conversa).
// Conversas de automação (origem "automacao") ganham uma faixa no topo e, enquanto uma prévia espera decisão,
// a caixa de texto fica bloqueada: a automação só continua depois que a pessoa responde ao cartão.
// #/chat/novo/<agenteId>?texto=... abre a conversa com o texto já na caixa (a pessoa completa e envia).
// Com &enviar=1 (pergunta rápida do Início) o texto já segue como primeira mensagem.
import { api, ErroApi } from "../api.js";
import { CONFIG } from "../config.js";
import { sessao } from "../sessao.js";
import { h, formatar, textoComNegrito, semNegrito } from "../util.js";
import { icone } from "../icones.js";
import { carregando, caixaErro, vazio, trajetoria, itemPassoHumano, textoUso, avisoDeLimite } from "./componentes.js";
import { itemConversa } from "./painel.js";
import { textoDoMomento } from "./automacaoPecas.js";
import { cartaoConfirmacao } from "./cartaoConfirmacao.js";

const SUGESTOES = {
  consultar_cliente: "Qual a situação do cliente CLI-0001?",
  consultar_transacoes_cliente: "Mostre as transações do CLI-0002",
  calcular_multa_atraso: "Calcule a multa de uma fatura de R$ 1.250,00 com 15 dias de atraso",
  consultar_endereco_cep: "Qual o endereço do CEP 01310-100?",
  enviar_email: "Envie o resumo da semana por e-mail para contador@escritorio.example",
  resumir_receita_periodo: "Qual foi a receita da última semana?",
  listar_tickets_cliente: "Liste os chamados abertos do CLI-0003",
};


const AJUDA_DA_PREVIA = "Responda ao cartão acima para a automação continuar";
const AJUDA_DA_PERGUNTA = "Responda para a automação continuar";

const FILTROS_DA_LISTA = [["todas", "Todas"], ["minhas", "Manuais"], ["automaticas", "Automáticas"]];
const GRUPOS_POR_DIA = ["Hoje", "Ontem", "Antes"];
const MS_POR_DIA = 86_400_000;

/** "Hoje", "Ontem" ou "Antes", pelo dia do calendário (não por 24 h corridas). */
function grupoDoDia(iso) {
  const inicioDoDia = (data) => new Date(data.getFullYear(), data.getMonth(), data.getDate()).getTime();
  const dias = Math.round((inicioDoDia(new Date()) - inicioDoDia(new Date(iso))) / MS_POR_DIA);
  return GRUPOS_POR_DIA[Math.min(Math.max(dias, 0), GRUPOS_POR_DIA.length - 1)];
}

export function telaChat({ parametros, consulta, ir, atualizarUsuario, atualizarSelo }) {
  const [primeiro, segundo] = parametros;
  const texto = consulta?.get("texto") ?? "";
  const enviarAoAbrir = consulta?.get("enviar") === "1";

  // #/chat/novo/<agenteId>: cria a conversa e troca a URL (o texto inicial segue junto)
  if (primeiro === "novo" && segundo) {
    const elemento = h("div", { class: "conteudo" }, carregando("Abrindo conversa…"));
    api.abrirConversa(segundo)
      .then((c) => {
        const rota = `chat/${c.id}${texto ? `?texto=${encodeURIComponent(texto)}${enviarAoAbrir ? "&enviar=1" : ""}` : ""}`;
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
  let conversas = [];
  let filtroDaLista = "todas";
  const botoesDoFiltro = FILTROS_DA_LISTA.map(([valor, rotulo]) => h("button", {
    type: "button", "aria-pressed": String(valor === filtroDaLista),
    onclick: () => {
      filtroDaLista = valor;
      botoesDoFiltro.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.valor === valor)));
      desenharLista();
    },
    dataset: { valor },
  }, rotulo));
  const elemento = h("div", { class: `chat ${conversaId ? "" : "sem-conversa"}` },
    h("aside", { class: "chat-lista", "aria-label": "Conversas" },
      h("div", { class: "cabeca" },
        h("h2", {}, "Conversas"),
        seletorNovaConversa(ir),
        h("div", { class: "filtro-segmentado", role: "group", "aria-label": "Filtrar conversas" }, botoesDoFiltro),
      ),
      lista,
    ),
    area,
  );

  /** Conversas do filtro escolhido, em grupos por dia (a API já devolve da mais recente para a mais antiga). */
  function desenharLista() {
    const visiveis = conversas.filter((c) => filtroDaLista === "todas" || (filtroDaLista === "automaticas") === (c.origem === "automacao"));
    if (!visiveis.length) {
      lista.replaceChildren(h("p", { class: "texto-3", style: { padding: "8px 12px" } }, conversas.length ? "Nenhuma conversa neste filtro." : "Nenhuma conversa ainda."));
      return;
    }
    const grupos = new Map();
    for (const c of visiveis) {
      const nome = grupoDoDia(c.atualizada_em);
      grupos.set(nome, [...(grupos.get(nome) ?? []), c]);
    }
    lista.replaceChildren(...[...grupos].map(([nome, itens]) => h("section", { class: "grupo-conversas", "aria-label": nome },
      h("h3", { class: "grupo-titulo" }, nome),
      h("div", { class: "lista-conversas" }, itens.map((c) => itemConversa(c, conversaId))),
    )));
  }

  const carregarLista = () => api.conversas()
    .then((cs) => { conversas = cs; desenharLista(); })
    .catch((erro) => lista.replaceChildren(caixaErro(erro)));
  carregarLista();

  if (!conversaId) {
    area.append(vazio("chat", "Escolha uma conversa", "Ou comece uma nova escolhendo um agente acima."));
    return { elemento };
  }

  area.append(carregando("Carregando conversa…"));
  let ativo = true;
  api.conversa(conversaId)
    .then((conversa) => ativo && montarConversa(area, conversa, () => Promise.allSettled([atualizarUsuario(), carregarLista(), atualizarSelo()]), texto, enviarAoAbrir))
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

function montarConversa(area, conversa, atualizarUsuario, textoInicial = "", enviarAoAbrir = false) {
  const agente = conversa.agente;
  const automatica = conversa.origem === "automacao";
  const confirmacoes = conversa.mensagens.map((m) => m.confirmacao).filter(Boolean);
  let tipoDaUltimaResposta = conversa.mensagens.filter((m) => m.autor === "agente").at(-1)?.tipo ?? null;
  const mensagens = h("div", { class: "mensagens", role: "log", "aria-live": "polite", "aria-label": "Mensagens" });
  const avisoComposicao = h("div", { class: "erro-caixa", role: "alert", hidden: true });
  const campo = h("textarea", {
    class: "entrada", rows: 1, maxlength: 2000, placeholder: "Escreva uma mensagem…", "aria-label": "Mensagem", "aria-describedby": "ajuda-automacao",
  });
  const botao = h("button", { class: "botao primario", type: "submit", title: "Enviar (Enter)" }, icone("enviar"), h("span", { class: "sr" }, "Enviar"));
  const sugestoes = h("div", { class: "sugestoes" });
  const ajudaDaAutomacao = h("div", { class: "ajuda-automacao", id: "ajuda-automacao", role: "status", hidden: true });
  const lugarDoAvisoDeLimite = h("div", { class: "lugar-aviso-limite" });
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
    campo.placeholder = !podeEnviar ? motivoSemPermissao : previaPendente ? "Esperando a sua decisão no cartão" : "Escreva uma mensagem…";
    const mostrarAjuda = podeEnviar && (previaPendente || respondendoPergunta);
    ajudaDaAutomacao.hidden = !mostrarAjuda;
    ajudaDaAutomacao.classList.toggle("bloqueio", previaPendente);
    ajudaDaAutomacao.replaceChildren(...(mostrarAjuda
      ? [icone(previaPendente ? "cadeado" : "pergunta"), previaPendente ? AJUDA_DA_PREVIA : AJUDA_DA_PERGUNTA]
      : []));
  }

  /** Em 100% do limite do mês, o aviso fica em cima da caixa de mensagem (fora do chat ele aparece no topo da tela). */
  function desenharAvisoDeLimite() {
    const aviso = avisoDeLimite(sessao.usuario?.uso_mes);
    lugarDoAvisoDeLimite.replaceChildren(...(aviso ? [aviso] : []));
  }

  /** Atualiza o perfil e a lista e, só depois, confere de novo o limite (a mensagem acabou de gastar). */
  const depoisDeMensagem = () => atualizarUsuario().then(desenharAvisoDeLimite);

  /** Guarda o que a resposta trouxe (prévia e tipo) para a caixa de texto saber se pode ficar liberada. */
  function registrarResposta(mensagem) {
    if (mensagem.confirmacao) confirmacoes.push(mensagem.confirmacao);
    tipoDaUltimaResposta = mensagem.tipo ?? "final";
  }

  // Até 860 px quem rola é a página, não a lista de mensagens: lá o fim da conversa entra na tela com scrollIntoView.
  const paginaRola = window.matchMedia("(max-width: 860px)");
  const rolar = () => {
    if (paginaRola.matches) mensagens.lastElementChild?.scrollIntoView({ block: "end" });
    else mensagens.scrollTop = mensagens.scrollHeight;
  };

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
    mensagens.querySelector(".vazio")?.remove();

    const bolhaDaPessoa = bolhaUsuario({ texto, criada_em: new Date().toISOString() });
    mensagens.append(bolhaDaPessoa);
    const passosAoVivo = h("ol", { class: "linha-do-tempo" });
    const rotuloDoStatus = h("span", {}, "O agente está trabalhando…");
    const aoVivo = h("div", { class: "mensagem agente" },
      h("div", { class: "corpo" },
        h("div", { class: "ao-vivo" }, h("div", { class: "linha" }, h("span", { class: "girando" }), rotuloDoStatus), passosAoVivo),
      ),
    );
    mensagens.append(aoVivo);
    rolar();

    try {
      const r = await api.enviarMensagem(conversa.id, texto, {
        aoPasso: (passo) => {
          passosAoVivo.append(itemPassoHumano(passo, passosAoVivo.children.length));
          rotuloDoStatus.textContent = `O agente está trabalhando · passo ${passosAoVivo.children.length} de até ${CONFIG.MAX_PASSOS}`;
          rolar();
        },
      });
      const resposta = paraMensagem(r);
      registrarResposta(resposta);
      aoVivo.replaceWith(bolhaAgente(resposta, conversa, aoConfirmar));
      depoisDeMensagem();
    } catch (erro) {
      aoVivo.remove();
      bolhaDaPessoa.remove();
      // O aviso de limite já está na tela: repetir a mesma frase em vermelho só empilha caixas.
      const limiteJaAvisado = erro instanceof ErroApi && erro.codigo === "limite_atingido" && lugarDoAvisoDeLimite.childElementCount > 0;
      avisoComposicao.textContent = limiteJaAvisado ? "" : mensagemDeErro(erro);
      avisoComposicao.hidden = limiteJaAvisado;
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
    mensagens.append(bolhaAgente(mensagem, conversa, aoConfirmar));
    atualizarComposicao();
    depoisDeMensagem();
    rolar();
    if (!campo.disabled) campo.focus();
  }

  const form = h("form", { onsubmit: (e) => { e.preventDefault(); enviar(campo.value); } }, campo, botao);

  // histórico
  for (const m of conversa.mensagens) {
    mensagens.append(m.autor === "usuario" ? bolhaUsuario(m) : bolhaAgente(m, conversa, aoConfirmar));
  }
  if (!conversa.mensagens.length) {
    mensagens.append(
      h("div", { class: "vazio" },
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
    if (enviarAoAbrir && !campo.disabled) queueMicrotask(() => enviar(textoInicial));
  }

  atualizarComposicao();
  desenharAvisoDeLimite();

  area.replaceChildren(
    h("header", { class: "chat-topo" },
      h("a", { class: "botao fantasma pequeno so-mobile", href: "#/chat", title: "Voltar" }, icone("voltar")),
      h("div", { style: { minWidth: 0, flex: 1 } },
        h("h2", {}, agente.nome),
        h("div", { class: "objetivo" }, agente.objetivo),
      ),
      h("span", { class: "selo", title: agente.ferramentas.join(", ") }, icone("ferramenta"), `${agente.ferramentas.length} ferramentas`),
      agente.ativo === false ? h("span", { class: "selo aviso" }, "Desativado") : null,
    ),
    ...(automatica ? [faixaDaAutomacao(conversa)] : []),
    mensagens,
    h("div", { class: "compositor" }, lugarDoAvisoDeLimite, avisoComposicao, sugestoes, ajudaDaAutomacao, form,
      h("div", { class: "texto-3" }, h("span", { class: "so-teclado" }, "Enter envia · Shift+Enter quebra linha · "), "Não cole senhas nem dados reais."),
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

function bolhaUsuario(m) {
  return h("div", { class: "mensagem usuario" },
    h("div", { class: "corpo" },
      h("div", { class: "balao" }, m.texto),
      h("div", { class: "meta" }, formatar.hora(m.criada_em)),
    ),
  );
}

const ETIQUETAS = {
  pergunta: ["pergunta", "Preciso de uma informação"],
  bloqueio: ["escudo", "Barrado pelas travas de segurança"],
  confirmacao: ["cadeado", "Aguardando a sua confirmação"],
};

/** Botão de texto que copia a resposta; o aviso de "Copiado" some sozinho. */
function botaoCopiar(texto) {
  const rotulo = h("span", { "aria-live": "polite" }, "Copiar resposta");
  const botao = h("button", {
    class: "botao-texto", type: "button",
    onclick: async () => {
      try {
        await navigator.clipboard.writeText(texto);
        rotulo.textContent = "Copiado";
      } catch {
        rotulo.textContent = "Não consegui copiar";
      }
      setTimeout(() => { rotulo.textContent = "Copiar resposta"; }, 2000);
    },
  }, icone("copiar"), rotulo);
  return botao;
}

function bolhaAgente(m, conversa, aoConfirmar) {
  const tipo = m.tipo || "final";
  // O cartão de confirmação já diz em que pé está (revisar, confirmado ou cancelado).
  const etiqueta = m.confirmacao ? null : ETIQUETAS[tipo];
  return h("div", { class: `mensagem agente tipo-${tipo}` },
    h("div", { class: "corpo" },
      h("div", { class: "autoria" }, h("strong", {}, conversa.agente.nome), h("span", { class: "meta" }, formatar.hora(m.criada_em))),
      etiqueta ? h("span", { class: `etiqueta-tipo ${tipo}` }, icone(etiqueta[0]), etiqueta[1]) : null,
      h("div", { class: "balao" }, textoComNegrito(m.texto)),
      destinoVerAutomacao(m) ? h("a", { class: "botao pequeno primario ver-automacao", href: `#/${destinoVerAutomacao(m)}` }, icone("automacao"), "Ver automação") : null,
      m.confirmacao ? cartaoConfirmacao(m.confirmacao, conversa, aoConfirmar) : null,
      trajetoria(m.trajetoria, { uso: m.uso, acoes: m.texto ? [botaoCopiar(semNegrito(m.texto))] : [] }),
    ),
  );
}
