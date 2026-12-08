"""Quantos lojistas há no escopo de quem pergunta, por situação, carteira e porte (só contagens, nenhum nome)."""

from ferramentas import dados_sinteticos, lojista
from ferramentas.base import Ferramenta


class ResumirCarteira(Ferramenta):
    nome = "resumir_carteira"
    descricao_para_pessoa = "Resume a sua carteira: quantos lojistas há no total e por situação, carteira e porte."
    area = "atendimento"
    acesso = "calculo"
    integracoes = ("crm",)
    nivel_minimo = "N1"
    areas_permitidas = ("atendimento", "financeiro")
    categorias_dados = ("cadastral",)
    sensibilidade = "interna"
    conteudo_terceiros = False  # só contagens por listas fechadas
    status = "ativa"
    parametros = {}

    def rodar(self, argumentos, usuario):
        return dados_sinteticos.contar_lojistas(lojista.carteiras_do_escopo(usuario))


FERRAMENTA = ResumirCarteira()
