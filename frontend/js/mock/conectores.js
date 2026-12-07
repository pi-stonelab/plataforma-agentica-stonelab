// Conectores simulados. Respondem no formato de GET /conectores (back-end: ferramentas/integracoes/contas.py).
// Só dados sintéticos (domínios .test e .example) e nenhum token: o estado de cada pessoa guarda apenas
// o nome da conta e a data. "Conectar" liga a conta na hora e devolve o endereço de volta da tela, como o
// retorno do OAuth faria; só o consentimento no serviço de fora é que não existe no mock.

import { ErroApi } from "../api.js";
import { catalogoPara } from "./permissoes.js";

const MENSAGENS = {
  contaInexistente: "Conta não encontrada.",
  perfil: "Seu perfil não liga contas externas.",
  naoLiberado: "Este serviço ainda não foi liberado pela administração da plataforma.",
  jaConectada: "Esta conta já está conectada.",
  naoConectada: "Esta conta não está conectada.",
  semLeituraDeEmails: "Esta conta não lê e-mails.",
  soLeitura: "Esta conta só tem acesso de leitura.",
  rotaNaoPronta: "Essa forma de envio ainda não está pronta. Conecte a conta antes de escolhê-la.",
  jaVinculado: "O Telegram já está vinculado. Desconecte antes de vincular outro chat.",
  dadosDoSmtp: "Dados do SMTP inválidos. Informe usuario e senha (e host, porta e seguranca, se o servidor não for reconhecido).",
  servidorDesconhecido: "Não conheço o servidor deste e-mail. Abra a configuração avançada e informe o servidor, a porta e a segurança.",
  soOauth: "Contas Outlook e Hotmail não aceitam mais senha de app para enviar e-mail. Use o conector Outlook, na lista de Conectores.",
  servidorSmtp: "O servidor SMTP só aceita domínios de teste (.test ou .example) na demonstração.",
  loginSmtp: "O servidor recusou o login. Confira o usuário e a senha de app.",
  tentativasSmtp: "Tentativas demais de testar um SMTP. Tente de novo em alguns minutos.",
  telegramNaoChegou: "O código de vínculo ainda não chegou ao bot. Abra o link no Telegram, toque em Iniciar e confira de novo.",
};

const ROTAS_DE_ENVIO = {
  plataforma: "Conta da plataforma",
  smtp_proprio: "Seu SMTP",
  gmail: "Gmail",
  outlook: "Outlook",
};
// Espelha `ferramentas/integracoes/email/smtp_proprio.PROVEDORES` (sem servidor nem porta: a tela nunca os recebe).
const PROVEDORES_SMTP = [
  { id: "gmail", nome: "Gmail", dominios: ["gmail.com", "googlemail.com"], aviso: null },
  { id: "yahoo", nome: "Yahoo", dominios: ["yahoo.com", "yahoo.com.br", "ymail.com"], aviso: null },
  { id: "icloud", nome: "iCloud", dominios: ["icloud.com", "me.com", "mac.com"], aviso: null },
  { id: "outlook", nome: "Outlook e Hotmail", dominios: ["outlook.com", "outlook.com.br", "hotmail.com", "hotmail.com.br", "live.com", "msn.com"], aviso: MENSAGENS.soOauth },
];
const NAO_CONFIGURADAS = ["jira"]; // a plataforma ainda não registrou o app da Atlassian: mostra o estado "não configurado"
const MINUTO_MS = 60000;
const TENTATIVAS_DE_SMTP_POR_JANELA = 5;
const JANELA_DE_SMTP_MS = 10 * MINUTO_MS;
const VALIDADE_DO_VINCULO_MS = 10 * MINUTO_MS;
const CONFERENCIAS_ATE_VINCULAR = 2;

