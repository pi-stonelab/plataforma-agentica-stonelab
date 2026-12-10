"""Prepara a criação de uma automação a partir da conversa; só cria quando quem pediu confirma (duas fases)."""

from ferramentas import automacoes_da_plataforma as encaixe
from ferramentas import envio_automatico, mascara
from ferramentas.base import ErroDefinitivo, ErroFerramenta
from ferramentas.confirmacoes import FerramentaComConfirmacao

AVISO_DE_DEDUCAO = "Confira a agenda: eu deduzi parte dela."
TAMANHO_DA_LISTA_DE_DESTINOS = envio_automatico.LIMITE_DE_DESTINOS * (envio_automatico.TAMANHO_DO_ENDERECO + 16)


class CriarAutomacao(FerramentaComConfirmacao):
    nome = "criar_automacao"
    area = "plataforma"
    integracoes = ()
    nivel_minimo = "N1"
    areas_permitidas = ("todas",)
    categorias_dados = ()
    campos_liberados = (*FerramentaComConfirmacao.campos_liberados, "envio")  # o endereço digitado aparece no cartão
    campos_so_da_interface = ("envio",)
    sensibilidade = "interna"
    conteudo_terceiros = False
    status = "ativa"
    titulo = "Criar automação"
    mensagem_feito = "Automação criada."
    descricao_para_pessoa = (
        "Prepara uma automação que repete um pedido numa agenda; ela só é criada depois que você confirma."
    )
    rotulos_da_previa = {
        "nome_da_automacao": "Nome",
        "agente": "Agente",
        "quando": "Quando",
        "o_que_faz": "O que faz",
        "envio": "Envio",
        "deduzi": "Deduzi",
    }
    parametros = {
        "pedido": {"tipo": "texto", "obrigatorio": True, "tamanho_maximo": encaixe.LIMITE_DA_INSTRUCAO},
        "quando": {"tipo": "texto", "obrigatorio": True, "tamanho_maximo": encaixe.LIMITE_DO_QUANDO},
        "nome": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": encaixe.LIMITE_DO_NOME},
        "envio": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": 40},
        "enviar_por": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": 20},
        "enviar_para": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": envio_automatico.TAMANHO_DO_ENDERECO},
        "destinos": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": TAMANHO_DA_LISTA_DE_DESTINOS},
    }

    def rodar_com_contexto(self, argumentos, usuario, contexto):
        """O agente da automação é o da conversa: vem do contexto da execução, nunca do que o modelo escreveu."""
        agente_id = contexto.get("agente_id") if isinstance(contexto, dict) else None
        return super().rodar_com_contexto({**argumentos, "agente_id": agente_id}, usuario, contexto)

    def montar(self, argumentos, usuario):
        pedido, quando, nome = argumentos["pedido"], argumentos["quando"], argumentos.get("nome") or None
        if any(mascara.contem_dado_pessoal(texto) for texto in (pedido, quando, nome or "")):
            raise ErroFerramenta("parametro_invalido", encaixe.MENSAGEM_DADO_PESSOAL)
        try:  # o endereço de e-mail vai em `enviar_para` ou `destinos`: só `pedido`, `quando` e `nome` passam pela conferência de dado pessoal
            envio = envio_automatico.envio_do_pedido(
                argumentos.get("envio"),
                argumentos.get("enviar_por"),
                argumentos.get("enviar_para"),
                argumentos.get("destinos"),
            )
        except envio_automatico.DestinoInvalido as erro:
            raise ErroFerramenta("parametro_invalido", erro.mensagem) from None
        try:
            entendido = encaixe.interpretar(usuario.id_usuario, argumentos["agente_id"], pedido, quando, nome)
        except encaixe.AutomacaoRecusada as erro:
            raise ErroFerramenta(erro.tipo_erro, erro.mensagem) from None
        conteudo = {
            "envio": envio,
            "agente_id": argumentos["agente_id"],
            "nome": entendido["nome"],
            "instrucao": pedido,
            "frequencia": entendido["frequencia"],
            "dias_semana": entendido["dias_semana"],
            "hora": entendido["hora"],
            "data": entendido.get("data"),
            "deducoes": entendido["deducoes"],
        }
        previa = {
            "nome_da_automacao": entendido["nome"],
            "agente": entendido["agente_nome"],
            "quando": entendido["agenda_texto"],
            "o_que_faz": pedido,
        }
        if envio is not None:
            previa["envio"] = envio_automatico.descrever_envio(envio, endereco_inteiro=True)
        if entendido["deducoes"]:
            previa["deduzi"] = " ".join(entendido["deducoes"])
        return conteudo, previa

    def aviso_da_previa(self, conteudo=None):
        return AVISO_DE_DEDUCAO if conteudo and conteudo["deducoes"] else None

    def efetivar(self, conteudo, usuario):
        dados = {
            campo: conteudo.get(campo)
            for campo in ("nome", "instrucao", "frequencia", "dias_semana", "hora", "data", "envio")
        }
        try:
            criada = encaixe.criar(usuario.id_usuario, conteudo["agente_id"], dados)
        except encaixe.AutomacaoRecusada as erro:
            if erro.tipo_erro == "permissao_negada":  # sem acesso ao agente, repetir não adianta
                raise ErroDefinitivo(erro.tipo_erro, erro.mensagem) from None
            raise ErroFerramenta(erro.tipo_erro, erro.mensagem) from None
        return {
            "automacao_id": criada["id"],
            "nome_da_automacao": conteudo["nome"],
            "agenda_texto": criada["agenda_texto"],
        }

    def referencia_do_resultado(self, dados):
        return dados["automacao_id"]  # id neutro: no registro, liga a criação a quem confirmou

    def mensagem_ao_confirmar(self, dados):
        return (
            f"Pronto. A automação \"{dados['nome_da_automacao']}\" vai rodar {dados['agenda_texto'].lower()}. "
            "Ela aparece em Automações."
        )


FERRAMENTA = CriarAutomacao()
