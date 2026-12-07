// Conectores: as contas externas que cada pessoa liga (Gmail, Agenda, Drive, Outlook, Slack, Jira, SMTP, Telegram)
// e o estado das integrações da plataforma. Rotas: GET /conectores, GET /conectores/{nome}/autorizar,
// DELETE /conectores/{nome}, POST /conectores/smtp, PUT /conectores/preferencias, POST /conectores/telegram/{vincular,conferir}.
// Token, senha e chat nunca chegam aqui: a API só devolve o nome da conta e o que ela permite.
import { api } from "../api.js";
import { h, formatar } from "../util.js";
import { icone } from "../icones.js";
import { carregando, caixaErro } from "./componentes.js";
import { abrirDialogoConectar } from "./dialogoConectar.js";
import { abrirDialogoSmtp } from "./dialogoSmtp.js";

const SIGLAS = {
  gmail: "G", google_agenda: "G", google_drive: "G",
  outlook: "M", microsoft_calendario: "M", onedrive: "M",
  slack: "#", jira: "J", smtp_proprio: "@", telegram: "T",
};

const SAUDE = {
  ok: { texto: "Funcionando", classe: "ok" },
  sem_chamadas: { texto: "Pronta", classe: "ok" },
  pausada: { texto: "Pausada", classe: "aviso" },
  indisponivel: { texto: "Indisponível", classe: "erro" },
  configuracao_invalida: { texto: "Configuração inválida", classe: "erro" },
  desligada: { texto: "Desligada", classe: "" },
};
const NAO_CONFIGURADO = { texto: "Ainda não configurado", classe: "" };

const MODOS = { real: "Conexão real", simulado: "Simulado", desligado: "Desligado" };
// Ações que pedem uma escolha da pessoa (quadro com caixas) antes de ir ao login do serviço.
const ACOES_COM_ESCOLHA = ["conectar_com_escrita", "conectar_com_leitura_de_emails", "conectar_com_acessos", "permitir_acessos"];
const ACESSOS = { leituraEEscrita: "leitura e escrita", leitura: "somente leitura", escrita: "só envio" };
const ACESSO_DO_GMAIL_COM_LEITURA = "lê a caixa e envia";

// O que a plataforma devolve em `?erro=` depois da volta do serviço (back-end: rotas/conectores.py).
const ERROS_DE_RETORNO = {
  pedido_invalido: "O pedido de conexão não é válido. Comece de novo.",
  recusado: "Você recusou o acesso, então nada foi conectado.",
  erro_do_provedor: "O serviço devolveu um erro. Tente de novo em instantes.",
  autorizacao_recusada: "O pedido de conexão venceu ou já foi usado. Comece de novo.",
  configuracao: "A integração está mal configurada na plataforma. Avise a administração.",
  servico_indisponivel: "O serviço não respondeu. Tente de novo em instantes.",
  indisponivel: "A plataforma não pode guardar contas agora. Avise a administração.",
  site_nao_encontrado: "Não achamos um site do Jira liberado para a sua conta Atlassian. Peça acesso ao site e tente de novo.",
};
const ERRO_DE_RETORNO_PADRAO = "Não foi possível conectar. Tente de novo.";
const LINK_DO_TELEGRAM = /^https:\/\/t\.me\//;
const CODIGO_DO_VINCULO = /^[A-Za-z0-9_-]{16,64}$/;
const USUARIO_DO_BOT = /^[A-Za-z0-9_]{5,32}$/;
const TELEGRAM_WEB = "https://web.telegram.org/";
const INTERVALO_DA_CONFERENCIA_MS = 3000;

/** O código que vai depois de `?start=` no link do bot, ou null se o link vier fora do formato esperado. */
function codigoDoLink(link) {
  try {
    const codigo = new URL(link).searchParams.get("start") ?? "";
    return CODIGO_DO_VINCULO.test(codigo) ? codigo : null;
  } catch {
    return null;
  }
}

