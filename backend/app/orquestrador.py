"""Orquestrador: roda um turno do agente para uma pessoa, depois da checagem de acesso ao agente.

A função de serviço é decorada com `@exige_permissao(Acao.EXECUTAR)` (ponto 3 do CLAUDE.md): a rota
chama esta função, e o decorator confere a permissão na `Plataforma` deste pedido antes de qualquer
chamada ao modelo. Negado → `AcessoNegado` (o tratador da API responde 403).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from agentes.agente_atendimento import agente as agente_atendimento
from agentes.agente_atendimento.agente import Turno, rodar_turno
from agentes.agente_geral import agente as agente_geral
from agentes.criacao import prompt as prompt_do_criador
from ferramentas import catalogo, governanca
from ferramentas.automacoes_da_plataforma import FERRAMENTA_CRIAR_AUTOMACAO
from seguranca import permissoes as seg
from seguranca.envelope import exige_permissao

from app.llm_client import RespostaLLM
from app.registro import custo_simulado, gravar_uso


@dataclass
class Uso:
    """Soma das chamadas ao modelo de um turno (o objeto `Uso` do contrato, §4.8)."""

    chamadas_modelo: int = 0
    tokens_entrada: int = 0
    tokens_saida: int = 0
    latencia_ms: int = 0
    respostas: list[RespostaLLM] = field(default_factory=list, repr=False)

    def somar(self, resposta: RespostaLLM) -> None:
        self.respostas.append(resposta)
        self.chamadas_modelo += 1
        self.tokens_entrada += resposta.tokens_entrada
        self.tokens_saida += resposta.tokens_saida
        self.latencia_ms += resposta.duracao_ms

    def como_dict(self) -> dict:
        return {
            "chamadas_modelo": self.chamadas_modelo,
            "tokens_entrada": self.tokens_entrada,
            "tokens_saida": self.tokens_saida,
            "latencia_ms": self.latencia_ms,
            "custo": round(custo_simulado(self.tokens_entrada, self.tokens_saida), 4),
        }


class UsoDoTurno:
    """O uso do modelo de um turno: soma as chamadas em `uso` e grava cada uma em `uso_modelo` assim que chega.

    Chamada que não foi gravada fica em `sem_registro`, e quem roda o turno decide o que fazer com ela
    (o chat responde 503, a automação marca a execução como falha)."""

    def __init__(self, usuario_id: str, conversa_id: str, execucao_id: str):
        self.uso = Uso()
        self.sem_registro: list[RespostaLLM] = []
        self._usuario_id = usuario_id
        self._conversa_id = conversa_id
        self._execucao_id = execucao_id

    def registrar(self, resposta: RespostaLLM) -> None:
        self.uso.somar(resposta)
        try:
            gravar_uso(
                resposta,
                usuario_id=self._usuario_id,
                conversa_id=self._conversa_id,
                execucao_id=self._execucao_id,
            )
        except Exception:
            self.sem_registro.append(resposta)
            raise


# Ferramentas da própria plataforma que todo agente tem no chat, além das que o dono escolheu. Não vão para o banco.
FERRAMENTAS_DA_PLATAFORMA_NO_CHAT = (FERRAMENTA_CRIAR_AUTOMACAO,)


def prompt_do_agente(nome: str, objetivo: str, instrucoes: str) -> str:
    """O prompt de sistema de um agente criado por uma pessoa: o do atendimento mais o roteiro dela."""
    return prompt_do_criador.compor(agente_atendimento.SISTEMA, nome, objetivo, instrucoes)


def configuracao_do_agente(
    agente: seg.Agente, ferramentas_salvas: Sequence[str], instrucoes: str = "", objetivo: str = ""
) -> tuple[tuple[str, ...], str]:
    """Ferramentas e prompt de sistema de um agente.

    O agente geral (dono "plataforma") usa o catálogo inteiro e o prompt do geral; os outros, a lista
    salva no banco (mais `FERRAMENTAS_DA_PLATAFORMA_NO_CHAT`) e o prompt do agente de atendimento, com o roteiro de
    quem criou o agente (`instrucoes`) depois dele; sem roteiro, o prompt é o de sempre. Lista de ferramentas e
    roteiro não são permissão: o catálogo ainda confere cargo, área e lojista a cada chamada.
    """
    if agente.dono_id == seg.DONO_PLATAFORMA:
        return tuple(catalogo.nomes()), agente_geral.SISTEMA
    # O catálogo só aceita nomes que existem; um nome antigo no banco vira "ferramenta não encontrada".
    nomes = dict.fromkeys((*ferramentas_salvas, *FERRAMENTAS_DA_PLATAFORMA_NO_CHAT))
    return tuple(nomes), prompt_do_agente(agente.nome, objetivo, instrucoes)


@exige_permissao(seg.Acao.EXECUTAR)
def executar_agente(
    plataforma: seg.Plataforma,
    usuario: seg.Usuario,
    agente: seg.Agente,
    execucao_id: str,
    *,
    pergunta: str,
    usuario_ferramentas: governanca.Usuario | None,
    ferramentas_do_agente: Sequence[str],
    prompt_sistema: str,
    chamar_modelo: Callable[..., str],
    historico: Sequence[tuple[str, str]] = (),
    estado: dict | None = None,
    segundos_por_turno: float | None = None,
    max_passos: int | None = None,
) -> Turno:
    """Um turno do agente com as permissões de quem pediu (primeira checagem já feita pelo decorator).

    `usuario` é a pessoa na camada 1 (acesso ao agente); `usuario_ferramentas`, a mesma pessoa na
    camada 2 (acesso à ferramenta), que o catálogo reconfere a cada USAR.
    """
    return rodar_turno(
        pergunta,
        usuario_ferramentas,
        ferramentas_do_agente,
        chamar_modelo=chamar_modelo,
        historico=historico,
        estado=estado,
        contexto={
            "execucao_id": execucao_id,
            "agente_id": str(agente.id),
            "segundos_por_turno": segundos_por_turno,
            "max_passos": max_passos,
        },
        prompt_sistema=prompt_sistema,
    )
