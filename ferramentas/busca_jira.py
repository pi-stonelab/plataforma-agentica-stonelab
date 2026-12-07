"""O que as ferramentas de leitura de chamados do Jira (os meus e a busca) têm em comum: filtros e resposta.

- O modelo escolhe entre opções fixas (situação, responsável) e escreve só palavras de busca; a consulta ao Jira
  (JQL) é montada pelo conector, então ele nunca sai da lista de projetos liberados.
- Cada linha é curta: sem descrição, comentário nem pessoa. Para o resto, `consultar_chamado_jira`.
"""

from ferramentas.base import ErroFerramenta
from ferramentas.integracoes.conector import sem_acento
from ferramentas.integracoes.jira.conector import CONECTOR as JIRA
from ferramentas.integracoes.jira.conector import FONTE_REAL, FONTE_SIMULADA
from ferramentas.mascara import mascarar_valor
from ferramentas.mensagens_internas import TEXTO_QUE_SAI, escolher_da_lista

SITUACOES = {
    "abertos": "abertos",
    "aberto": "abertos",
    "a fazer": "a_fazer",
    "em andamento": "em_andamento",
    "concluidos": "concluidos",
    "concluido": "concluidos",
    "todos": "todos",
}
RESPONSAVEIS = {
    "qualquer": "qualquer",
    "todos": "qualquer",
    "eu": "eu",
    "ninguem": "sem_responsavel",
    "sem responsavel": "sem_responsavel",
}
OPCOES_DE_SITUACAO = "abertos, a fazer, em andamento, concluídos ou todos"
OPCOES_DE_RESPONSAVEL = "qualquer, eu ou ninguém (sem responsável)"

PARAMETRO_SITUACAO = {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": 30}
PARAMETRO_PROJETO = {"tipo": "texto", "obrigatorio": False, "tamanho_maximo": 20}


def opcao(valor, opcoes, padrao, rotulo, validas):
    """A opção que `valor` pede, sem diferença de maiúscula, acento nem "_"; em branco, `padrao`."""
    if valor is None or not valor.strip():
        return padrao
    achada = opcoes.get(" ".join(sem_acento(valor).replace("_", " ").split()))
    if achada is None:
        raise ErroFerramenta("parametro_invalido", f"{rotulo} fora da lista. Use: {validas}.")
    return achada


def projetos_pedidos(argumentos):
    """O projeto pedido, na grafia da lista do .env; sem pedido, vazio (a busca olha todos os liberados)."""
    pedido = argumentos.get("projeto")
    if pedido is None or not pedido.strip():
        return ()
    return (escolher_da_lista(pedido, JIRA.destinos()[0], "Projeto"),)


def sem_dado_pessoal(texto):
    """Texto que chega do Jira: e-mail, CPF, cartão e telefone mascarados antes de ir ao modelo."""
    return mascarar_valor(TEXTO_QUE_SAI, texto) if isinstance(texto, str) else texto


def buscar_chamados(usuario, argumentos, responsavel, texto=""):
    """A resposta das duas ferramentas: as linhas da busca, quantas vieram e se há mais do que o limite."""
    situacao = opcao(argumentos.get("situacao"), SITUACOES, "abertos", "Situação", OPCOES_DE_SITUACAO)
    chamados, truncado = JIRA.buscar(usuario.id_usuario, projetos_pedidos(argumentos), situacao, responsavel, texto)
    return {
        "chamados": [{**chamado, "resumo": sem_dado_pessoal(chamado["resumo"])} for chamado in chamados],
        "quantidade": len(chamados),
        "truncado": truncado,
        "fonte": FONTE_SIMULADA if JIRA.demonstracao() else FONTE_REAL,
    }
