"""Chamados abertos dos lojistas do escopo, pelo prazo: os atrasados primeiro (sem o texto das mensagens)."""

from ferramentas import dados_sinteticos, lojista
from ferramentas.base import Ferramenta

LIMITE_PADRAO = 20
PRAZOS = ("estourado",)


class ListarChamadosAbertos(Ferramenta):
    nome = "listar_chamados_abertos"
    descricao_para_pessoa = (
        "Lista os chamados abertos dos lojistas da sua carteira, do prazo mais curto para o mais longo, com filtro por "
        "prioridade, categoria, situação ou prazo estourado."
    )
    area = "atendimento"
    acesso = "leitura"
    integracoes = ("crm",)
    nivel_minimo = "N1"
    areas_permitidas = ("atendimento",)
    categorias_dados = ("chamado",)
    sensibilidade = "pessoal"
    conteudo_terceiros = False  # só códigos e listas fechadas; o resumo e as mensagens ficam de fora
    status = "ativa"
    parametros = {
        "prioridade": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": 20},
        "categoria": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": 40},
        "situacao": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": 30},
        "prazo": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": 20},
        "limite": {"tipo": "inteiro", "obrigatorio": False},
        "pagina": {"tipo": "inteiro", "obrigatorio": False},
    }

    def rodar(self, argumentos, usuario):
        limite = lojista.limite_pedido(argumentos, LIMITE_PADRAO)
        pagina = lojista.pagina_pedida(argumentos)
        prioridade = lojista.opcao_pedida(argumentos, "prioridade", dados_sinteticos.PRIORIDADES)
        categoria = lojista.opcao_pedida(argumentos, "categoria", dados_sinteticos.CATEGORIAS_DE_CHAMADO)
        situacao = lojista.opcao_pedida(argumentos, "situacao", dados_sinteticos.SITUACOES_DE_CHAMADO_ABERTO)
        prazo = lojista.opcao_pedida(argumentos, "prazo", PRAZOS)
        chamados, total = dados_sinteticos.listar_chamados_abertos(
            lojista.carteiras_do_escopo(usuario), prioridade, categoria, situacao, prazo is not None, limite, pagina
        )
        for chamado in chamados:
            chamado["id_cliente"] = chamado.pop("id_lojista")  # o nome que o modelo vê
        return {
            "chamados": chamados,
            "total_encontrado": total,
            "pagina": pagina,
            "truncado": total > (pagina - 1) * limite + len(chamados),
            "atrasados_na_pagina": sum(1 for chamado in chamados if chamado["prazo_estourado"]),
        }


FERRAMENTA = ListarChamadosAbertos()
