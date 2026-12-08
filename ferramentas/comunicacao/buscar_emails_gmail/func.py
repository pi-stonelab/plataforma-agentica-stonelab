"""Mensagens da caixa de entrada do Gmail de quem pede, num período. Só lê, e só se a pessoa permitiu."""

from datetime import timedelta

from ferramentas import lojista
from ferramentas.base import ErroFerramenta, Ferramenta
from ferramentas.escritorio import exigir_limite
from ferramentas.integracoes import conector

LIMITE_PADRAO = 5
LIMITE_MAXIMO = 10
DIAS_PADRAO = 7
DIAS_NO_MAXIMO = 31
TAMANHO_DO_FILTRO = 120
MENSAGEM_SEM_PERMISSAO = (
    "Esta pessoa ainda não permitiu que a plataforma leia a caixa de e-mail dela. Avise o usuário que ele pode permitir "
    "em Conectores, no cartão do Gmail (ao conectar, marcando a leitura de e-mails, ou depois, com o botão Permitir "
    "ler e-mails), e não tente de novo."
)


def _consulta(argumentos, hoje):
    data_fim = argumentos.get("data_fim") or hoje
    data_inicio = argumentos.get("data_inicio") or data_fim - timedelta(days=DIAS_PADRAO)
    lojista.conferir_ordem_das_datas(data_inicio, data_fim)
    if (data_fim - data_inicio).days > DIAS_NO_MAXIMO:
        raise ErroFerramenta("parametro_invalido", f"O período pode ter até {DIAS_NO_MAXIMO} dias.")
    consulta = {"data_inicio": data_inicio, "data_fim": data_fim}
    consulta.update({campo: argumentos[campo] for campo in ("remetente", "assunto") if argumentos.get(campo)})
    return consulta


def _para_o_agente(mensagem):
    """Assunto e trecho viram um campo `texto` só, como em `buscar_emails`: é texto de terceiro, tratado como texto livre."""
    resumo = {
        "email": mensagem["email"],
        "data_hora": mensagem["data_hora"],
        "texto": f"Assunto: {mensagem['assunto']}\n{mensagem['trecho']}",
    }
    if mensagem.get("aviso"):
        resumo["aviso"] = mensagem["aviso"]  # da plataforma, fora do `texto`: não é palavra de quem escreveu o e-mail
    return resumo


class BuscarEmailsGmail(Ferramenta):
    nome = "buscar_emails_gmail"
    area = "comunicacao"
    acesso = "leitura"
    integracoes = ("google_workspace",)
    nivel_minimo = "N1"
    areas_permitidas = ("todas",)
    categorias_dados = ("caixa_pessoal",)
    campos_liberados = ("data_inicio", "data_fim", "aviso")  # `aviso` é texto fixo da plataforma
    sensibilidade = "pessoal"
    conteudo_terceiros = True  # qualquer pessoa de fora escreve na caixa: assunto e trecho são texto de terceiro
    status = "ativa"
    descricao_para_pessoa = "Mostra e-mails da sua caixa de entrada do Gmail num período, se você permitiu a leitura."
    parametros = {
        "remetente": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": TAMANHO_DO_FILTRO},
        "assunto": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": TAMANHO_DO_FILTRO},
        "data_inicio": {"tipo": "data", "obrigatorio": False},
        "data_fim": {"tipo": "data", "obrigatorio": False},
        "limite": {"tipo": "inteiro", "obrigatorio": False},
    }

    def situacao_para_o_agente(self):
        conta = conector("google_workspace")
        if not conta.configurado():
            return "A conta Google não está ligada nesta plataforma."
        return "Modo de demonstração: caixa de exemplo, nada sai de verdade; diga isso ao usuário." if conta.demonstracao() else ""

    def rodar(self, argumentos, usuario):
        conta = conector("google_workspace")
        if not conta.configurado():
            raise ErroFerramenta("integracao_indisponivel", conta.aviso_desligada())
        limite = exigir_limite(argumentos.get("limite"), LIMITE_PADRAO, LIMITE_MAXIMO)
        consulta = _consulta(argumentos, conta.hoje())
        if not conta.leitura_de_emails_permitida(usuario.id_usuario):
            raise ErroFerramenta("integracao_indisponivel", MENSAGEM_SEM_PERMISSAO)
        mensagens, truncado = conta.mensagens_pessoais(usuario.id_usuario, consulta, limite)
        return {
            "data_inicio": consulta["data_inicio"].isoformat(),
            "data_fim": consulta["data_fim"].isoformat(),
            "mensagens": [_para_o_agente(mensagem) for mensagem in mensagens],
            "total": len(mensagens),
            "truncado": truncado,
            "fonte": conta.fonte(),
        }


FERRAMENTA = BuscarEmailsGmail()
