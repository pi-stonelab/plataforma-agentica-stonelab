"""Procura chamados internos no Jira por palavras do título e da descrição (projetos liberados no .env)."""

from ferramentas.base import Ferramenta
from ferramentas.busca_jira import (
    OPCOES_DE_RESPONSAVEL,
    PARAMETRO_PROJETO,
    PARAMETRO_SITUACAO,
    RESPONSAVEIS,
    buscar_chamados,
    opcao,
)
from ferramentas.integracoes.jira.conector import CONECTOR as JIRA
from ferramentas.mensagens_internas import liberados_para_o_agente

TAMANHO_DO_TEXTO = 100


class BuscarChamadosJira(Ferramenta):
    nome = "buscar_chamados_jira"
    area = "chamados_internos"
    acesso = "leitura"
    integracoes = ("jira",)
    nivel_minimo = "N1"
    areas_permitidas = ("todas",)
    categorias_dados = ("chamado_interno",)
    sensibilidade = "interna"
    conteudo_terceiros = True
    status = "ativa"
    descricao_para_pessoa = (
        "Procura chamados do Jira por palavras do título ou da descrição, com filtro de situação, de responsável e de projeto."
    )
    parametros = {
        "texto": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": TAMANHO_DO_TEXTO},
        "situacao": PARAMETRO_SITUACAO,
        "responsavel": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": 30},
        "projeto": PARAMETRO_PROJETO,
    }

    def situacao_para_o_agente(self):
        return liberados_para_o_agente(JIRA, "Projetos", JIRA.destinos()[0])

    def rodar(self, argumentos, usuario):
        responsavel = opcao(
            argumentos.get("responsavel"), RESPONSAVEIS, "qualquer", "Responsável", OPCOES_DE_RESPONSAVEL
        )
        return buscar_chamados(usuario, argumentos, responsavel, argumentos.get("texto") or "")


FERRAMENTA = BuscarChamadosJira()
