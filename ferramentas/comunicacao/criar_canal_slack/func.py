"""Prepara a criação de um canal público no Slack, com o nome começando por stonelab-; ele só é criado quando quem pediu confirma."""

from ferramentas.base import ErroFerramenta
from ferramentas.confirmacoes import FerramentaComConfirmacao
from ferramentas.integracoes.conector import sem_acento
from ferramentas.integracoes.slack.conector import CONECTOR as SLACK
from ferramentas.integracoes.slack.conector import (
    FONTE_REAL,
    FONTE_SIMULADA,
    MENSAGEM_NOME_RECUSADO,
    MENSAGEM_SEM_CRIACAO_DE_CANAIS,
    PADRAO_SUFIXO_DO_CANAL,
    PREFIXO_DO_CANAL_NOVO,
)
from ferramentas.mensagens_internas import exigir_conta

VISIBILIDADE = "Público: qualquer pessoa do workspace do Slack pode ver e entrar"
AVISO_DO_CANAL_NOVO = (
    "O canal criado ainda não está na lista de canais da plataforma: quem a administra precisa liberá-lo para o agente "
    "publicar nele."
)


def _sufixo(nome):
    """O nome pedido como o Slack aceita (minúsculas, números, - e _), sem o prefixo que a plataforma já põe."""
    simples = "-".join(sem_acento(nome).strip().lower().split())
    sufixo = simples.removeprefix(PREFIXO_DO_CANAL_NOVO)
    if not PADRAO_SUFIXO_DO_CANAL.fullmatch(sufixo):
        raise ErroFerramenta("parametro_invalido", MENSAGEM_NOME_RECUSADO)
    return sufixo


class CriarCanalSlack(FerramentaComConfirmacao):
    nome = "criar_canal_slack"
    area = "comunicacao"
    integracoes = ("slack",)
    nivel_minimo = "N1"
    areas_permitidas = ("todas",)
    categorias_dados = ("comunicacao_interna",)
    campos_liberados = FerramentaComConfirmacao.campos_liberados + ("visibilidade", "id_do_canal")
    sensibilidade = "interna"
    conteudo_terceiros = False
    status = "ativa"
    titulo = "Criar canal no Slack"
    mensagem_feito = "Canal criado."
    frase_de_nada_feito = "Nada foi criado."
    descricao_para_pessoa = (
        "Prepara a criação de um canal público no Slack, com o nome começando por stonelab-; ele só é criado depois que você confirma."
    )
    rotulos_da_previa = {"canal": "Novo canal (Slack)", "visibilidade": "Quem vê"}
    parametros = {"nome": {"tipo": "texto", "obrigatorio": True, "tamanho_maximo": 70}}

    def montar(self, argumentos, usuario):
        exigir_conta(SLACK, usuario)
        if not SLACK.criacao_de_canais_permitida(usuario.id_usuario):
            raise ErroFerramenta("integracao_indisponivel", MENSAGEM_SEM_CRIACAO_DE_CANAIS)
        sufixo = _sufixo(argumentos["nome"])
        return {"sufixo": sufixo}, {"canal": f"#{PREFIXO_DO_CANAL_NOVO}{sufixo}", "visibilidade": VISIBILIDADE}

    def efetivar(self, conteudo, usuario):
        fonte = FONTE_SIMULADA if SLACK.demonstracao() else FONTE_REAL
        identificador, nome = SLACK.criar_canal(usuario.id_usuario, conteudo["sufixo"])
        return {"canal": nome, "id_do_canal": identificador, "fonte": fonte}

    def referencia_do_resultado(self, dados):
        return dados["id_do_canal"]

    def mensagem_ao_confirmar(self, dados):
        frase = f"Canal #{dados['canal']} criado no Slack (ID {dados['id_do_canal']}). {AVISO_DO_CANAL_NOVO}"
        return f"{frase} Modo de demonstração: nada saiu de verdade." if dados["fonte"] == FONTE_SIMULADA else frase


FERRAMENTA = CriarCanalSlack()