/** O @ do bot (sem o arroba) que vem no caminho do link, ou null se o link vier fora do formato esperado. */
function usuarioDoBot(link) {
  try {
    const usuario = new URL(link).pathname.slice(1);
    return USUARIO_DO_BOT.test(usuario) ? usuario : null;
  } catch {
    return null;
  }
}

async function copiar(texto, botao, aoFalhar) {
  const rotulo = botao.textContent;
  try {
    await navigator.clipboard.writeText(texto);
    botao.textContent = "Copiado";
  } catch {
    botao.textContent = "Não consegui copiar";
    aoFalhar?.();
  }
  setTimeout(() => { botao.textContent = rotulo; }, 2500);
}

const vinculoReconhecido = (vinculo) => LINK_DO_TELEGRAM.test(vinculo.link) && vinculo.codigo !== null;

const plural = (quantidade, um, varios) => (quantidade === 1 ? um : varios);
const normalizar = (texto) => String(texto ?? "").normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();

function textoDoAcesso({ leitura, escrita }, cartao) {
  if (leitura && escrita) return cartao.nome === "gmail" ? ACESSO_DO_GMAIL_COM_LEITURA : ACESSOS.leituraEEscrita;
  if (leitura) return ACESSOS.leitura;
  return escrita ? ACESSOS.escrita : "";
}

