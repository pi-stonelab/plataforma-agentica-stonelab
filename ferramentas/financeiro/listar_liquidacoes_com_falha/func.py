"""Liquidações que falharam ou foram devolvidas, dos lojistas do escopo, com o lojista, o valor e o motivo."""

from ferramentas import dados_sinteticos, governanca, lojista
from ferramentas.base import Ferramenta

LIMITE_PADRAO = 20


class ListarLiquidacoesComFalha(Ferramenta):
    nome = "listar_liquidacoes_com_falha"
    descricao_para_pessoa = (
        "Lista os depósitos (liquidações) que falharam ou foram devolvidos nos lojistas da sua carteira, do mais recente "
        "para o mais antigo, com o lojista, o valor e o motivo."
    )
    area = "financeiro"
    acesso = "leitura"
    integracoes = ("sql",)
    nivel_minimo = "N1"
    areas_permitidas = ("atendimento", "financeiro")
    categorias_dados = ("liquidacao",)
    sensibilidade = "sigilosa"
    conteudo_terceiros = False
    status = "ativa"
    parametros = {
        "data_inicio": {"tipo": "data", "obrigatorio": False},
        "data_fim": {"tipo": "data", "obrigatorio": False},
        "limite": {"tipo": "inteiro", "obrigatorio": False},
        "pagina": {"tipo": "inteiro", "obrigatorio": False},
    }

    def rodar(self, argumentos, usuario):
        limite = lojista.limite_pedido(argumentos, LIMITE_PADRAO)
        pagina = lojista.pagina_pedida(argumentos)
        data_inicio, data_fim = argumentos.get("data_inicio"), argumentos.get("data_fim")
        lojista.conferir_ordem_das_datas(data_inicio, data_fim)
        data_inicio, data_fim = lojista.periodo_permitido(usuario, data_inicio, data_fim)  # O4: a janela do cargo
        liquidacoes, total = dados_sinteticos.listar_liquidacoes_com_falha(
            lojista.carteiras_do_escopo(usuario), data_inicio, data_fim, limite, pagina
        )
        return {
            "liquidacoes": liquidacoes,
            "total_encontrado": total,
            "pagina": pagina,
            "truncado": total > (pagina - 1) * limite + len(liquidacoes),
            "janela_dias": governanca.janela_dias(usuario),
        }


FERRAMENTA = ListarLiquidacoesComFalha()