// leitura/escrita: o cartão tem acesso desse tipo. deEscrita: as ferramentas que só funcionam com a escrita liberada.
// leituraDeEmails: o cartão pode, se a pessoa permitir, ler a caixa de entrada; deLeituraDeEmails: as ferramentas que dependem disso.
const CARTOES = [
  { nome: "gmail", rotulo: "Gmail", forma: "oauth", leitura: false, escrita: true, deEscrita: [],
    leituraDeEmails: true, deLeituraDeEmails: ["buscar_emails_gmail"],
    descricao: "Envia e-mails pela sua conta Google. Só lê a sua caixa de entrada se você permitir.",
    ferramentas: ["enviar_email", "buscar_emails_gmail"] },
  { nome: "google_agenda", rotulo: "Google Agenda", forma: "oauth", leitura: true, escrita: true, deEscrita: ["criar_evento_agenda"],
    descricao: "Lê a sua agenda e, se você permitir, cria eventos.", ferramentas: ["listar_eventos_agenda", "criar_evento_agenda"] },
  { nome: "google_drive", rotulo: "Google Drive", forma: "oauth", leitura: true, escrita: true, deEscrita: ["adicionar_linha_planilha", "criar_planilha"],
    descricao: "Busca arquivos e lê planilhas e documentos. Com a sua permissão, escreve em planilhas.",
    ferramentas: ["buscar_arquivos", "ler_planilha", "ler_documento", "adicionar_linha_planilha", "criar_planilha"] },
  { nome: "outlook", rotulo: "Outlook", forma: "oauth", leitura: false, escrita: true, deEscrita: [],
    descricao: "Envia e-mails pela sua conta Microsoft. Não lê a sua caixa.", ferramentas: ["enviar_email"] },
  { nome: "microsoft_calendario", rotulo: "Calendário (Microsoft)", forma: "oauth", leitura: true, escrita: true, deEscrita: ["criar_evento_agenda"],
    descricao: "Lê a sua agenda e, se você permitir, cria eventos.", ferramentas: ["listar_eventos_agenda", "criar_evento_agenda"] },
  { nome: "onedrive", rotulo: "OneDrive", forma: "oauth", leitura: true, escrita: true, deEscrita: ["adicionar_linha_planilha", "criar_planilha"],
    descricao: "Busca arquivos e lê planilhas e documentos. Com a sua permissão, escreve em planilhas.",
    ferramentas: ["buscar_arquivos", "ler_planilha", "ler_documento", "adicionar_linha_planilha", "criar_planilha"] },
  { nome: "slack", rotulo: "Slack", forma: "oauth", leitura: false, escrita: true, deEscrita: [],
    descricao: "Publica mensagens nos canais liberados, com o seu nome.", ferramentas: ["enviar_mensagem_slack"] },
  { nome: "jira", rotulo: "Jira", forma: "oauth", leitura: true, escrita: true, deEscrita: ["abrir_chamado_jira", "comentar_chamado_jira"],
    descricao: "Consulta chamados e, se você permitir, abre e comenta, com o seu nome.",
    ferramentas: ["consultar_chamado_jira", "abrir_chamado_jira", "comentar_chamado_jira"] },
  { nome: "smtp_proprio", rotulo: "Seu SMTP", forma: "smtp", leitura: false, escrita: true, deEscrita: [],
    descricao: "Envia e-mails pelo servidor de e-mail que você cadastra. Só envio.", ferramentas: ["enviar_email"] },
  { nome: "telegram", rotulo: "Telegram", forma: "telegram", leitura: false, escrita: true, deEscrita: [],
    descricao: "Recebe no seu chat os avisos que o agente enviar para você.", ferramentas: ["enviar_aviso_telegram"] },
];

const PLATAFORMA = [
  { nome: "email", rotulo: "E-mail (SMTP)", estado: "conectado", modo: "real", saude: "ok", servicos: [], ferramentas: ["enviar_email"] },
  { nome: "email_leitura", rotulo: "E-mail (leitura, IMAP)", estado: "nao_configurado", modo: "desligado", saude: "desligada", servicos: [], ferramentas: ["buscar_emails"] },
  { nome: "apis_publicas", rotulo: "APIs públicas (CEP e câmbio)", estado: "conectado", modo: "real", saude: "sem_chamadas",
    servicos: [{ nome: "viacep", saude: "sem_chamadas" }, { nome: "ptax", saude: "sem_chamadas" }],
    ferramentas: ["consultar_cotacao_moeda", "consultar_endereco_cep"] },
];

