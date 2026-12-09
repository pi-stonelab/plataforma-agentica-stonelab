"""Prepara um e-mail para um contato do lojista, um colega ou um endereço digitado; envia só quando quem pediu confirma (duas fases)."""

import re

from ferramentas import (
    dados_sinteticos,
    diretorio,
    email_smtp,
    envio_automatico,
    leitura_de_terceiros,
    limite_de_envios,
    lojista,
)
from ferramentas.base import ErroFerramenta
from ferramentas.confirmacoes import FerramentaComConfirmacao
from ferramentas.integracoes import envio_de_email
from ferramentas.mascara import contar_mascarados, mascarar_valor
from ferramentas.mensagens_internas import TEXTO_QUE_SAI

# Sem `papel_contato`: o financeiro e, se o lojista não tiver, o sócio.
PAPEIS_SEM_ESCOLHA = ("financeiro", "socio")
TAMANHO_ASSUNTO = 120
TAMANHO_CORPO = 2000
TAMANHO_DO_ENDERECO = 254
LIVRE = "texto_livre"
PADRAO_FUNCIONARIO = re.compile(r"F[0-9]{4}")
# Maiúscula ou minúscula, com ou sem separador (`M00007`, `m00007`, `M 00007`, `M-00007`): o modelo escreve de
# vários jeitos, e a checagem de carteira não pode depender disso. `_codigos_citados` devolve no formato `M00007`.
CODIGO_CITADO = re.compile(r"(?<![A-Za-z0-9])[Mm][\s.\-_]?([0-9]{5})(?![0-9])")
LOJISTA = "lojista"
FUNCIONARIO = "funcionario"
ENDERECO = "endereco_digitado"
MENSAGEM_UM_DESTINO = (
    "Informe um só destinatário: id_cliente (contato do lojista), id_funcionario ou endereco (um e-mail digitado)."
)
MENSAGEM_PAPEL_SEM_LOJISTA = "O papel_contato só vale junto com o id_cliente."
MENSAGEM_ENDERECO_INVALIDO = "O endereco deve ser um e-mail, como nome@exemplo.example."
MENSAGEM_FUNCIONARIO_INVALIDO = "O id_funcionario deve ser como F0001."
MENSAGEM_FUNCIONARIO_NAO_ENCONTRADO = "Funcionário não encontrado."
MENSAGEM_LOJISTA_CITADO = (
    "O texto cita um lojista que está fora da sua carteira. Tire o código dele do assunto e do corpo. Nada foi enviado."
)
AVISO_DESTINATARIO_EXTERNO = (
    "O destinatário é um endereço digitado, que não está no cadastro de clientes nem de funcionários. Confira o "
    "endereço antes de confirmar: ele recebe exatamente este texto. CPF, cartão, telefone e e-mail no texto saem mascarados."
)
AVISO_ENDERECO_DE_EXEMPLO = (
    "Este endereço é de exemplo (como os contatos do mock) e não existe: se você confirmar, o e-mail não chega a ninguém."
)
AVISO_DIGITAR_ENDERECO = (
    "Como o texto leva dado sensível ou o assistente leu conteúdo de terceiros há pouco, para confirmar digite o "
    "endereço do destinatário, igual ao que aparece acima."
)
VALOR_EM_REAIS = re.compile(r"R\$\s?\d")
ROTULOS_DOS_MASCARADOS = {"cpf": "CPF", "cartao": "cartão", "telefone": "telefone", "email": "e-mail", "numero": "outro número"}


