"""A criação de automação pelo chat: o lado do back-end do encaixe de `ferramentas/automacoes_da_plataforma.py`.

A ferramenta `criar_automacao` pede duas coisas, cada uma com sessão própria (ela roda dentro do turno do agente):
`interpretar_para_ferramenta` confere tudo o que a criação conferiria e entende a agenda, sem gravar; depois que a pessoa
confirma o cartão, `criar_para_ferramenta` cria com as mesmas regras de `POST /automacoes`. Quem identifica a pessoa é o
`id_usuario` da camada 2 (o funcionário), nunca algo que o modelo escreveu.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import HTTPException
from ferramentas import automacoes_da_plataforma as encaixe
from ferramentas.automacoes_da_plataforma import AutomacaoRecusada
from seguranca.permissoes import AcessoNegado
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import agenda, automacoes, interpretar_automacao, models
from app.db import SessaoLocal
from app.permissoes import Acesso, AcessoRecusado, DiretorioIndisponivel, montar_acesso

MENSAGEM_SEM_ACESSO = "Seu perfil não cria automações."
MENSAGEM_DIRETORIO = "Não consegui conferir o seu cadastro agora. Nada foi criado; tente de novo em instantes."
MENSAGEM_SEM_AGENTE = "Só dá para criar uma automação numa conversa com um agente. Nada foi criado."
MENSAGEM_AGENTE_NAO_EXECUTAVEL = "Você não pode usar o agente desta conversa em uma automação. Nada foi criado."


def ligar() -> None:
    """Liga a ferramenta ao back-end (no `lifespan`)."""
    encaixe.ligar(interpretar_para_ferramenta, criar_para_ferramenta)


def desligar() -> None:
    encaixe.desligar()


def interpretar_para_ferramenta(
    id_usuario: str, agente_id: str | None, pedido: str, quando: str, nome: str | None
) -> dict:
    """Confere o pedido e entende a agenda: `nome`, `agente_nome`, `frequencia`, `dias_semana`, `hora`, `data` (só na
    execução única), `agenda_texto` e `deducoes`. Não grava nada. Levanta `AutomacaoRecusada` com a mensagem que a
    pessoa lê."""
    instrucao = automacoes.validar_instrucao(pedido)
    texto_do_quando = automacoes.validar_quando(quando)
    nome = automacoes.validar_nome(nome or interpretar_automacao.nome_da(instrucao)[: automacoes.LIMITE_DO_NOME])
    frequencia, dias, hora, data, deducoes = interpretar_automacao.interpretar_agenda(texto_do_quando)
    if data is not None:  # AutomacaoInvalida já é uma AutomacaoRecusada, com a mensagem que a pessoa lê
        automacoes.exigir_horario_adiante(frequencia, agenda.instante_da_data(data, hora))
    with SessaoLocal() as sessao:
        acesso = _acesso_da_pessoa(sessao, id_usuario)
        with _conferindo_o_agente(agente_id):
            agente = automacoes.exigir_agente_executavel(sessao, acesso, agente_id)
        automacoes.exigir_vaga(sessao, acesso.conta.id)
        return {
            "nome": nome,
            "agente_nome": agente.nome,
            "frequencia": frequencia,
            "dias_semana": dias,
            "hora": hora,
            "data": data.isoformat() if data else None,
            "agenda_texto": agenda.texto_da_agenda(frequencia, dias, hora, data, agenda.hoje_em_brasilia()),
            "deducoes": deducoes,
        }


def criar_para_ferramenta(id_usuario: str, agente_id: str | None, dados: dict) -> dict:
    """Cria a automação ativa com `criada_por = "chat"` e devolve `id` e `agenda_texto`. O acesso da pessoa ao agente é
    conferido de novo: o cartão pode ter esperado, e a pessoa ou o agente mudar nesse meio tempo."""
    with SessaoLocal() as sessao:
        acesso = _acesso_da_pessoa(sessao, id_usuario)
        with _conferindo_o_agente(agente_id):
            automacao = automacoes.criar_automacao(
                sessao, acesso, agente_id=agente_id, criada_por=automacoes.CRIADA_PELO_CHAT, **dados
            )
        return {"id": automacao.id, "agenda_texto": automacoes.texto_da_agenda_de(automacao)}


def _acesso_da_pessoa(sessao: Session, id_usuario: str) -> Acesso:
    id_da_conta = sessao.scalar(select(models.Usuario.id).where(models.Usuario.id_funcionario == id_usuario))
    try:
        acesso = montar_acesso(sessao, id_da_conta)
    except AcessoRecusado:
        raise AutomacaoRecusada(MENSAGEM_SEM_ACESSO, "permissao_negada") from None
    except DiretorioIndisponivel:
        raise AutomacaoRecusada(MENSAGEM_DIRETORIO, "integracao_indisponivel") from None
    if acesso.ferramentas is None:
        raise AutomacaoRecusada(MENSAGEM_SEM_ACESSO, "permissao_negada")
    return acesso


@contextmanager
def _conferindo_o_agente(agente_id: str | None) -> Iterator[None]:
    """Dentro do bloco, o 404 e o 403 da checagem do agente viram a recusa da ferramenta."""
    if not agente_id:
        raise AutomacaoRecusada(MENSAGEM_SEM_AGENTE)
    try:
        yield
    except (HTTPException, AcessoNegado):
        raise AutomacaoRecusada(MENSAGEM_AGENTE_NAO_EXECUTAVEL, "permissao_negada") from None
