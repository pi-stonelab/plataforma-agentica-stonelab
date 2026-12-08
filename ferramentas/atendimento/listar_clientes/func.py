"""Lojistas do escopo de quem pergunta, em ordem alfabética e por página: a lista que `buscar_clientes` não dá."""

from ferramentas import dados_sinteticos, lojista
from ferramentas.base import Ferramenta

LIMITE_PADRAO = 20


class ListarClientes(Ferramenta):
    nome = "listar_clientes"
    descricao_para_pessoa = "Lista os lojistas da sua carteira, em ordem alfabética, com filtro por situação, carteira ou estado."
    area = "atendimento"
    acesso = "leitura"
    integracoes = ("crm",)
    nivel_minimo = "N1"
    areas_permitidas = ("atendimento", "financeiro")
    categorias_dados = ("cadastral",)
    sensibilidade = "interna"
    conteudo_terceiros = True  # o nome fantasia é escrito pelo lojista (A-05)
    status = "ativa"
    parametros = {
        "situacao": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": 20},
        "carteira_do_lojista": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": 20},
        "uf": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": 2},
        "limite": {"tipo": "inteiro", "obrigatorio": False},
        "pagina": {"tipo": "inteiro", "obrigatorio": False},
    }

    def rodar(self, argumentos, usuario):
        limite = lojista.limite_pedido(argumentos, LIMITE_PADRAO)
        pagina = lojista.pagina_pedida(argumentos)
        situacao = lojista.opcao_pedida(argumentos, "situacao", dados_sinteticos.SITUACOES_LOJISTA)
        carteira = lojista.opcao_pedida(argumentos, "carteira_do_lojista", dados_sinteticos.CARTEIRAS)
        uf = argumentos.get("uf")
        uf = uf.strip().upper() if uf else None
        lojistas, total = dados_sinteticos.listar_lojistas(
            lojista.carteiras_do_escopo(usuario), situacao, carteira, uf, limite, pagina
        )
        return {
            "lojistas": lojistas,
            "total_encontrado": total,
            "pagina": pagina,
            "truncado": total > (pagina - 1) * limite + len(lojistas),
        }


FERRAMENTA = ListarClientes()