class EnviarEmail(FerramentaComConfirmacao):
    nome = "enviar_email"
    area = "comunicacao"
    integracoes = ("email", "google_workspace", "microsoft_365")  # a forma de envio é escolha de cada pessoa
    integracoes_alternativas = True
    nivel_minimo = "N1"
    areas_permitidas = ("atendimento", "financeiro")
    categorias_dados = ("contato",)
    campos_liberados = (
        *FerramentaComConfirmacao.campos_liberados,
        "assunto",
        "corpo",
        "id_mensagem",
        "endereco_digitado",
        "enviado_por",
        "rota",
    )
    sensibilidade = "pessoal"
    conteudo_terceiros = False
    status = "ativa"
    titulo = "Enviar e-mail"
    descricao_para_pessoa = (
        "Prepara um e-mail para um contato do lojista, um colega ou um endereço digitado; ele só sai depois que você confirma."
    )
    rotulos_da_previa = {
        "para": "Para",
        "endereco_digitado": "Para (endereço digitado)",
        "enviado_por": "Enviado por",
        "assunto": "Assunto",
        "corpo": "Mensagem",
    }
    campos_so_da_interface = ("enviado_por",)  # a conta da pessoa: o modelo não precisa dela
    parametros = {
        "id_cliente": {"tipo": "texto", "obrigatorio": False},
        "papel_contato": {"tipo": "texto", "obrigatorio": False},
        "id_funcionario": {"tipo": "texto", "obrigatorio": False},
        "endereco": {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": TAMANHO_DO_ENDERECO},
        "assunto": {"tipo": "texto", "obrigatorio": True, "tamanho_maximo": TAMANHO_ASSUNTO},
        "corpo": {"tipo": "texto", "obrigatorio": True, "tamanho_maximo": TAMANHO_CORPO},
    }

    def montar(self, argumentos, usuario):
        endereco = argumentos.get("endereco")
        endereco_da_automacao = envio_automatico.endereco_da_automacao(endereco)
        da_automacao = endereco_da_automacao != endereco  # o agente escreveu o marcador, não o endereço
        if da_automacao:
            argumentos = {**argumentos, "endereco": endereco_da_automacao}
        rota = envio_de_email.rota_da_pessoa(usuario.id_usuario)
        envio_de_email.exigir_pronta(rota, usuario.id_usuario)  # a forma escolhida não está pronta: nem a prévia sai
        limite_de_envios.exigir(usuario.id_usuario)  # no teto, a pessoa não revisa um e-mail que não sairia
        tipo = _tipo_do_destinatario(argumentos)
        mascara_do_texto = LIVRE if tipo == LOJISTA else TEXTO_QUE_SAI
        assunto = mascarar_valor(mascara_do_texto, argumentos["assunto"])  # vai o que a pessoa revisou
        corpo = mascarar_valor(mascara_do_texto, argumentos["corpo"])
        if not assunto or not corpo:
            raise ErroFerramenta("parametro_invalido", "Assunto e corpo não podem ficar vazios.")
        if not email_smtp.assunto_valido(assunto):  # a mesma regra do envio: quebra de linha injeta cabeçalho
            raise ErroFerramenta("parametro_invalido", email_smtp.MENSAGEM_ASSUNTO_INVALIDO)
        if not email_smtp.corpo_valido(corpo):
            raise ErroFerramenta("parametro_invalido", email_smtp.MENSAGEM_CORPO_INVALIDO)
        destino = _destino(tipo, argumentos, usuario)
        _exigir_codigos_na_carteira(usuario, assunto, corpo)
        conteudo = {**destino, "rota": rota, "assunto": assunto, "corpo": corpo}
        if email_smtp.endereco_de_exemplo(destino["email"]):
            conteudo["endereco_de_exemplo"] = True
        if tipo != LOJISTA:  # o lojista recebe o texto que é dele; para os outros, a prévia diz o que está saindo
            conteudo["dados_no_texto"] = _dados_no_texto(assunto, corpo)
        if tipo == ENDERECO and _pede_o_endereco_digitado(conteudo["dados_no_texto"], usuario):
            conteudo["endereco_a_digitar"] = destino["email"]
        if da_automacao:  # o endereço fixado é só da interface: o modelo escreveu o marcador e não o vê de volta
            conteudo["campos_so_da_interface"] = ["endereco_digitado"]
        previa = {
            **_previa_do_destino(destino),
            "enviado_por": envio_de_email.conta_exibivel(rota, usuario.id_usuario),
            "assunto": assunto,
            "corpo": corpo,
        }
        if tipo == ENDERECO:
            previa["destinatario_externo"] = True
        return conteudo, previa

    def destino_do_envio(self, conteudo):
        return conteudo["email"] if conteudo.get("tipo") == ENDERECO else None

    def com_dado_sensivel(self, conteudo):
        dados_no_texto = conteudo.get("dados_no_texto") or {}
        return bool(dados_no_texto.get("mascarados") or dados_no_texto.get("lojistas"))

    def aviso_da_previa(self, conteudo=None):
        conteudo = conteudo or {}
        avisos = []
        if conteudo.get("destinatario_externo"):
            avisos.append(AVISO_DESTINATARIO_EXTERNO)
        if conteudo.get("endereco_de_exemplo"):
            avisos.append(AVISO_ENDERECO_DE_EXEMPLO)
        if dados_no_texto := _aviso_dos_dados_no_texto(conteudo.get("dados_no_texto")):
            avisos.append(dados_no_texto)
        if conteudo.get("endereco_a_digitar"):
            avisos.append(AVISO_DIGITAR_ENDERECO)
        return " ".join(avisos) or None

    def texto_do_campo(self, campo, valor):
        if campo == "para" and isinstance(valor, dict):
            if valor.get("papel") == FUNCIONARIO:
                return f"{valor.get('nome')} ({valor.get('email')})"
            return f"{valor.get('email')} ({valor.get('papel')} do {valor.get('codigo')})"
        return super().texto_do_campo(campo, valor)

    def efetivar(self, conteudo, usuario):
        # A carteira pode ter mudado desde a prévia: confere de novo antes de enviar.
        if conteudo["tipo"] == LOJISTA:
            lojista.exigir_acesso(usuario, conteudo["codigo"])
        _exigir_codigos_na_carteira(usuario, conteudo["assunto"], conteudo["corpo"])
        funcionario = dados_sinteticos.contato_do_funcionario(usuario.id_usuario)  # o destinatário responde a ele
        with limite_de_envios.reservar(usuario.id_usuario):
            id_mensagem = envio_de_email.enviar(
                conteudo["rota"], usuario.id_usuario, conteudo["email"], conteudo["assunto"], conteudo["corpo"], funcionario
            )
        return {"id_mensagem": id_mensagem, "para": _resumo_do_destino(conteudo), "rota": conteudo["rota"]}

    def mensagem_ao_confirmar(self, dados):
        return f"E-mail enviado por {envio_de_email.ROTULOS[dados['rota']]}."


def _tipo_do_destinatario(argumentos):
    """`lojista`, `funcionario` ou `endereco_digitado`: exatamente um dos três destinos veio preenchido."""
    informados = [
        tipo
        for tipo, campo in ((LOJISTA, "id_cliente"), (FUNCIONARIO, "id_funcionario"), (ENDERECO, "endereco"))
        if argumentos.get(campo)
    ]
    if len(informados) != 1:
        raise ErroFerramenta("parametro_invalido", MENSAGEM_UM_DESTINO)
    if argumentos.get("papel_contato") is not None and informados[0] != LOJISTA:
        raise ErroFerramenta("parametro_invalido", MENSAGEM_PAPEL_SEM_LOJISTA)
    return informados[0]


def _destino(tipo, argumentos, usuario):
    """O destinatário já conferido: `{"tipo", "email", ...}`, com o que a prévia e o registro precisam."""
    if tipo == LOJISTA:
        return _contato_do_lojista(argumentos, usuario)
    if tipo == FUNCIONARIO:
        return _colega(argumentos["id_funcionario"])
    endereco = argumentos["endereco"].strip()
    if not email_smtp.ENDERECO_RE.fullmatch(endereco) or not email_smtp.endereco_valido(endereco):
        raise ErroFerramenta("parametro_invalido", MENSAGEM_ENDERECO_INVALIDO)
    return {"tipo": ENDERECO, "email": endereco, "destinatario_externo": True}


def _contato_do_lojista(argumentos, usuario):
    codigo, papel = argumentos["id_cliente"], argumentos.get("papel_contato")
    if papel is not None and papel not in dados_sinteticos.PAPEIS_CONTATO:
        raise ErroFerramenta("parametro_invalido", "Papel de contato desconhecido.")
    lojista.exigir_acesso(usuario, codigo)
    contato = dados_sinteticos.contato_para_email(codigo, (papel,) if papel else PAPEIS_SEM_ESCOLHA)
    if contato is None:
        raise ErroFerramenta("nao_encontrado", "O lojista não tem contato com esse papel.")
    return {"tipo": LOJISTA, "codigo": codigo, "papel": contato["papel"], "email": contato["email"]}


def _colega(id_funcionario):
    if not PADRAO_FUNCIONARIO.fullmatch(id_funcionario):
        raise ErroFerramenta("parametro_invalido", MENSAGEM_FUNCIONARIO_INVALIDO)
    contato = dados_sinteticos.contato_do_funcionario(id_funcionario) if diretorio.buscar_usuario(id_funcionario) else None
    if contato is None or not email_smtp.endereco_valido(contato.get("email")):
        raise ErroFerramenta("nao_encontrado", MENSAGEM_FUNCIONARIO_NAO_ENCONTRADO)
    return {
        "tipo": FUNCIONARIO,
        "codigo": id_funcionario,
        "papel": FUNCIONARIO,
        "nome": contato["nome"],
        "email": contato["email"],
    }


def _dados_no_texto(assunto, corpo):
    """O que o texto leva além das palavras: o que a máscara escondeu, os lojistas citados e se há valor em reais."""
    texto = f"{assunto}\n{corpo}"
    return {
        "mascarados": contar_mascarados(texto),
        "lojistas": _codigos_citados(texto),
        "valores": VALOR_EM_REAIS.search(texto) is not None,
    }


def _pede_o_endereco_digitado(dados_no_texto, usuario):
    """Endereço digitado só pede para ser digitado de novo quando há o que proteger: dado sensível no texto, ou texto
    de terceiros lido há pouco (a rota de ataque de uma instrução escondida). Sem isso, a caixa de conferência basta."""
    leu_terceiros = leitura_de_terceiros.leu_ha_pouco(usuario.id_usuario)
    return bool(dados_no_texto["mascarados"] or dados_no_texto["lojistas"] or leu_terceiros)


def _aviso_dos_dados_no_texto(dados_no_texto):
    """A frase da prévia sobre o que está saindo no texto; None se o texto não leva nada que mereça aviso."""
    if not dados_no_texto:
        return None
    achados = []
    if dados_no_texto["mascarados"]:
        tipos = (f"{ROTULOS_DOS_MASCARADOS[tipo]} ({quantos})" for tipo, quantos in dados_no_texto["mascarados"].items())
        achados.append(f"dado pessoal que foi mascarado: {', '.join(tipos)}")
    lojistas = dados_no_texto["lojistas"]
    if lojistas:
        achados.append(f"cita {'o lojista' if len(lojistas) == 1 else 'os lojistas'} {', '.join(lojistas)}")
    if dados_no_texto["valores"]:
        achados.append("cita valores em reais")
    return f"O que sai no texto: {'; '.join(achados)}." if achados else None


def _previa_do_destino(destino):
    if destino["tipo"] == ENDERECO:
        return {"endereco_digitado": destino["email"]}
    return {"para": {chave: destino[chave] for chave in ("codigo", "papel", "nome", "email") if chave in destino}}


def _resumo_do_destino(conteudo):
    """Quem recebeu, sem o endereço: o código e o papel do cadastro, ou só que foi um endereço digitado."""
    if conteudo["tipo"] == ENDERECO:
        return {"papel": ENDERECO}
    return {"codigo": conteudo["codigo"], "papel": conteudo["papel"]}


def _codigos_citados(*textos):
    """Os códigos de lojista citados nos textos, já no formato `M00007`, sem repetir."""
    return sorted({f"M{numeros}" for texto in textos for numeros in CODIGO_CITADO.findall(texto)})


def _exigir_codigos_na_carteira(usuario, *textos):
    """Ninguém recebe, por e-mail, dado de lojista de fora da carteira de quem pediu (nem o contato de outro lojista)."""
    for codigo in _codigos_citados(*textos):
        try:
            lojista.exigir_acesso(usuario, codigo)
        except ErroFerramenta as erro:
            if erro.tipo_erro == "permissao_negada":
                raise ErroFerramenta("permissao_negada", MENSAGEM_LOJISTA_CITADO) from None


FERRAMENTA = EnviarEmail()