const INTERNOS = [
  { nome: "crm", rotulo: "CRM de atendimento", ferramentas: ["consultar_cliente"] },
  { nome: "sql", rotulo: "Core de pagamentos, cadastro, cobrança e disputas", ferramentas: ["consultar_transacoes_cliente", "listar_faturas_em_atraso"] },
  { nome: "bigquery", rotulo: "Base analítica", ferramentas: ["resumir_receita_periodo"] },
  { nome: "datahub", rotulo: "Dicionário de dados", ferramentas: ["buscar_conjuntos_dados"] },
  { nome: "anexos", rotulo: "Anexos do chat", ferramentas: ["ler_arquivo_anexado", "entregar_arquivo"] },
].map((item) => ({ ...item, estado: "conectado", modo: "simulado", saude: "ok", servicos: [] }));

const cartaoDe = (nome) => CARTOES.find((c) => c.nome === nome);
const haMinutos = (minutos) => new Date(Date.now() - minutos * MINUTO_MS).toISOString();

/** O que a pessoa já tem ligado na primeira vez que abre a tela (a Carla serve de exemplo da demonstração). */
export function estadoInicial(usuario) {
  const pessoa = { contas: {}, envio: "plataforma", tentativasSmtp: [], conferenciasTelegram: 0 };
  if (usuario.id === "u-carla") {
    pessoa.contas.google_agenda = { conta: usuario.email, desde: haMinutos(2 * 24 * 60), escrita: false };
    pessoa.contas.google_drive = { conta: usuario.email, desde: haMinutos(24 * 60), escrita: true };
    pessoa.contas.smtp_proprio = { conta: usuario.email, desde: haMinutos(3 * 60), escrita: true };
  }
  return pessoa;
}

function exigirPessoaQueLiga(usuario) {
  if (["AdminGlobal", "Auditor", "GestorDeAcessos"].includes(usuario.perfil)) throw new ErroApi(403, MENSAGENS.perfil);
}

function exigirCartao(nome) {
  const cartao = cartaoDe(nome);
  if (!cartao) throw new ErroApi(404, MENSAGENS.contaInexistente);
  return cartao;
}

const estadoDoCartao = (pessoa, cartao) =>
  NAO_CONFIGURADAS.includes(cartao.nome) ? "nao_configurado" : pessoa.contas[cartao.nome] ? "conectado" : "disponivel";

function acoesDoCartao(pessoa, cartao) {
  const estado = estadoDoCartao(pessoa, cartao);
  if (estado === "nao_configurado") return [];
  if (cartao.forma === "smtp") return estado === "conectado" ? ["configurar", "desconectar"] : ["configurar"];
  if (cartao.forma === "telegram") return estado === "conectado" ? ["desconectar"] : ["vincular"];
  const ligada = pessoa.contas[cartao.nome];
  if (estado === "disponivel") {
    return [
      "conectar",
      ...(cartao.leitura ? ["conectar_com_escrita"] : []),
      ...(cartao.leituraDeEmails ? ["conectar_com_leitura_de_emails"] : []),
    ];
  }
  return [
    ...(cartao.leitura && !ligada.escrita ? ["permitir_escrita"] : []),
    ...(cartao.leituraDeEmails && !ligada.leituraDeEmails ? ["permitir_leitura_de_emails"] : []),
    "desconectar",
  ];
}

function acessoDoCartao(pessoa, cartao) {
  const ligada = pessoa.contas[cartao.nome];
  if (!ligada || estadoDoCartao(pessoa, cartao) !== "conectado") return { leitura: false, escrita: false };
  if (cartao.forma !== "oauth") return { leitura: false, escrita: true };
  return {
    leitura: cartao.leitura || Boolean(cartao.leituraDeEmails && ligada.leituraDeEmails),
    escrita: cartao.escrita && ligada.escrita,
  };
}

function ferramentasDe(nomes, fichas, usaveis = null) {
  const lista = nomes
    .filter((nome) => fichas[nome])
    .map((nome) => ({ nome, descricao: fichas[nome].descricao, liberada: fichas[nome].liberada && (!usaveis || usaveis.includes(nome)) }));
  return { ferramentas: lista, ferramentas_liberadas: lista.filter((f) => f.liberada).length };
}

