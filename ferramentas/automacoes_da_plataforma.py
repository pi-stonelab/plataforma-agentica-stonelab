"""Ponto de encaixe da `criar_automacao`: as automações vivem no back-end, e esta pasta não importa o back-end.

Mesmo desenho de `governanca.adicionar_destino` e de `confirmacoes.ligar_deposito`: o back-end liga duas funções ao subir
e a ferramenta chama pelas funções deste módulo. Sem encaixe ligado, a ferramenta responde `integracao_indisponivel`.

- `interpretar(id_usuario, agente_id, pedido, quando, nome)` confere o que a criação conferiria (acesso da pessoa, agente
  que ela executa, vaga entre as 10 ativas) e devolve a agenda entendida, sem gravar nada: `nome`, `agente_nome`,
  `frequencia`, `dias_semana`, `hora`, `data` (AAAA-MM-DD, só na execução única; senão None), `agenda_texto` e `deducoes`.
- `criar(id_usuario, agente_id, dados)` cria a automação com as mesmas regras de `POST /automacoes` e devolve `id` e
  `agenda_texto`. `dados` traz `nome`, `instrucao`, `frequencia`, `dias_semana`, `hora` e `data`.

Quem recusa levanta `AutomacaoRecusada`, com uma mensagem fixa que a pessoa e o agente podem ler.
"""

FERRAMENTA_CRIAR_AUTOMACAO = "criar_automacao"
LIMITE_DO_NOME = 80
LIMITE_DA_INSTRUCAO = 1000
LIMITE_DO_QUANDO = 200
MENSAGEM_DADO_PESSOAL = (
    "Não escreva CPF, cartão, e-mail nem telefone aqui. Use o código do lojista (como M00001): o agente consulta o resto."
)
MENSAGEM_SEM_ENCAIXE = "As automações não estão disponíveis agora. Nada foi criado."

_ENCAIXE = {"interpretar": None, "criar": None}


class AutomacaoRecusada(ValueError):
    """A criação foi recusada. `tipo_erro` é o da ferramenta (`parametro_invalido`, `permissao_negada`...)."""

    def __init__(self, mensagem, tipo_erro="parametro_invalido"):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.tipo_erro = tipo_erro


def ligar(interpretar, criar):
    """O back-end liga as duas funções ao subir."""
    _ENCAIXE.update(interpretar=interpretar, criar=criar)


def desligar():
    """Desfaz o encaixe (fim da API e testes)."""
    ligar(None, None)


def _funcao(nome):
    funcao = _ENCAIXE[nome]
    if funcao is None:
        raise AutomacaoRecusada(MENSAGEM_SEM_ENCAIXE, "integracao_indisponivel")
    return funcao


def interpretar(id_usuario, agente_id, pedido, quando, nome):
    return _funcao("interpretar")(id_usuario, agente_id, pedido, quando, nome)


def criar(id_usuario, agente_id, dados):
    return _funcao("criar")(id_usuario, agente_id, dados)
