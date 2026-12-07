// Passo a passo da senha de app, por provedor de e-mail (o id é o de `provedores_smtp`, em GET /conectores).
// Os sites dos provedores mudam de tela de tempos em tempos: por isso são poucos passos e o botão abre a página oficial.

const NOME_DO_APP = "Stonelab";
const SO_APARECE_UMA_VEZ = "Copie a senha na hora: ela só é mostrada uma vez.";
const COLAR_AQUI = "Volte para esta janela e cole no campo Senha de app.";

export const TUTORIAIS = {
  gmail: {
    pagina: "https://myaccount.google.com/apppasswords",
    botao: "Abrir senhas de app do Google",
    passos: [
      "Ative a verificação em duas etapas na sua conta Google. Sem ela, a opção de senha de app não existe.",
      "Abra a página de senhas de app e entre na sua conta.",
      `Dê um nome à senha, por exemplo ${NOME_DO_APP}, e clique em Criar.`,
      `${SO_APARECE_UMA_VEZ} São 16 letras e pode colar com os espaços.`,
      COLAR_AQUI,
    ],
    dica: "Não aparece a opção? Ela some em contas que usam só chave de segurança, na Proteção Avançada e em algumas contas de trabalho ou escola.",
  },
  yahoo: {
    pagina: "https://login.yahoo.com/account/security",
    botao: "Abrir segurança da conta Yahoo",
    passos: [
      "Abra a página de segurança da conta Yahoo e entre.",
      "Clique em gerar (ou criar) senha de app.",
      `Dê um nome à senha, por exemplo ${NOME_DO_APP}, e confirme.`,
      SO_APARECE_UMA_VEZ,
      COLAR_AQUI,
    ],
  },
  icloud: {
    pagina: "https://account.apple.com",
    botao: "Abrir conta Apple",
    passos: [
      "Ative a autenticação de dois fatores no seu ID Apple. Sem ela, a senha de app não existe.",
      "Entre na conta Apple e abra Login e Segurança, depois Senhas de app.",
      `Gere uma nova senha com o nome ${NOME_DO_APP}.`,
      `${SO_APARECE_UMA_VEZ} Ela tem o formato xxxx-xxxx-xxxx-xxxx, com os traços.`,
      COLAR_AQUI,
    ],
    dica: "Se a Apple pedir para continuar em outro aparelho seu, siga o aviso que aparece nele.",
  },
};

export const TUTORIAL_GERAL = {
  passos: [
    "Entre nas configurações de segurança da conta do seu e-mail.",
    "Procure por senha de app (ou senha de aplicativo). Quase todo provedor exige a verificação em duas etapas ligada antes.",
    `Gere uma senha com o nome ${NOME_DO_APP}. ${SO_APARECE_UMA_VEZ}`,
    COLAR_AQUI,
  ],
  dica: "E-mail de empresa ou de escola: se você não achar a opção, o setor de TI pode ter desligado. Peça a ele a senha de app ou o servidor de saída (SMTP).",
};
