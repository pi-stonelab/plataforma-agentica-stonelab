"""Prepara um aviso num chat interno do Telegram (lista do .env); envia só quando quem pediu confirma."""

from ferramentas.base import ErroFerramenta
from ferramentas.confirmacoes import FerramentaComConfirmacao
from ferramentas.integracoes.conector import DestinoNaoPermitido
from ferramentas.integracoes.telegram.conector import (
    APELIDO_DO_PROPRIO_CHAT,
    FONTE_REAL,
    FONTE_SIMULADA,
    MENSAGEM_SEM_VINCULO,
    TAMANHO_MAXIMO_DO_TEXTO,
)
from ferramentas.integracoes.telegram.conector import CONECTOR as TELEGRAM
from ferramentas.mascara import contar_mascarados
from ferramentas.mensagens_internas import (
    assinado,
    com_rotulo,
    escolher_da_lista,
    exigir_integracao,
    liberados_para_o_agente,
    texto_mascarado,
)

TAMANHO_DO_TEXTO = TAMANHO_MAXIMO_DO_TEXTO - 96  # sobra espaço para a assinatura


class EnviarAvisoTelegram(FerramentaComConfirmacao):
    nome = "enviar_aviso_telegram"
    area = "comunicacao"
    integracoes = ("telegram",)
    nivel_minimo = "N1"
    areas_permitidas = ("todas",)
    categorias_dados = ("comunicacao_interna",)
    campos_liberados = (*FerramentaComConfirmacao.campos_liberados, "chat")
    sensibilidade = "interna"
    conteudo_terceiros = False
    status = "ativa"
    sai_da_plataforma = True
    titulo = "Enviar aviso no Telegram"
    descricao_para_pessoa = "Prepara um aviso num chat interno do Telegram; ele só sai depois que você confirma."
    rotulos_da_previa = {"chat": "Chat (Telegram)", "texto": "Aviso"}
    parametros = {
        "chat": {"tipo": "texto", "obrigatorio": True, "tamanho_maximo": 40},
        "texto": {"tipo": "texto", "obrigatorio": True, "tamanho_maximo": TAMANHO_DO_TEXTO},
    }

    def situacao_para_o_agente(self):
        return liberados_para_o_agente(TELEGRAM, "Chats", TELEGRAM.apelidos())

    def montar(self, argumentos, usuario):
        exigir_integracao(TELEGRAM)
        chat = escolher_da_lista(argumentos["chat"], TELEGRAM.apelidos(), "Chat")
        if chat == APELIDO_DO_PROPRIO_CHAT and not TELEGRAM.vinculado(usuario.id_usuario):
            raise ErroFerramenta("integracao_indisponivel", MENSAGEM_SEM_VINCULO)
        texto = assinado(texto_mascarado(argumentos["texto"], "O texto"), usuario)
        conteudo = {"chat": chat, "texto": texto}
        previa = {"chat": com_rotulo(chat, TELEGRAM.rotulos()), "texto": texto}
        return conteudo, previa

    def destino_do_envio(self, conteudo):
        return conteudo["chat"]

    def com_dado_sensivel(self, conteudo):
        return bool(contar_mascarados(conteudo["texto"]))

    def efetivar(self, conteudo, usuario):
        fonte = _fonte()
        try:
            TELEGRAM.enviar(usuario.id_usuario, conteudo["chat"], conteudo["texto"])
        except DestinoNaoPermitido:  # o chat saiu da lista do .env depois da prévia
            raise ErroFerramenta("parametro_invalido", "Esse chat não está mais liberado. Nada foi enviado.") from None
        return {"chat": conteudo["chat"], "fonte": fonte}

    def mensagem_ao_confirmar(self, dados):
        rotulo = com_rotulo(dados["chat"], TELEGRAM.rotulos())
        frase = f"Aviso enviado ao chat {rotulo} (Telegram)."
        return f"{frase} Modo de demonstração: nada saiu de verdade." if dados["fonte"] == FONTE_SIMULADA else frase


def _fonte():
    return FONTE_SIMULADA if TELEGRAM.demonstracao() else FONTE_REAL


FERRAMENTA = EnviarAvisoTelegram()
