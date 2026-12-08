"""Lista os chamados internos do Jira que estão com quem pergunta (projetos liberados no .env)."""

from ferramentas.base import Ferramenta
from ferramentas.busca_jira import PARAMETRO_PROJETO, PARAMETRO_SITUACAO, buscar_chamados
from ferramentas.integracoes.jira.conector import CONECTOR as JIRA
from ferramentas.mensagens_internas import liberados_para_o_agente


class ListarMeusChamadosJira(Ferramenta):
    nome = "listar_meus_chamados_jira"
    area = "chamados_internos"
    acesso = "leitura"
    integracoes = ("jira",)
    nivel_minimo = "N1"
    areas_permitidas = ("todas",)
    categorias_dados = ("chamado_interno",)
    sensibilidade = "interna"
    conteudo_terceiros = True
    status = "ativa"
    descricao_para_pessoa = "Lista os chamados do Jira que estão com você, do mais recente para o mais antigo."
    parametros = {"situacao": PARAMETRO_SITUACAO, "projeto": PARAMETRO_PROJETO}

    def situacao_para_o_agente(self):
        return liberados_para_o_agente(JIRA, "Projetos", JIRA.destinos()[0])

    def rodar(self, argumentos, usuario):
        return buscar_chamados(usuario, argumentos, "eu")


FERRAMENTA = ListarMeusChamadosJira()