function cartaoParaApi(pessoa, cartao, fichas) {
  const estado = estadoDoCartao(pessoa, cartao);
  const acesso = acessoDoCartao(pessoa, cartao);
  const ligada = pessoa.contas[cartao.nome];
  const usaveis = estado === "conectado"
    ? cartao.ferramentas.filter((nome) =>
      (acesso.escrita || !cartao.deEscrita.includes(nome)) && (acesso.leitura || !cartao.deLeituraDeEmails?.includes(nome)))
    : [];
  return {
    nome: cartao.nome,
    rotulo: cartao.rotulo,
    descricao: cartao.descricao,
    estado,
    conta: estado === "conectado" ? ligada.conta : null,
    desde: estado === "conectado" ? ligada.desde : null,
    acesso,
    saude: cartao.forma === "smtp" ? null : estado === "nao_configurado" ? "desligada" : "ok",
    acoes: acoesDoCartao(pessoa, cartao),
    ...ferramentasDe(cartao.ferramentas, fichas, usaveis),
  };
}

function envioParaApi(pessoa) {
  return {
    preferencia: pessoa.envio,
    opcoes: Object.entries(ROTAS_DE_ENVIO).map(([valor, rotulo]) => ({ valor, rotulo, pronta: rotaPronta(pessoa, valor) })),
  };
}

const rotaPronta = (pessoa, rota) => rota === "plataforma" || estadoDoCartao(pessoa, cartaoDe(rota)) === "conectado";

/** O texto do campo "Enviado por" da confirmação de e-mail: a conta de onde a mensagem sai. */
export function enviadoPor(usuario, pessoa) {
  const ligada = pessoa.contas[pessoa.envio];
  return pessoa.envio === "plataforma" || !ligada ? `${ROTAS_DE_ENVIO.plataforma} (plataforma@stonelab.test)` : `${ligada.conta} (${ROTAS_DE_ENVIO[pessoa.envio]})`;
}

const linhaDaIntegracao = (linha, fichas) => ({ ...linha, ...ferramentasDe(linha.ferramentas, fichas) });

export function listar(usuario, pessoa) {
  if (usuario.perfil === "GestorDeAcessos") throw new ErroApi(403, MENSAGENS.perfil);
  const fichas = Object.fromEntries(catalogoPara(usuario).map((f) => [f.nome, f]));
  const resposta = {
    armazenamento_ativo: true,
    suas_contas: [],
    plataforma: PLATAFORMA.map((linha) => linhaDaIntegracao(linha, fichas)),
    internos: INTERNOS.map((linha) => linhaDaIntegracao(linha, fichas)),
  };
  if (!["AdminGlobal", "Auditor"].includes(usuario.perfil)) {
    resposta.suas_contas = CARTOES.map((cartao) => cartaoParaApi(pessoa, cartao, fichas));
    resposta.envio_de_email = envioParaApi(pessoa);
    resposta.provedores_smtp = PROVEDORES_SMTP;
  }
  return resposta;
}

export function autorizar(usuario, pessoa, nome, { escrita = false, leituraDeEmails = false } = {}) {
  exigirPessoaQueLiga(usuario);
  const cartao = exigirCartao(nome);
  if (cartao.forma !== "oauth") throw new ErroApi(404, MENSAGENS.contaInexistente);
  if (estadoDoCartao(pessoa, cartao) === "nao_configurado") throw new ErroApi(503, MENSAGENS.naoLiberado);
  if (escrita && !cartao.escrita) throw new ErroApi(422, MENSAGENS.soLeitura);
  if (leituraDeEmails && !cartao.leituraDeEmails) throw new ErroApi(422, MENSAGENS.semLeituraDeEmails);
  const ligada = pessoa.contas[nome];
  if (ligada && (!escrita || ligada.escrita) && (!leituraDeEmails || ligada.leituraDeEmails)) {
    throw new ErroApi(409, MENSAGENS.jaConectada);
  }
  pessoa.contas[nome] = {
    conta: usuario.email,
    desde: ligada?.desde ?? new Date().toISOString(),
    escrita: cartao.leitura ? Boolean(escrita || ligada?.escrita) : true,
    leituraDeEmails: Boolean(leituraDeEmails || ligada?.leituraDeEmails),
  };
  return { url: `#/conectores?conectado=${nome}` };
}

