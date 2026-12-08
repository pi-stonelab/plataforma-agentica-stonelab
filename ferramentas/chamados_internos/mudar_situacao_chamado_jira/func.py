"""Prepara a mudança de situação de um chamado interno do Jira (A fazer, Em andamento, Concluído...); muda só quando quem pediu confirma."""

from ferramentas.base import ErroFerramenta
from ferramentas.confirmacoes import FerramentaComConfirmacao
from ferramentas.integracoes.conector import DestinoNaoPermitido
from ferramentas.integracoes.jira.conector import CONECTOR as JIRA
from ferramentas.integracoes.jira.conector import FONTE_REAL, FONTE_SIMULADA, transicao_para
from ferramentas.mensagens_internas import exigir_conta, liberados_para_o_agente


class MudarSituacaoChamadoJira(FerramentaComConfirmacao):
    nome = "mudar_situacao_chamado_jira"
    area = "chamados_internos"
    integracoes = ("jira",)
    nivel_minimo = "N1"
    areas_permitidas = ("todas",)
    categorias_dados = ("chamado_interno",)
    campos_liberados = (*FerramentaComConfirmacao.campos_liberados, "situacao_atual", "nova_situacao")
    sensibilidade = "interna"
    conteudo_terceiros = False
    status = "ativa"
    sai_da_plataforma = True
    aviso_de_saida = "Esta ação muda a situação do chamado no Jira, e o Jira pode avisar quem acompanha o chamado."
    frase_de_nada_feito = "Nada foi alterado."
    mensagem_feito = "Situação do chamado alterada."
    titulo = "Mudar situação de chamado no Jira"
    descricao_para_pessoa = (
        "Prepara a mudança de situação de um chamado do Jira (por exemplo, para Concluído); só muda depois que você confirma."
    )
    rotulos_da_previa = {
        "chave_jira": "Chamado",
        "resumo": "Resumo do chamado",
        "situacao_atual": "Situação hoje",
        "nova_situacao": "Passa para",
    }
    # O resumo vem do Jira (texto de terceiro): a pessoa confere o chamado no cartão, mas ele não volta ao modelo.
    campos_so_da_interface = ("resumo",)
    parametros = {
        "chave": {"tipo": "texto", "obrigatorio": True, "tamanho_maximo": 20},
        "situacao": {"tipo": "texto", "obrigatorio": True, "tamanho_maximo": 40},
    }

    def situacao_para_o_agente(self):
        return liberados_para_o_agente(JIRA, "Projetos", JIRA.destinos()[0])

    def montar(self, argumentos, usuario):
        exigir_conta(JIRA, usuario)
        chave = JIRA.chave_para_ferramenta(argumentos["chave"])
        chamado = JIRA.chamado(usuario.id_usuario, chave)
        if chamado is None:
            raise ErroFerramenta("nao_encontrado", "Chamado não encontrado no Jira.")
        transicoes = JIRA.transicoes(usuario.id_usuario, chave)
        transicao = transicao_para(transicoes, argumentos["situacao"])
        if transicao is None:
            possiveis = ", ".join(item["para"] for item in transicoes) or "nenhuma"
            mensagem = f"Este chamado não vai para essa situação agora. Situações possíveis: {possiveis}."
            raise ErroFerramenta("parametro_invalido", mensagem)
        conteudo = {"chave": chave, "situacao": transicao["para"]}
        previa = {
            "chave_jira": chave,
            "resumo": chamado["resumo"],
            "situacao_atual": chamado["situacao"],
            "nova_situacao": transicao["para"],
        }
        return conteudo, previa

    def efetivar(self, conteudo, usuario):
        simulado = JIRA.demonstracao()
        try:
            situacao = JIRA.mudar_situacao(usuario.id_usuario, conteudo["chave"], conteudo["situacao"])
        except DestinoNaoPermitido:  # o projeto saiu da lista do .env depois da prévia
            raise ErroFerramenta("parametro_invalido", "Esse projeto não está mais liberado. Nada foi alterado.") from None
        return {
            "chave_jira": conteudo["chave"],
            "situacao": situacao,
            "fonte": FONTE_SIMULADA if simulado else FONTE_REAL,
        }

    def mensagem_ao_confirmar(self, dados):
        frase = f"{dados['chave_jira']} passou para {dados['situacao']}."
        return f"{frase} Modo de demonstração: nada saiu de verdade." if dados["fonte"] == FONTE_SIMULADA else frase

    def referencia_do_resultado(self, dados):
        return dados["chave_jira"]


FERRAMENTA = MudarSituacaoChamadoJira()
