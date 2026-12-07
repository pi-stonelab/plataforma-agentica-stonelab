"""Prepara a atribuição de um chamado interno do Jira (a você, a um colega ou a ninguém); muda só quando quem pediu confirma."""

from ferramentas.base import ErroFerramenta
from ferramentas.confirmacoes import FerramentaComConfirmacao
from ferramentas.integracoes.conector import DestinoNaoPermitido
from ferramentas.integracoes.jira.conector import CONECTOR as JIRA
from ferramentas.integracoes.jira.conector import FONTE_REAL, FONTE_SIMULADA, ROTULO_SEM_RESPONSAVEL
from ferramentas.mensagens_internas import exigir_conta, liberados_para_o_agente


class AtribuirChamadoJira(FerramentaComConfirmacao):
    nome = "atribuir_chamado_jira"
    area = "chamados_internos"
    integracoes = ("jira",)
    nivel_minimo = "N1"
    areas_permitidas = ("todas",)
    categorias_dados = ("chamado_interno",)
    campos_liberados = (*FerramentaComConfirmacao.campos_liberados, "responsavel_atual", "novo_responsavel")
    sensibilidade = "interna"
    conteudo_terceiros = False
    status = "ativa"
    sai_da_plataforma = True
    aviso_de_saida = "Esta ação muda o chamado no Jira, e o Jira avisa quem passa a ficar com ele."
    frase_de_nada_feito = "Nada foi alterado."
    mensagem_feito = "Chamado atribuído."
    titulo = "Atribuir chamado no Jira"
    descricao_para_pessoa = (
        "Prepara a atribuição de um chamado do Jira a você, a um colega ou a ninguém; só muda depois que você confirma."
    )
    rotulos_da_previa = {
        "chave_jira": "Chamado",
        "resumo": "Resumo do chamado",
        "responsavel_atual": "Responsável hoje",
        "novo_responsavel": "Vai para",
    }
    # Resumo e responsável de hoje vêm do Jira: a pessoa confere no cartão qual chamado e quem sai, mas isso não volta
    # ao modelo (seria uma porta para instrução escondida na resposta de uma ferramenta de escrita).
    campos_so_da_interface = ("resumo", "responsavel_atual")
    parametros = {
        "chave": {"tipo": "texto", "obrigatorio": True, "tamanho_maximo": 20},
        "responsavel": {"tipo": "texto", "obrigatorio": True, "tamanho_maximo": 80},
    }

    def situacao_para_o_agente(self):
        return liberados_para_o_agente(JIRA, "Projetos", JIRA.destinos()[0])

    def montar(self, argumentos, usuario):
        exigir_conta(JIRA, usuario)
        chave = JIRA.chave_para_ferramenta(argumentos["chave"])
        chamado = JIRA.chamado(usuario.id_usuario, chave, com_responsavel=True)
        if chamado is None:
            raise ErroFerramenta("nao_encontrado", "Chamado não encontrado no Jira.")
        id_conta, novo_responsavel = JIRA.resolver_responsavel(usuario.id_usuario, chave, argumentos["responsavel"])
        atual = chamado["responsavel"]
        if id_conta == (atual["id_conta"] if atual else None):
            quem = "com essa pessoa" if id_conta else "sem responsável"
            raise ErroFerramenta("parametro_invalido", f"O chamado já está {quem}. Nada a mudar.")
        conteudo = {"chave": chave, "id_conta": id_conta, "novo_responsavel": novo_responsavel}
        previa = {
            "chave_jira": chave,
            "resumo": chamado["resumo"],
            "responsavel_atual": atual["nome"] if atual else ROTULO_SEM_RESPONSAVEL,
            "novo_responsavel": novo_responsavel,
        }
        return conteudo, previa

    def efetivar(self, conteudo, usuario):
        simulado = JIRA.demonstracao()
        try:
            JIRA.atribuir(usuario.id_usuario, conteudo["chave"], conteudo["id_conta"])
        except DestinoNaoPermitido:  # o projeto saiu da lista do .env depois da prévia
            raise ErroFerramenta("parametro_invalido", "Esse projeto não está mais liberado. Nada foi alterado.") from None
        return {
            "chave_jira": conteudo["chave"],
            "novo_responsavel": conteudo["novo_responsavel"],
            "fonte": FONTE_SIMULADA if simulado else FONTE_REAL,
        }

    def mensagem_ao_confirmar(self, dados):
        if dados["novo_responsavel"] == ROTULO_SEM_RESPONSAVEL:
            frase = f"Responsável removido do {dados['chave_jira']}."
        else:
            frase = f"{dados['chave_jira']} agora está com {dados['novo_responsavel']}."
        return f"{frase} Modo de demonstração: nada saiu de verdade." if dados["fonte"] == FONTE_SIMULADA else frase

    def referencia_do_resultado(self, dados):
        return dados["chave_jira"]


FERRAMENTA = AtribuirChamadoJira()