export function desconectar(usuario, pessoa, nome) {
  exigirPessoaQueLiga(usuario);
  const cartao = exigirCartao(nome);
  if (!pessoa.contas[nome]) throw new ErroApi(409, MENSAGENS.naoConectada);
  delete pessoa.contas[nome];
  return { nome: cartao.nome, estado: estadoDoCartao(pessoa, cartao) };
}

export function configurarSmtp(usuario, pessoa, corpo) {
  exigirPessoaQueLiga(usuario);
  const servidor = ["host", "porta", "seguranca"].map((campo) => corpo?.[campo]);
  const servidorInformado = servidor.some((valor) => valor !== undefined && valor !== null);
  const valido = ["usuario", "senha"].every((campo) => typeof corpo?.[campo] === "string" && corpo[campo].trim())
    && (!servidorInformado || (typeof corpo.host === "string" && corpo.host.trim()
      && Number.isInteger(corpo.porta) && ["starttls", "ssl"].includes(corpo.seguranca)));
  if (!valido) throw new ErroApi(422, MENSAGENS.dadosDoSmtp);

  const dominio = corpo.usuario.trim().split("@").at(-1).toLowerCase();
  const provedor = PROVEDORES_SMTP.find((p) => p.dominios.includes(dominio));
  if (!servidorInformado) {
    if (!provedor) throw new ErroApi(422, MENSAGENS.servidorDesconhecido);
    if (provedor.aviso) throw new ErroApi(422, provedor.aviso);
  }

  const recentes = pessoa.tentativasSmtp.filter((quando) => Date.now() - quando < JANELA_DE_SMTP_MS);
  if (recentes.length >= TENTATIVAS_DE_SMTP_POR_JANELA) throw new ErroApi(429, MENSAGENS.tentativasSmtp);
  pessoa.tentativasSmtp = [...recentes, Date.now()];

  // Provedor conhecido: o mock aceita sem falar com ninguém. Servidor informado: só domínios de teste.
  if (servidorInformado && !/\.(test|example)$/i.test(corpo.host.trim())) throw new ErroApi(502, MENSAGENS.servidorSmtp);
  if (corpo.senha.replace(/\s/g, "").length < 4) throw new ErroApi(422, MENSAGENS.loginSmtp);
  const remetente = (corpo.remetente || corpo.usuario).trim();
  pessoa.contas.smtp_proprio = { conta: remetente, desde: new Date().toISOString(), escrita: true };
  return { nome: "smtp_proprio", estado: "conectado", conta: remetente };
}

export function definirEnvio(usuario, pessoa, valor) {
  exigirPessoaQueLiga(usuario);
  if (!(valor in ROTAS_DE_ENVIO)) throw new ErroApi(422, "Forma de envio inválida.");
  if (!rotaPronta(pessoa, valor)) throw new ErroApi(409, MENSAGENS.rotaNaoPronta);
  pessoa.envio = valor;
  return envioParaApi(pessoa);
}

export function vincularTelegram(usuario, pessoa) {
  exigirPessoaQueLiga(usuario);
  if (pessoa.contas.telegram) throw new ErroApi(409, MENSAGENS.jaVinculado);
  pessoa.conferenciasTelegram = 0;
  return { link: "https://t.me/stonelab_demo_bot?start=codigo-de-demonstracao", expira_em: new Date(Date.now() + VALIDADE_DO_VINCULO_MS).toISOString() };
}

/** Na demonstração o vínculo "chega" na segunda conferência, para mostrar o aviso de que ainda não chegou. */
export function conferirTelegram(usuario, pessoa) {
  exigirPessoaQueLiga(usuario);
  pessoa.conferenciasTelegram += 1;
  const vinculado = Boolean(pessoa.contas.telegram) || pessoa.conferenciasTelegram >= CONFERENCIAS_ATE_VINCULAR;
  if (vinculado && !pessoa.contas.telegram) {
    pessoa.contas.telegram = { conta: "Chat privado do Telegram", desde: new Date().toISOString(), escrita: true };
  }
  return { vinculado, conta: pessoa.contas.telegram?.conta ?? null, aviso: vinculado ? null : MENSAGENS.telegramNaoChegou };
}
