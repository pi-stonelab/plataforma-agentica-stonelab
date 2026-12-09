"""Conversas e mensagens (frontend/CONTRATO_API.md, §4.3 a §4.8 e §5.6 a §5.9).

Uma conversa é só da pessoa que a abriu: a consulta já filtra pelo id do token, e a conversa de outra
pessoa responde 404 (inclusive para o admin).
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from ferramentas import catalogo, confirmacoes
from ferramentas.automacoes_da_plataforma import FERRAMENTA_CRIAR_AUTOMACAO
from pydantic import BaseModel, Field
from seguranca import permissoes as seg
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import automacoes, models
from app.agentes_do_pedido import AgentesDoPedido
from app.auth import AcessoAtual
from app.config import configuracao
from app.datas import iso
from app.db import obter_sessao
from app.mensagens import (
    TAMANHO_DO_TITULO,
    historico_de,
    mensagem_do_agente,
    mensagens_da_conversa,
    novo_id,
    proxima_ordem,
)
from app.orquestrador import UsoDoTurno, configuracao_do_agente, executar_agente

router = APIRouter(tags=["conversas"])

MENSAGEM_CONVERSA = "Conversa não encontrada."
MENSAGEM_VAZIA = "Escreva uma mensagem."
MENSAGEM_LONGA = "Mensagem muito longa (máximo 2.000 caracteres)."
MENSAGEM_MODELO = "O modelo não respondeu. Tente de novo."
MENSAGEM_REGISTRO_DE_USO = "Não foi possível registrar o uso do modelo. Tente de novo em instantes."
MENSAGEM_CARTAO_PENDENTE = "Responda ao cartão de confirmação para a automação continuar."
MENSAGEM_CONFIRMACAO = "Confirmação não encontrada."
MENSAGEM_JA_DECIDIDA = "Esta ação já foi confirmada ou cancelada."
LIMITE_DO_TEXTO = 2000
# Turno que terminou porque o modelo não respondeu: vira 504 e nada é gravado, para a pessoa
# reenviar o mesmo texto sem duplicar a conversa.
MOTIVOS_DE_MODELO = {"modelo_indisponivel", "tempo"}


class NovaConversa(BaseModel):
    agente_id: str


class NovaMensagem(BaseModel):
    texto: str


class Decisao(BaseModel):
    aprovar: bool
    # E-mail para um endereço digitado: a pessoa marca que conferiu o endereço. Sem isso, a prévia não se confirma.
    destinatario_conferido: bool = False
    # Com dado sensível no texto, no lugar da caixa a pessoa digita o endereço do destinatário.
    endereco_digitado: str | None = Field(default=None, max_length=254)


def obter_llm(request: Request):
    """O LLMClient criado na subida da API (main.ciclo_de_vida). Os testes trocam por um roteiro."""
    return request.app.state.llm


# ---------------------------------------------------------------- rotas
@router.get("/conversas")
def listar_conversas(acesso: AcessoAtual, sessao: Annotated[Session, Depends(obter_sessao)]) -> list[dict]:
    """As conversas da pessoa, da mais recente para a mais antiga."""
    linhas = sessao.execute(
        select(models.Conversa, models.Agente.nome, models.Automacao.nome)
        .join(models.Agente, models.Agente.id == models.Conversa.agente_id)
        .outerjoin(models.Automacao, models.Automacao.id == models.Conversa.automacao_id)
        .where(models.Conversa.usuario_id == acesso.conta.id)
        .order_by(models.Conversa.atualizada_em.desc())
    ).all()
    return [
        {
            "id": conversa.id,
            "agente": {"id": conversa.agente_id, "nome": nome_do_agente},
            "titulo": conversa.titulo,
            **dados_da_origem(conversa, nome_da_automacao),
            "criada_em": iso(conversa.criada_em),
            "atualizada_em": iso(conversa.atualizada_em),
        }
        for conversa, nome_do_agente, nome_da_automacao in linhas
    ]


@router.post("/conversas", status_code=status.HTTP_201_CREATED)
def abrir_conversa(
    pedido: NovaConversa, acesso: AcessoAtual, sessao: Annotated[Session, Depends(obter_sessao)]
) -> dict:
    """Abre uma conversa vazia. 404 se a pessoa não vê o agente; 403 se vê mas não pode executar."""
    agentes = AgentesDoPedido(sessao, acesso, [pedido.agente_id])
    linha = agentes.linha_visivel(pedido.agente_id)
    agentes.exigir_execucao(linha)
    conversa = models.Conversa(id=novo_id("cv"), usuario_id=acesso.conta.id, agente_id=linha.id)
    sessao.add(conversa)
    sessao.commit()
    return conversa_saida(sessao, agentes, conversa)


@router.get("/conversas/{conversa_id}")
def obter_conversa(
    conversa_id: str, acesso: AcessoAtual, sessao: Annotated[Session, Depends(obter_sessao)]
) -> dict:
    conversa = conversa_da_pessoa(sessao, conversa_id, acesso.conta.id)
    agentes = AgentesDoPedido(sessao, acesso, [conversa.agente_id])
    return conversa_saida(sessao, agentes, conversa)


@router.post("/conversas/{conversa_id}/mensagens")
def enviar_mensagem(
    conversa_id: str,
    pedido: NovaMensagem,
    acesso: AcessoAtual,
    sessao: Annotated[Session, Depends(obter_sessao)],
    llm: Annotated[object, Depends(obter_llm)],
) -> dict:
    """Um turno do agente: grava a pergunta e a resposta com o rastro e devolve a resposta."""
    conversa = conversa_da_pessoa(sessao, conversa_id, acesso.conta.id)
    texto = validar_texto(pedido.texto)

    # A conversa é da pessoa: quem perdeu o acesso ao agente recebe 403 (não 404), como no contrato.
    agentes = AgentesDoPedido(sessao, acesso, [conversa.agente_id])
    linha = sessao.get(models.Agente, conversa.agente_id)
    execucao_id = uuid.uuid4().hex
    agentes.exigir_execucao(linha, execucao_id)
    agente = agentes.agentes[linha.id]
    ferramentas_do_agente, prompt_sistema = configuracao_do_agente(
        agente, linha.ferramentas or (), linha.instrucoes, linha.objetivo
    )
    if conversa.origem == automacoes.ORIGEM_DA_CONVERSA:  # automação não cria automação, nem na resposta da pessoa
        ferramentas_do_agente = tuple(n for n in ferramentas_do_agente if n not in catalogo.NAO_RODAM_EM_AUTOMACAO)

    mensagens = mensagens_da_conversa(sessao, conversa.id)
    # Conversa de automação com prévia esperando: a automação só continua depois da decisão no cartão.
    if conversa.origem == automacoes.ORIGEM_DA_CONVERSA and automacoes.previa_pendente_na_ultima_mensagem(
        mensagens, acesso.ferramentas
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, detail=MENSAGEM_CARTAO_PENDENTE)
    ultima = mensagens[-1] if mensagens else None
    estado = conversa.estado if ultima is not None and ultima.tipo == "pergunta" else None

    uso_do_turno = UsoDoTurno(acesso.conta.id, conversa_id, execucao_id)

    sessao.commit()
    # Primeira checagem (acesso ao agente) no decorator; a segunda, por ferramenta, no catálogo.
    turno = executar_agente(
        agentes.plataforma,
        acesso.pessoa,
        agente,
        execucao_id,
        pergunta=texto,
        usuario_ferramentas=acesso.ferramentas,
        ferramentas_do_agente=ferramentas_do_agente,
        prompt_sistema=prompt_sistema,
        chamar_modelo=llm.como_chamar_modelo(ao_responder=uso_do_turno.registrar),
        historico=historico_de(mensagens),
        estado=estado,
        segundos_por_turno=configuracao.turno_segundos,
    )
    if uso_do_turno.sem_registro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=MENSAGEM_REGISTRO_DE_USO)
    if turno.tipo == "limite" and turno.motivo in MOTIVOS_DE_MODELO:
        raise HTTPException(status.HTTP_504_GATEWAY_TIMEOUT, detail=MENSAGEM_MODELO)
    # Escrita em duas fases: a prévia que este turno deixou esperando a pessoa vira o cartão de confirmação.
    confirmacao = (
        confirmacoes.confirmacao_da_execucao(execucao_id, acesso.ferramentas) if acesso.ferramentas else None
    )

    agora = datetime.now(UTC)
    proxima = len(mensagens)
    sessao.add(
        models.Mensagem(
            id=novo_id("m"), conversa_id=conversa.id, ordem=proxima, autor="usuario", texto=texto, criada_em=agora
        )
    )
    resposta = mensagem_do_agente(conversa.id, proxima + 1, turno, uso_do_turno.uso, execucao_id, confirmacao)
    sessao.add(resposta)
    if conversa.titulo is None:
        conversa.titulo = texto[:TAMANHO_DO_TITULO]
    conversa.estado = turno.estado if turno.tipo == "pergunta" else None
    conversa.atualizada_em = resposta.criada_em
    sessao.commit()
    automacoes.atualizar_execucao_da_conversa(sessao, conversa, acesso.ferramentas)

    return resposta_agente(resposta)


@router.post("/conversas/{conversa_id}/confirmacoes/{confirmacao_id}")
def decidir_confirmacao(
    conversa_id: str,
    confirmacao_id: str,
    pedido: Decisao,
    acesso: AcessoAtual,
    sessao: Annotated[Session, Depends(obter_sessao)],
) -> dict:
    """Confirma ou cancela a prévia de uma escrita (frontend/CONTRATO_API.md, §6.2).

    Quem age é `ferramentas.confirmacoes`: só o mesmo funcionário confirma, a governança é conferida de novo e
    os argumentos reais nunca saem do servidor. Aqui: a conversa é da pessoa (404), ela ainda pode executar o
    agente (403), a prévia é desta conversa (404) e ainda não foi decidida (409).
    """
    conversa = conversa_da_pessoa(sessao, conversa_id, acesso.conta.id)
    original = mensagem_da_confirmacao(sessao, conversa.id, confirmacao_id)
    if original is None or acesso.ferramentas is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=MENSAGEM_CONFIRMACAO)
    if original.confirmacao.get("situacao") != confirmacoes.PENDENTE:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=MENSAGEM_JA_DECIDIDA)

    agentes = AgentesDoPedido(sessao, acesso, [conversa.agente_id])
    agentes.exigir_execucao(sessao.get(models.Agente, conversa.agente_id), original.execucao_id)

    usuario = acesso.ferramentas
    atual = confirmacoes.confirmacao_para_interface(confirmacao_id, usuario)
    if atual is None:
        situacao = confirmacoes.situacao_da_decisao(confirmacao_id, usuario)
        if situacao is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail=MENSAGEM_CONFIRMACAO)
        # Expirou ou foi decidida fora desta rota: o histórico passa a mostrar isso.
        original.confirmacao = {**original.confirmacao, "situacao": situacao}
        sessao.commit()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=confirmacoes.MENSAGEM_JA_DECIDIDA.get(situacao, MENSAGEM_JA_DECIDIDA),
        )

    if pedido.aprovar:
        recusa = confirmacoes.conferencia_que_falta(
            confirmacao_id, usuario, pedido.destinatario_conferido, pedido.endereco_digitado
        )
        if recusa:
            raise HTTPException(422, detail=recusa)
        resultado = confirmacoes.confirmar(
            confirmacao_id, usuario, pedido.destinatario_conferido, pedido.endereco_digitado
        )
    else:
        resultado = confirmacoes.cancelar(confirmacao_id, usuario)
    if pedido.aprovar and confirmacoes.confirmacao_para_interface(confirmacao_id, usuario) is not None:
        situacao = confirmacoes.PENDENTE  # falha passageira: nada saiu e a prévia continua na fila
    elif pedido.aprovar:
        situacao = confirmacoes.situacao_da_decisao(confirmacao_id, usuario) or confirmacoes.APROVADA
    else:
        situacao = confirmacoes.CANCELADA
    original.confirmacao = {**atual, "situacao": situacao}

    agora = datetime.now(UTC)
    nova = models.Mensagem(
        id=novo_id("m"),
        conversa_id=conversa.id,
        ordem=proxima_ordem(sessao, conversa.id),
        autor="agente",
        texto=resultado.get("mensagem") or ("Feito." if resultado.get("status") == "ok" else "Não foi possível."),
        tipo="final",
        trajetoria=[],
        automacao_id=automacao_criada(atual, resultado),
        criada_em=agora,
    )
    sessao.add(nova)
    conversa.atualizada_em = agora
    sessao.commit()
    automacoes.atualizar_execucao_da_conversa(sessao, conversa, usuario)
    return resposta_agente(nova)


# ---------------------------------------------------------------- apoio
def conversa_da_pessoa(sessao: Session, conversa_id: str, usuario_id: str) -> models.Conversa:
    """A conversa, filtrada pelo id do token na própria consulta. De outra pessoa: 404."""
    conversa = sessao.scalar(
        select(models.Conversa).where(
            models.Conversa.id == conversa_id, models.Conversa.usuario_id == usuario_id
        )
    )
    if conversa is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=MENSAGEM_CONVERSA)
    return conversa


def validar_texto(texto: str) -> str:
    texto = texto.strip()
    if not texto:
        raise HTTPException(422, detail=MENSAGEM_VAZIA)
    if len(texto) > LIMITE_DO_TEXTO:
        raise HTTPException(422, detail=MENSAGEM_LONGA)
    return texto


def resposta_agente(mensagem: models.Mensagem) -> dict:
    """`RespostaAgente` (§4.6): a mensagem do agente com o texto em `resposta`."""
    saida = mensagem_saida(mensagem)
    saida["resposta"] = saida.pop("texto")
    del saida["autor"]
    return saida


def automacao_criada(confirmacao: dict, resultado: dict) -> str | None:
    """O id da automação que a ação confirmada criou (a ferramenta `criar_automacao`); `None` em qualquer outra ação."""
    dados = resultado.get("dados")
    if confirmacao.get("ferramenta") != FERRAMENTA_CRIAR_AUTOMACAO or not isinstance(dados, dict):
        return None
    return dados.get("automacao_id")


def mensagem_da_confirmacao(sessao: Session, conversa_id: str, confirmacao_id: str) -> models.Mensagem | None:
    """A mensagem do agente desta conversa que trouxe a prévia `confirmacao_id`."""
    for mensagem in mensagens_da_conversa(sessao, conversa_id):
        if mensagem.confirmacao and mensagem.confirmacao.get("id") == confirmacao_id:
            return mensagem
    return None


def mensagem_saida(mensagem: models.Mensagem) -> dict:
    saida = {
        "id": mensagem.id,
        "autor": mensagem.autor,
        "texto": mensagem.texto,
        "automacao_id": mensagem.automacao_id,
        "criada_em": iso(mensagem.criada_em),
    }
    if mensagem.autor == "agente":
        saida.update(
            tipo=mensagem.tipo,
            trajetoria=mensagem.trajetoria or [],
            uso=mensagem.uso,
            confirmacao=mensagem.confirmacao,
        )
    return saida


def dados_da_origem(conversa: models.Conversa, nome_da_automacao: str | None) -> dict:
    """De onde veio a conversa (`chat` ou `automacao`) e, se foi de uma automação que ainda existe, qual."""
    return {
        "origem": conversa.origem,
        "automacao_id": conversa.automacao_id,
        "automacao_nome": nome_da_automacao,
    }


def conversa_saida(sessao: Session, agentes: AgentesDoPedido, conversa: models.Conversa) -> dict:
    linha = sessao.get(models.Agente, conversa.agente_id)
    agente = agentes.agentes[linha.id]
    automacao = sessao.get(models.Automacao, conversa.automacao_id) if conversa.automacao_id else None
    return {
        "id": conversa.id,
        "agente": {
            "id": linha.id,
            "nome": linha.nome,
            "objetivo": linha.objetivo,
            "ferramentas": agentes.ferramentas(linha),
            "ativo": linha.ativo,
            # Agora, não quando a conversa foi aberta: convite removido ou agente desativado
            # desligam a caixa de texto, mas o histórico continua visível.
            "pode_executar": linha.ativo and agentes.acesso.pessoa.pode(seg.Acao.EXECUTAR, agente),
        },
        **dados_da_origem(conversa, automacao.nome if automacao else None),
        "criada_em": iso(conversa.criada_em),
        "mensagens": [mensagem_saida(m) for m in mensagens_da_conversa(sessao, conversa.id)],
    }

