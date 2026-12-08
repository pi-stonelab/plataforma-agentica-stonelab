"""Últimas mensagens (ou uma thread) de um canal do Slack liberado, com a conta de quem pede. Só lê, e só se a pessoa permitiu."""

from ferramentas.base import ErroFerramenta, Ferramenta
from ferramentas.escritorio import exigir_limite
from ferramentas.integracoes.slack.conector import CONECTOR as SLACK
from ferramentas.integracoes.slack.conector import (
    FONTE_REAL,
    FONTE_SIMULADA,
    LIMITE_DE_LEITURA,
    MENSAGEM_SEM_LEITURA,
)
from ferramentas.mensagens_internas import escolher_da_lista, exigir_conta, liberados_para_o_agente

LIMITE_PADRAO = 5
TAMANHO_DA_REFERENCIA = 14


class LerMensagensSlack(Ferramenta):
    nome = "ler_mensagens_slack"
    area = "comunicacao"
    acesso = "leitura"
    integracoes = ("slack",)
    nivel_minimo = "N1"
    areas_permitidas = ("todas",)
    categorias_dados = ("comunicacao_interna",)
    campos_liberados = ("referencia",)  # texto fixo da plataforma (só letras): a máscara de texto não deve tocar
    sensibilidade = "interna"
    conteudo_terceiros = True  # colegas e aplicativos escrevem nos canais: o texto é de terceiro
    status = "ativa"
    descricao_para_pessoa = "Lê as últimas mensagens de um canal interno do Slack, se você permitiu a leitura."
    parametros = {
        "canal": {"tipo": "texto", "obrigatorio": True, "tamanho_maximo": 40},
        "limite": {"tipo": "inteiro", "obrigatorio": False},
        "thread": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": TAMANHO_DA_REFERENCIA},
    }

    def situacao_para_o_agente(self):
        return liberados_para_o_agente(SLACK, "Canais", SLACK.apelidos())

    def rodar(self, argumentos, usuario):
        exigir_conta(SLACK, usuario)
        canal = escolher_da_lista(argumentos["canal"], SLACK.apelidos(), "Canal")
        limite = exigir_limite(argumentos.get("limite"), LIMITE_PADRAO, LIMITE_DE_LEITURA)
        if not SLACK.leitura_permitida(usuario.id_usuario):
            raise ErroFerramenta("integracao_indisponivel", MENSAGEM_SEM_LEITURA)
        mensagens, truncado = SLACK.ler_mensagens(usuario.id_usuario, canal, limite, argumentos.get("thread"))
        return {
            "canal": canal,
            "mensagens": mensagens,
            "total": len(mensagens),
            "truncado": truncado,
            "fonte": FONTE_SIMULADA if SLACK.demonstracao() else FONTE_REAL,
        }


FERRAMENTA = LerMensagensSlack()
