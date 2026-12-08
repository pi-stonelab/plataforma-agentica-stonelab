"""Prepara uma reação (a estrela, por exemplo) numa mensagem de um canal liberado do Slack; ela só é feita quando quem pediu confirma."""

from ferramentas.base import ErroFerramenta
from ferramentas.confirmacoes import FerramentaComConfirmacao
from ferramentas.integracoes.conector import DestinoNaoPermitido
from ferramentas.integracoes.slack.conector import CONECTOR as SLACK
from ferramentas.integracoes.slack.conector import (
    EMOJIS_DAS_REACOES,
    FONTE_REAL,
    FONTE_SIMULADA,
    MENSAGEM_SEM_LEITURA,
    REACOES,
)
from ferramentas.mascara import mascarar_valor
from ferramentas.mensagens_internas import (
    TEXTO_QUE_SAI,
    com_rotulo,
    escolher_da_lista,
    exigir_conta,
    liberados_para_o_agente,
)

REACAO_PADRAO = "favorito"
TAMANHO_DA_REFERENCIA = 14
TAMANHO_DO_TRECHO = 120
SEM_TEXTO = "(mensagem sem texto)"


def _trecho(mensagem):
    """Quem escreveu, quando e o começo do texto (mascarado): o que a pessoa confere no cartão antes de confirmar."""
    texto = mascarar_valor(TEXTO_QUE_SAI, mensagem["texto"]) or SEM_TEXTO
    if len(texto) > TAMANHO_DO_TRECHO:
        texto = texto[: TAMANHO_DO_TRECHO - 1] + "…"
    return f"{mensagem['autor']}, {mensagem['data_hora']}: {texto}"


class ReagirMensagemSlack(FerramentaComConfirmacao):
    nome = "reagir_mensagem_slack"
    area = "comunicacao"
    integracoes = ("slack",)
    nivel_minimo = "N1"
    areas_permitidas = ("todas",)
    categorias_dados = ("comunicacao_interna",)
    campos_liberados = FerramentaComConfirmacao.campos_liberados + ("mensagem", "reacao")
    sensibilidade = "interna"
    conteudo_terceiros = False
    status = "ativa"
    titulo = "Reagir a uma mensagem no Slack"
    mensagem_feito = "Reação feita."
    frase_de_nada_feito = "Nada foi feito."
    descricao_para_pessoa = (
        "Prepara uma reação (como a estrela) numa mensagem de um canal interno do Slack; ela só é feita depois que você confirma."
    )
    rotulos_da_previa = {"canal": "Canal (Slack)", "mensagem": "Mensagem", "reacao": "Reação"}
    # A mensagem é texto de colega, lido do Slack para a pessoa conferir em qual reage: não volta ao modelo.
    campos_so_da_interface = ("mensagem",)
    parametros = {
        "canal": {"tipo": "texto", "obrigatorio": True, "tamanho_maximo": 40},
        "referencia": {"tipo": "texto", "obrigatorio": True, "tamanho_maximo": TAMANHO_DA_REFERENCIA},
        "reacao": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": 20},
    }

    def situacao_para_o_agente(self):
        return liberados_para_o_agente(SLACK, "Canais", SLACK.apelidos())

    def montar(self, argumentos, usuario):
        exigir_conta(SLACK, usuario)
        canal = escolher_da_lista(argumentos["canal"], SLACK.apelidos(), "Canal")
        reacao = escolher_da_lista(argumentos.get("reacao") or REACAO_PADRAO, tuple(REACOES), "Reação")
        if not SLACK.leitura_permitida(usuario.id_usuario):
            raise ErroFerramenta("integracao_indisponivel", MENSAGEM_SEM_LEITURA)
        mensagem = SLACK.mensagem(usuario.id_usuario, canal, argumentos["referencia"])
        conteudo = {"canal": canal, "referencia": mensagem["referencia"], "reacao": reacao}
        previa = {
            "canal": com_rotulo(canal, SLACK.rotulos(), "#"),
            "mensagem": _trecho(mensagem),
            "reacao": f"{EMOJIS_DAS_REACOES[reacao]} {reacao}",
        }
        return conteudo, previa

    def efetivar(self, conteudo, usuario):
        fonte = FONTE_SIMULADA if SLACK.demonstracao() else FONTE_REAL
        try:
            SLACK.reagir(usuario.id_usuario, conteudo["canal"], conteudo["referencia"], conteudo["reacao"])
        except DestinoNaoPermitido:  # o canal saiu da lista do .env depois da prévia
            raise ErroFerramenta("parametro_invalido", "Esse canal não está mais liberado. Nada foi feito.") from None
        return {"canal": conteudo["canal"], "reacao": conteudo["reacao"], "fonte": fonte}

    def mensagem_ao_confirmar(self, dados):
        frase = f"Reação {EMOJIS_DAS_REACOES[dados['reacao']]} feita em #{dados['canal']} (Slack)."
        return f"{frase} Modo de demonstração: nada saiu de verdade." if dados["fonte"] == FONTE_SIMULADA else frase


FERRAMENTA = ReagirMensagemSlack()