/** Quando a pessoa chega da volta do OAuth (`#/conectores?conectado=...` ou `?erro=...`), `consulta` traz isso. */
export function telaConectores({ usuario, consulta }) {
  const estado = { dados: null, busca: "", vinculos: new Map(), dialogo: null };
  const retornoDoServico = { conectado: consulta?.get("conectado") ?? null, erro: consulta?.get("erro") ?? null };
  if (retornoDoServico.conectado || retornoDoServico.erro) history.replaceState(null, "", "#/conectores");

  const aviso = h("div", { class: "retorno-conector-lugar" });
  const lista = h("div", { class: "conectores" }, carregando("Carregando conectores…"));

  const elemento = h("div", { class: "conteudo" },
    h("header", { class: "cabecalho-tela" },
      h("div", {},
        h("h1", {}, "Conectores"),
        h("p", { class: "sub" }, "Contas e sistemas que os seus agentes podem usar. Senhas e tokens nunca aparecem aqui."),
      ),
      h("input", {
        class: "entrada busca-conector", type: "search", placeholder: "Buscar conector", "aria-label": "Buscar conector",
        oninput: (e) => { estado.busca = normalizar(e.target.value.trim()); if (estado.dados) desenhar(); },
      }),
    ),
    aviso,
    lista,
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

  function avisarRetornoDoServico() {
    const { conectado, erro } = retornoDoServico;
    if (erro) {
      mostrarAviso("erro", Object.hasOwn(ERROS_DE_RETORNO, erro) ? ERROS_DE_RETORNO[erro] : ERRO_DE_RETORNO_PADRAO);
    } else if (conectado) {
      const cartao = estado.dados.suas_contas.find((c) => c.nome === conectado);
      mostrarAviso("ok", cartao ? `${cartao.rotulo} conectado.` : "Conta conectada.");
    }
  }

  // ---------- ações ----------
  /** Roda uma ação de um botão: bloqueia o botão enquanto espera e mostra o erro no lugar `onde`. */
  async function executar(botao, onde, tarefa) {
    botao.disabled = true;
    onde.hidden = true;
    try {
      await tarefa();
    } catch (e) {
      onde.textContent = e.message;
      onde.hidden = false;
    } finally {
      botao.disabled = false;
    }
  }

  async function recarregar(mensagem = null) {
    estado.dados = await api.conectores();
    desenhar();
    if (mensagem) mostrarAviso("ok", mensagem);
  }

  async function conectar(nome, opcoes = {}) {
    const { url } = await api.autorizarConector(nome, opcoes);
    location.assign(url);
  }

  /** Serviço com algo a mais para escolher (escrever, ler e-mails): a pessoa escolhe antes de ir ao login. Os outros vão direto. */
  function iniciarConexao(cartao, acoes) {
    if (!ACOES_COM_ESCOLHA.some((acao) => acoes.has(acao))) return conectar(cartao.nome);
    estado.dialogo = abrirDialogoConectar({ cartao, aoContinuar: (escolha) => conectar(cartao.nome, escolha) });
  }

  async function desconectar(cartao) {
    if (!confirm(`Desconectar ${cartao.rotulo}? Os seus agentes deixam de usar essa conta.`)) return;
    await api.desconectarConector(cartao.nome);
    await recarregar(`${cartao.rotulo} desconectado.`);
  }

  function abrirSmtp() {
    estado.dialogo = abrirDialogoSmtp({
      emailSugerido: usuario.email,
      provedores: estado.dados.provedores_smtp ?? [],
      aoConectar: () => recarregar("E-mail próprio (SMTP) conectado."),
    });
  }

  function descartarVinculo(nome) {
    clearTimeout(estado.vinculos.get(nome)?.temporizador);
    estado.vinculos.delete(nome);
  }

  async function vincularTelegram(cartao) {
    descartarVinculo(cartao.nome);
    const { link, expira_em: expiraEm } = await api.vincularTelegram();
    const vinculo = { link, codigo: codigoDoLink(link), bot: usuarioDoBot(link), expiraEm, erro: null, temporizador: null };
    estado.vinculos.set(cartao.nome, vinculo);
    desenhar();
    lista.querySelector("[data-foco-vinculo]")?.focus();
    if (vinculoReconhecido(vinculo)) agendarConferencia(cartao, vinculo);
  }

  async function conferirTelegram(cartao) {
    const resposta = await api.conferirTelegram();
    if (resposta.vinculado) {
      descartarVinculo(cartao.nome);
      await recarregar("Telegram vinculado.");
    }
    return resposta;
  }

  /** Confere sozinha enquanto o link vale: a pessoa só precisa tocar em Iniciar no Telegram. Para ao vincular, cancelar, vencer ou falhar. */
  function agendarConferencia(cartao, vinculo) {
    vinculo.temporizador = setTimeout(async () => {
      if (estado.vinculos.get(cartao.nome) !== vinculo) return;
      if (Date.now() >= Date.parse(vinculo.expiraEm)) return desenhar();
      try {
        if ((await conferirTelegram(cartao)).vinculado) return;
      } catch (erro) {
        vinculo.erro = erro.message;
        return desenhar();
      }
      if (estado.vinculos.get(cartao.nome) === vinculo) agendarConferencia(cartao, vinculo);
    }, INTERVALO_DA_CONFERENCIA_MS);
  }

  async function escolherEnvio(valor) {
    estado.dados.envio_de_email = await api.definirEnvioDeEmail(valor);
    desenhar();
    [...lista.querySelectorAll("[data-envio]")].find((el) => el.dataset.envio === valor)?.focus();
  }

  // ---------- peças ----------
  const botaoDeAcao = (rotulo, cartao, classe, aoClicar, onde) =>
    h("button", { class: `botao pequeno ${classe}`, type: "button", "aria-label": `${rotulo} ${cartao.rotulo}`,
      onclick: (e) => executar(e.currentTarget, onde, aoClicar) }, rotulo);

  const luz = (classe) => h("span", { class: `luz ${classe || "cinza"}`, "aria-hidden": "true" });

  function topo(nome, rotulo, direita) {
    const sigla = SIGLAS[nome] ?? rotulo.trim()[0].toUpperCase();
    return h("div", { class: "topo" }, h("span", { class: "icone-servico", "aria-hidden": "true" }, sigla), h("h3", {}, rotulo), direita);
  }

  function detalheDasFerramentas(resumo, ferramentas, mostrarBloqueio) {
    return h("details", { class: "ferramentas-ligadas" },
      h("summary", {}, resumo),
      h("ul", {}, ferramentas.map((f) =>
        h("li", {}, h("span", { class: "mono nome" }, f.nome), mostrarBloqueio && !f.liberada ? h("span", { class: "selo" }, "bloqueada") : null, h("span", { class: "desc" }, f.descricao)),
      )),
    );
  }

  function resumoDasFerramentas(item, ligada) {
    const total = item.ferramentas.length;
    if (!ligada) return `Libera ${total} ${plural(total, "ferramenta", "ferramentas")} para os seus agentes`;
    const liberadas = item.ferramentas_liberadas;
    return liberadas === total
      ? `${total} ${plural(total, "ferramenta liberada", "ferramentas liberadas")}`
      : `${liberadas} de ${total} ferramentas liberadas`;
  }

  function painelDoTelegram(cartao, vinculo) {
    const aviso = h("div", { class: "erro-caixa", role: "status", hidden: true });
    const cancelar = h("button", { class: "botao fantasma pequeno", type: "button", onclick: () => { descartarVinculo(cartao.nome); desenhar(); } }, "Cancelar");
    const outroCodigo = h("button", { class: "botao pequeno primario", type: "button", "data-foco-vinculo": true,
      onclick: (e) => executar(e.currentTarget, aviso, () => vincularTelegram(cartao)) }, "Gerar outro código");

    const formatoEsperado = vinculoReconhecido(vinculo);
    if (!formatoEsperado || Date.now() >= Date.parse(vinculo.expiraEm)) {
      const motivo = formatoEsperado
        ? "Esse código venceu. Sem problema: gere outro e siga os passos de novo."
        : "O código de vínculo veio num formato inesperado. Gere outro; se acontecer de novo, avise a administração.";
      return h("div", { class: "painel-vinculo" }, h("p", {}, motivo), h("div", { class: "acoes-vinculo" }, outroCodigo, cancelar), aviso);
    }

    const mensagem = `/start ${vinculo.codigo}`;
    const reserva = h("div", { class: "reserva-copia", hidden: true },
      h("p", {}, "Não deu para copiar sozinho. Selecione e copie esta mensagem:"),
      h("code", { class: "mono" }, mensagem),
    );
    const conferirAgora = h("button", { class: "botao pequeno", type: "button",
      onclick: (e) => executar(e.currentTarget, aviso, async () => {
        vinculo.erro = null;
        const resposta = await conferirTelegram(cartao);
        if (!resposta.vinculado) { aviso.textContent = resposta.aviso; aviso.hidden = false; }
      }) }, "Conferir agora");
    const nomeDoBot = vinculo.bot ? `@${vinculo.bot}` : "o bot da plataforma";

    return h("div", { class: "painel-vinculo", role: "group", "aria-label": "Ligar o Telegram" },
      h("p", {}, "Em três passos a plataforma passa a poder te avisar pelo Telegram."),
      h("ol", { class: "passos-vinculo" },
        h("li", {},
          h("span", { class: "titulo-passo" }, "Abra a conversa com o bot"),
          h("p", {}, `Abra o Telegram (no navegador ou no aplicativo), cole o nome do bot${vinculo.bot ? ` (${nomeDoBot})` : ""} na busca e entre na conversa. Se aparecer o botão Iniciar, toque nele primeiro.`),
          h("div", { class: "acoes-vinculo" },
            h("a", { class: "botao pequeno primario", href: TELEGRAM_WEB, target: "_blank", rel: "noopener noreferrer", "data-foco-vinculo": true }, "Abrir o Telegram Web"),
            vinculo.bot
              ? h("button", { class: "botao pequeno", type: "button", onclick: (e) => copiar(nomeDoBot, e.currentTarget) }, "Copiar nome do bot")
              : null,
          ),
        ),
        h("li", {},
          h("span", { class: "titulo-passo" }, "Envie a mensagem de vínculo"),
          h("p", {}, "Copie a mensagem, cole na conversa com o bot e envie. É ela que mostra à plataforma que esse Telegram é seu."),
          h("button", { class: "botao pequeno primario", type: "button",
            onclick: (e) => copiar(mensagem, e.currentTarget, () => { reserva.hidden = false; }) }, "Copiar mensagem"),
          reserva,
        ),
        h("li", {},
          h("span", { class: "titulo-passo" }, "Pronto, é só esperar"),
          h("p", {}, vinculo.erro
            ? "Não consegui conferir agora. Toque em Conferir agora para tentar de novo."
            : "Em alguns segundos este cartão muda sozinho para Conectado. O bot não responde nada, então não estranhe o silêncio."),
        ),
      ),
      vinculo.erro ? h("div", { class: "erro-caixa", role: "alert" }, vinculo.erro) : null,
      h("p", { class: "texto-3" }, `A mensagem vale até ${formatar.hora(vinculo.expiraEm)}. Guardamos só o primeiro nome do seu Telegram e o número da conversa com o bot, cifrado.`),
      h("div", { class: "acoes-vinculo" }, conferirAgora, cancelar),
      aviso,
    );
  }

  function cartaoConta(cartao) {
    const erro = h("div", { class: "erro-caixa", role: "alert", hidden: true });
    const acoes = new Set(cartao.acoes);
    const conectado = cartao.estado === "conectado";
    const naoConfigurado = cartao.estado === "nao_configurado";
    const vinculo = estado.vinculos.get(cartao.nome);

    let direita = null;
    if (conectado) direita = h("span", { class: "selo ok" }, "Conectado");
    else if (naoConfigurado) direita = h("span", { class: "selo" }, NAO_CONFIGURADO.texto);
    else if (acoes.has("conectar")) direita = botaoDeAcao("Conectar", cartao, "primario", () => iniciarConexao(cartao, acoes), erro);
    else if (acoes.has("configurar")) direita = botaoDeAcao("Conectar", cartao, "primario", abrirSmtp, erro);
    else if (acoes.has("vincular")) direita = botaoDeAcao(vinculo ? "Gerar outro código" : "Vincular", cartao, "primario", () => vincularTelegram(cartao), erro);
    else direita = h("span", { class: "selo info" }, "Disponível");

    const corpo = [];
    if (conectado) {
      corpo.push(h("div", { class: "conta" }, luz("ok"), cartao.conta ?? ""));
      const detalhes = [cartao.desde ? `desde ${formatar.data(cartao.desde)}` : null, textoDoAcesso(cartao.acesso, cartao)].filter(Boolean);
      if (detalhes.length) corpo.push(h("div", { class: "meta-conta" }, detalhes.join(" · ")));
    }
    corpo.push(h("div", { class: "desc" }, cartao.descricao));
    if (naoConfigurado) corpo.push(h("div", { class: "texto-3" }, "Ainda não configurado pela plataforma. Avise a administração se você precisa deste serviço."));
    if (conectado && SAUDE[cartao.saude]?.classe && SAUDE[cartao.saude].classe !== "ok") {
      corpo.push(h("div", { class: "servico-instavel" }, luz(SAUDE[cartao.saude].classe), `O serviço está ${SAUDE[cartao.saude].texto.toLowerCase()} agora.`));
    }
    if (cartao.ferramentas.length && !naoConfigurado) {
      corpo.push(detalheDasFerramentas(resumoDasFerramentas(cartao, conectado), cartao.ferramentas, conectado));
    }
    if (vinculo && !conectado) corpo.push(painelDoTelegram(cartao, vinculo));

    const rodape = [];
    if (acoes.has("permitir_escrita")) rodape.push(botaoDeAcao("Permitir escrita", cartao, "", () => conectar(cartao.nome, { escrita: true }), erro));
    if (acoes.has("permitir_leitura_de_emails")) rodape.push(botaoDeAcao("Permitir ler e-mails", cartao, "", () => conectar(cartao.nome, { leituraDeEmails: true }), erro));
    if (acoes.has("permitir_acessos")) rodape.push(botaoDeAcao("Permitir mais acessos", cartao, "", () => iniciarConexao(cartao, acoes), erro));
    if (conectado && acoes.has("configurar")) rodape.push(botaoDeAcao("Reconfigurar", cartao, "", abrirSmtp, erro));
    if (conectado && acoes.has("desconectar")) rodape.push(botaoDeAcao("Desconectar", cartao, "perigo", () => desconectar(cartao), erro));

    return h("section", { class: "cartao cartao-conector", "aria-label": cartao.rotulo },
      topo(cartao.nome, cartao.rotulo, direita),
      h("div", { class: "corpo" }, corpo, erro, rodape.length ? h("div", { class: "rodape-cartao" }, rodape) : null),
    );
  }

  function cartaoDaPlataforma(linha) {
    const ligada = linha.estado === "conectado";
    const saude = ligada ? SAUDE[linha.saude] ?? SAUDE.desligada : NAO_CONFIGURADO;
    const corpo = [];
    if (ligada) {
      corpo.push(h("div", { class: "meta-conta" }, [MODOS[linha.modo], linha.ferramentas.length ? resumoDasFerramentas(linha, true) : null].filter(Boolean).join(" · ")));
      if (linha.servicos.length) {
        corpo.push(h("ul", { class: "servicos" }, linha.servicos.map((s) =>
          h("li", {}, luz(SAUDE[s.saude]?.classe), h("span", { class: "mono" }, s.nome), h("span", { class: "sr" }, `: ${(SAUDE[s.saude] ?? SAUDE.desligada).texto}`)),
        )));
      }
    } else {
      corpo.push(h("div", { class: "texto-3" }, "Ainda não configurado pela plataforma."));
    }
    if (linha.ferramentas.length) corpo.push(detalheDasFerramentas("Ver ferramentas", linha.ferramentas, ligada));
    return h("section", { class: "cartao cartao-conector", "aria-label": linha.rotulo },
      topo(linha.nome, linha.rotulo, h("span", { class: `selo ${saude.classe}` }, saude.texto)),
      h("div", { class: "corpo" }, corpo),
    );
  }

  function faixaDosSistemas(internos) {
    return h("div", { class: "cartao sistemas-stone" },
      h("ul", {}, internos.map((s) => {
        const situacao = s.estado === "conectado" ? SAUDE[s.saude] ?? SAUDE.desligada : NAO_CONFIGURADO;
        return h("li", {}, luz(situacao.classe), s.rotulo, h("span", { class: "sr" }, `: ${situacao.texto.toLowerCase()}`));
      })),
      h("span", { class: "texto-3" }, "Ligados pela plataforma, sem ação sua."),
    );
  }

  function cartaoDeEnvio(envio) {
    const erro = h("div", { class: "erro-caixa", role: "alert", hidden: true });
    const escolhida = envio.opcoes.find((o) => o.valor === envio.preferencia);
    return h("section", { class: "cartao cartao-envio", "aria-label": "Enviar e-mails por" },
      h("div", { class: "linha" },
        h("h3", { id: "titulo-envio" }, "Enviar e-mails por"),
        h("div", { class: "seletor-envio", role: "group", "aria-labelledby": "titulo-envio" }, envio.opcoes.map((o) =>
          h("button", {
            class: "chip", type: "button", "data-envio": o.valor, "aria-pressed": String(o.valor === envio.preferencia),
            disabled: !o.pronta,
            title: o.pronta ? null : "Conecte esta conta antes de escolher essa opção.",
            onclick: (e) => executar(e.currentTarget, erro, () => escolherEnvio(o.valor)),
          }, o.rotulo),
        )),
      ),
      escolhida && !escolhida.pronta
        ? h("div", { class: "servico-instavel" }, luz("aviso"), `${escolhida.rotulo} não está pronto. Os e-mails não saem até você conectar a conta ou escolher outra forma.`)
        : null,
      envio.opcoes.some((o) => !o.pronta) ? h("div", { class: "texto-3" }, "As opções apagadas ficam disponíveis depois que você conecta a conta.") : null,
      h("div", { class: "texto-3" }, "Todo envio passa por prévia e confirmação sua."),
      erro,
    );
  }

  // ---------- tela ----------
  const grade = (colunas, itens) => h("div", { class: `grade colunas-${colunas} grade-conectores` }, itens);

  function secao(titulo, quantidade, conteudo) {
    const id = `secao-${normalizar(titulo).replace(/\W+/g, "-")}`;
    return h("section", { class: "secao-conectores", "aria-labelledby": id },
      h("div", { class: "secao-rotulo" }, h("h2", { id }, titulo), h("span", {}, quantidade)),
      conteudo,
    );
  }

  const combina = (item) =>
    !estado.busca || normalizar([item.nome, item.rotulo, item.descricao, ...(item.ferramentas ?? []).map((f) => f.nome ?? f)].join(" ")).includes(estado.busca);

  function desenhar() {
    const { dados } = estado;
    const liga = dados.suas_contas.length > 0;
    const buscando = estado.busca !== "";
    const blocos = [];

    if (liga && !dados.armazenamento_ativo) {
      blocos.push(h("div", { class: "retorno-conector aviso", role: "status" }, icone("alerta"),
        h("span", {}, "A plataforma ainda não tem onde guardar contas com segurança, então por enquanto não dá para conectar contas. Avise a administração.")));
    }
    if (!liga) {
      blocos.push(h("div", { class: "retorno-conector info", role: "note" }, icone("info"),
        h("span", {}, "O seu perfil não liga contas pessoais. Abaixo está o estado das integrações da plataforma.")));
    }

    if (liga) {
      const contas = dados.suas_contas.filter(combina);
      const conectadas = contas.filter((c) => c.estado === "conectado");
      const disponiveis = contas.filter((c) => c.estado !== "conectado");
      if (conectadas.length || !buscando) {
        blocos.push(secao("Suas contas conectadas", conectadas.length, conectadas.length
          ? grade(2, conectadas.map(cartaoConta))
          : h("div", { class: "cartao texto-3" }, "Nenhuma conta conectada ainda. Conecte uma abaixo para liberar mais ferramentas aos seus agentes.")));
      }
      if (dados.envio_de_email && combina({ nome: "envio", rotulo: "Enviar e-mails por", ferramentas: ["enviar_email"] })) {
        blocos.push(cartaoDeEnvio(dados.envio_de_email));
      }
      if (disponiveis.length) blocos.push(secao("Disponíveis para você", disponiveis.length, grade(2, disponiveis.map(cartaoConta))));
    }

    const plataforma = dados.plataforma.filter(combina);
    if (plataforma.length) blocos.push(secao("Integrações da plataforma", plataforma.length, grade(3, plataforma.map(cartaoDaPlataforma))));
    const internos = dados.internos.filter(combina);
    if (internos.length) blocos.push(secao("Sistemas da Stone (simulados)", internos.length, faixaDosSistemas(internos)));

    const semResultado = buscando && !blocos.some((b) => b.classList.contains("secao-conectores") || b.classList.contains("cartao-envio"));
    lista.replaceChildren(...(semResultado ? [h("div", { class: "vazio" }, icone("lupa"), h("h3", {}, "Nenhum conector encontrado"), h("p", {}, "Tente outro nome ou limpe a busca."))] : blocos));
  }

  async function carregar() {
    lista.replaceChildren(carregando("Carregando conectores…"));
    try {
      estado.dados = await api.conectores();
    } catch (erro) {
      lista.replaceChildren(caixaErro(erro, carregar));
      return;
    }
    desenhar();
    avisarRetornoDoServico();
  }
  carregar();

  return {
    elemento,
    limpar: () => {
      estado.dialogo?.fechar();
      [...estado.vinculos.keys()].forEach(descartarVinculo);
    },
  };
}
