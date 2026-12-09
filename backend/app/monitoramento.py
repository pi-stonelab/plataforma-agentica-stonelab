"""Monitoramento: uso do modelo, saúde dos agentes e alertas (frontend/CONTRATO_API.md, §6.5 e §4.1).

Tudo é calculado na hora, do que a plataforma já grava: `uso_modelo` (tokens, latência e custo de cada chamada ao
modelo), `mensagens` (uma execução é uma resposta do agente), `execucoes_ferramenta` (falha de ferramenta) e
`automacoes` (pausas). Nada aqui grava no banco, e nenhum texto de conversa, argumento de ferramenta ou dado de
lojista é lido: só contagens, tempos e nomes de agente. Por isso os números crescem sozinhos com o uso.

O escopo vem do perfil: Colaborador vê o próprio uso; Supervisor, o dos agentes das suas áreas; AdminGlobal, o da
plataforma; GestorDeAcessos não acompanha uso (AcessoNegado, que a API responde com 403). O Auditor não usa agentes e
cai no escopo pessoal. Nas listas de agentes e de alertas só entra o agente que a pessoa pode VER segundo `seguranca/`:
o uso de um agente privado de outra pessoa conta nos totais, mas o agente não aparece com nome.

Os dias são os de Brasília. Datas vão ao banco sempre em UTC.
"""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from seguranca import permissoes as seg
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models
from app.agentes_do_pedido import AgentesDoPedido
from app.config import configuracao
from app.datas import BRASILIA, em_brasilia, em_utc, iso
from app.permissoes import Acesso, nome_da_area
from app.registro import PRECO_ENTRADA_POR_MILHAO, PRECO_SAIDA_POR_MILHAO

MAXIMO_DE_DIAS = 90
CASAS_DO_VALOR = 4

AVISO_DO_LIMITE = 0.8  # a partir de 80% do limite do mês o alerta vira "aviso"; em 100% vira "erro"
TAXA_DE_ERRO_ATENCAO = 0.06  # acima disso o agente fica em "atencao"
TAXA_DE_ERRO_CRITICA = 0.15  # acima disso, em "critico"

JANELA_DOS_ALERTAS = timedelta(hours=24)
MARGEM_DO_REGISTRO = timedelta(hours=1)  # a ferramenta registra um pouco antes da resposta do agente ser gravada
MAXIMO_DE_ALERTAS = 50
ERRO_QUE_NAO_E_FALHA = "permissao_negada"  # a barreira funcionando, não uma falha (contrato 6.5)
GRAVIDADE = {"erro": 0, "aviso": 1, "info": 2}

# Falha de ferramenta → (nível, o que aconteceu, o que fazer). Texto para quem não programa.
FALHAS_DE_FERRAMENTA = {
    "integracao_indisponivel": (
        "erro",
        "A integração não respondeu",
        "Aguarde a integração voltar. Se continuar, avise quem cuida das ferramentas e integrações.",
    ),
    "erro_interno": (
        "erro",
        "Erro interno na ferramenta",
        "Avise quem cuida das ferramentas e integrações, dizendo o horário deste alerta.",
    ),
    "ferramenta_inativa": (
        "aviso",
        "O agente tentou usar uma ferramenta desativada",
        "Tire a ferramenta do agente ou peça para reativá-la.",
    ),
    "ferramenta_inexistente": (
        "aviso",
        "O agente pediu uma ferramenta que não existe",
        "Revise o roteiro do agente: ele deve usar só as ferramentas da lista dele.",
    ),
    "parametro_invalido": (
        "aviso",
        "O agente chamou a ferramenta com dados fora do formato",
        "Revise o roteiro do agente e diga quais dados ele deve pedir à pessoa.",
    ),
    "nao_encontrado": (
        "info",
        "A ferramenta não achou o que o agente procurou",
        "Costuma ser um código digitado errado. Se se repetir, confira o código que o agente usa.",
    ),
}
FALHA_DESCONHECIDA = (
    "aviso",
    "Falha na ferramenta",
    "Avise quem cuida das ferramentas e integrações, dizendo o horário deste alerta.",
)

# `Turno.motivo` de um turno que terminou em "limite" → (nível, o que aconteceu, etapa, o que fazer).
LIMITES_DO_TURNO = {
    "modelo_indisponivel": (
        "erro",
        "O modelo não respondeu",
        "Chamada ao modelo",
        "Costuma ser o servidor do modelo fora do ar. Tente de novo em alguns minutos; se continuar, avise o back-end.",
    ),
    "tempo": (
        "aviso",
        "O agente passou do tempo máximo de um turno",
        "Tempo do turno",
        "Peça menos coisas por vez ou simplifique o roteiro do agente.",
    ),
    "max_passos": (
        "aviso",
        "O agente chegou ao limite de passos sem terminar",
        "Limite de passos",
        "Peça menos coisas por vez ou simplifique o roteiro do agente.",
    ),
    "repeticao": (
        "aviso",
        "O agente repetiu o mesmo passo e foi interrompido",
        "Passo repetido",
        "Revise o roteiro do agente: diga o que ele deve fazer quando a ferramenta não trouxer o que precisa.",
    ),
}

# `Automacao.motivo_pausa` que a dona precisa saber → (nível, o que aconteceu, o que fazer).
PAUSAS_DE_AUTOMACAO = {
    "falhas_seguidas": (
        "erro",
        "foi pausada depois de falhas seguidas",
        "Abra a automação, veja a última execução e reative quando o problema estiver resolvido.",
    ),
    "sem_acesso": (
        "erro",
        "foi pausada porque você perdeu o acesso que ela usa",
        "Fale com seu gestor ou com quem cuida de acessos e, com o acesso de volta, reative a automação.",
    ),
    "perdida": (
        "aviso",
        "não rodou porque a plataforma estava fora do ar na hora marcada",
        "Rode agora ou marque outra data.",
    ),
}


# ---------------------------------------------------------------- escopo e período
@dataclass(frozen=True)
class Escopo:
    nome: str  # "pessoal", "area" ou "plataforma"
    rotulo: str
    usuario_id: str | None = None  # só no pessoal
    agentes_ids: tuple[str, ...] | None = None  # só na área


@dataclass(frozen=True)
class Periodo:
    primeiro_dia: date
    dias: int
    desde: datetime  # UTC, inclusive
    ate: datetime  # UTC, exclusivo


def escopo_do(sessao: Session, acesso: Acesso) -> Escopo:
    """O escopo da pessoa, decidido pelo perfil lido do banco (nunca por parâmetro do pedido)."""
    pessoa = acesso.pessoa
    if isinstance(pessoa, seg.GestorDeAcessos):
        raise seg.AcessoNegado
    if isinstance(pessoa, seg.AdminGlobal):
        return Escopo("plataforma", "Toda a plataforma")
    if isinstance(pessoa, seg.Supervisor):
        areas = [area.slug for area in pessoa.areas]
        ids = tuple(sessao.scalars(select(models.Agente.id).where(models.Agente.area.in_(areas))))
        return Escopo("area", "Agentes da sua área", agentes_ids=ids)
    return Escopo("pessoal", "Seu uso", usuario_id=acesso.conta.id)


def _meia_noite(dia: date) -> datetime:
    return datetime.combine(dia, time.min, BRASILIA).astimezone(UTC)


def periodo_de(dias: int, agora: datetime | None = None) -> Periodo:
    """De hoje (inclusive) até `dias - 1` dias atrás, em dias de Brasília."""
    hoje = em_brasilia(agora or datetime.now(UTC)).date()
    primeiro = hoje - timedelta(days=dias - 1)
    return Periodo(primeiro, dias, _meia_noite(primeiro), _meia_noite(hoje + timedelta(days=1)))


def _dia(momento: datetime) -> date:
    return em_brasilia(momento).date()


def _valor(numero: float) -> float:
    return round(numero, CASAS_DO_VALOR)


# ---------------------------------------------------------------- limite e gasto do mês
def limite_do_mes(pessoa: seg.Usuario) -> float | None:
    """Limite de gasto do mês da pessoa, ou None se o perfil não tem. É só aviso: nada é bloqueado."""
    if isinstance(pessoa, seg.Supervisor):
        limite = configuracao.limite_gasto_supervisor
    elif isinstance(pessoa, seg.Colaborador):
        limite = configuracao.limite_gasto_colaborador
    else:
        return None
    return limite or None  # 0 desliga o limite do perfil


def gasto_do_mes(sessao: Session, acesso: Acesso, agora: datetime | None = None) -> float:
    """Soma do custo simulado das chamadas da pessoa no mês corrente (de Brasília), em qualquer agente."""
    primeiro_dia = em_brasilia(agora or datetime.now(UTC)).date().replace(day=1)
    total = sessao.scalar(
        select(func.coalesce(func.sum(models.UsoModelo.custo_simulado), 0.0)).where(
            models.UsoModelo.usuario_id == acesso.conta.id,
            models.UsoModelo.momento >= _meia_noite(primeiro_dia),
        )
    )
    return float(total or 0.0)


def uso_do_mes(sessao: Session, acesso: Acesso, agora: datetime | None = None) -> dict | None:
    """O `uso_mes` de `GET /me` (§4.1). None para quem não tem limite: o front esconde o medidor."""
    limite = limite_do_mes(acesso.pessoa)
    if limite is None:
        return None
    return {"gasto": _valor(gasto_do_mes(sessao, acesso, agora)), "limite": limite}


# ---------------------------------------------------------------- leitura do que já foi gravado
@dataclass(frozen=True)
class Chamada:
    """Uma chamada ao modelo (uma linha de `uso_modelo`)."""

    dia: date
    agente_id: str | None
    tokens_entrada: int
    tokens_saida: int
    latencia_ms: int
    custo: float


@dataclass(frozen=True)
class Execucao:
    """Uma resposta do agente (uma linha de `mensagens` com autor "agente")."""

    dia: date
    agente_id: str
    erro: bool


@dataclass
class Totais:
    execucoes: int = 0
    erros: int = 0
    chamadas: int = 0
    tokens_entrada: int = 0
    tokens_saida: int = 0
    latencia_ms: int = 0
    custo: float = 0.0

    @property
    def tokens(self) -> int:
        return self.tokens_entrada + self.tokens_saida

    @property
    def taxa_de_erro(self) -> float:
        return self.erros / self.execucoes if self.execucoes else 0.0

    @property
    def latencia_media_ms(self) -> int:
        """Média por chamada ao modelo."""
        return round(self.latencia_ms / self.chamadas) if self.chamadas else 0

    def somar_chamada(self, chamada: Chamada) -> None:
        self.chamadas += 1
        self.tokens_entrada += chamada.tokens_entrada
        self.tokens_saida += chamada.tokens_saida
        self.latencia_ms += chamada.latencia_ms
        self.custo += chamada.custo

    def somar_execucao(self, execucao: Execucao) -> None:
        self.execucoes += 1
        self.erros += int(execucao.erro)


def _chamadas(sessao: Session, escopo: Escopo, periodo: Periodo) -> list[Chamada]:
    consulta = (
        select(
            models.UsoModelo.momento,
            models.Conversa.agente_id,
            models.UsoModelo.tokens_entrada,
            models.UsoModelo.tokens_saida,
            models.UsoModelo.latencia_ms,
            models.UsoModelo.custo_simulado,
        )
        .select_from(models.UsoModelo)
        .outerjoin(models.Conversa, models.Conversa.id == models.UsoModelo.conversa_id)
        .where(models.UsoModelo.momento >= periodo.desde, models.UsoModelo.momento < periodo.ate)
    )
    if escopo.usuario_id is not None:
        consulta = consulta.where(models.UsoModelo.usuario_id == escopo.usuario_id)
    elif escopo.agentes_ids is not None:
        consulta = consulta.where(models.Conversa.agente_id.in_(escopo.agentes_ids))
    return [
        Chamada(_dia(momento), agente_id, entrada, saida, latencia, custo)
        for momento, agente_id, entrada, saida, latencia, custo in sessao.execute(consulta)
    ]


def _execucoes_com_falha(sessao: Session, periodo: Periodo) -> set[str]:
    """Os `execucao_id` em que alguma ferramenta falhou. Permissão negada não é falha."""
    consulta = select(models.ExecucaoFerramenta.execucao_id).where(
        models.ExecucaoFerramenta.momento >= periodo.desde - MARGEM_DO_REGISTRO,
        models.ExecucaoFerramenta.momento < periodo.ate + MARGEM_DO_REGISTRO,
        models.ExecucaoFerramenta.execucao_id.is_not(None),
        models.ExecucaoFerramenta.tipo_erro.is_not(None),
        models.ExecucaoFerramenta.tipo_erro != ERRO_QUE_NAO_E_FALHA,
    )
    return set(sessao.scalars(consulta.distinct()))


def _execucoes(sessao: Session, escopo: Escopo, periodo: Periodo) -> list[Execucao]:
    """Uma execução conta como erro se alguma ferramenta falhou ou se o modelo não respondeu."""
    consulta = (
        select(
            models.Mensagem.execucao_id,
            models.Mensagem.criada_em,
            models.Mensagem.tipo,
            models.Mensagem.motivo,
            models.Conversa.agente_id,
        )
        .select_from(models.Mensagem)
        .join(models.Conversa, models.Conversa.id == models.Mensagem.conversa_id)
        .where(
            models.Mensagem.autor == "agente",
            models.Mensagem.criada_em >= periodo.desde,
            models.Mensagem.criada_em < periodo.ate,
        )
    )
    if escopo.usuario_id is not None:
        consulta = consulta.where(models.Conversa.usuario_id == escopo.usuario_id)
    elif escopo.agentes_ids is not None:
        consulta = consulta.where(models.Conversa.agente_id.in_(escopo.agentes_ids))
    com_falha = _execucoes_com_falha(sessao, periodo)
    return [
        Execucao(
            _dia(criada_em),
            agente_id,
            erro=execucao_id in com_falha or (tipo == "limite" and motivo == "modelo_indisponivel"),
        )
        for execucao_id, criada_em, tipo, motivo, agente_id in sessao.execute(consulta)
    ]


def _agrupar(chamadas: list[Chamada], execucoes: list[Execucao], chave: Callable) -> dict:
    """Totais por `chave(linha)`: o dia ou o agente. Linha sem chave (chamada sem conversa) fica de fora."""
    grupos: dict = defaultdict(Totais)
    for chamada in chamadas:
        if (grupo := chave(chamada)) is not None:
            grupos[grupo].somar_chamada(chamada)
    for execucao in execucoes:
        if (grupo := chave(execucao)) is not None:
            grupos[grupo].somar_execucao(execucao)
    return grupos


def _totais(chamadas: list[Chamada], execucoes: list[Execucao]) -> Totais:
    totais = Totais()
    for chamada in chamadas:
        totais.somar_chamada(chamada)
    for execucao in execucoes:
        totais.somar_execucao(execucao)
    return totais


# ---------------------------------------------------------------- as quatro leituras
def _em_reais(preco: float) -> str:
    return f"{preco:g}".replace(".", ",")


def aviso_do_custo() -> str:
    """O aviso de que o custo é uma aproximação, com o preço que a conta usa de verdade."""
    entrada = _em_reais(PRECO_ENTRADA_POR_MILHAO)
    saida = _em_reais(PRECO_SAIDA_POR_MILHAO)
    return (
        "Valores aproximados: o modelo roda em servidor próprio, então o custo é simulado "
        f"(R$ {entrada} por milhão de tokens de entrada e R$ {saida} por milhão de saída) "
        "a partir dos tokens que o servidor informa em cada chamada."
    )


def resumo(sessao: Session, acesso: Acesso, dias: int, agora: datetime | None = None) -> dict:
    escopo = escopo_do(sessao, acesso)
    periodo = periodo_de(dias, agora)
    totais = _totais(_chamadas(sessao, escopo, periodo), _execucoes(sessao, escopo, periodo))
    return {
        "escopo": escopo.nome,
        "rotulo_escopo": escopo.rotulo,
        "dias": dias,
        "gasto_mes": _valor(gasto_do_mes(sessao, acesso, agora)),
        "limite_mes": limite_do_mes(acesso.pessoa),
        "custo_periodo": _valor(totais.custo),
        "execucoes": totais.execucoes,
        "erros": totais.erros,
        "taxa_erro": _valor(totais.taxa_de_erro),
        "chamadas_modelo": totais.chamadas,
        "tokens_entrada": totais.tokens_entrada,
        "tokens_saida": totais.tokens_saida,
        "latencia_media_ms": totais.latencia_media_ms,
        "aviso_custo": aviso_do_custo(),
    }


def uso_diario(sessao: Session, acesso: Acesso, dias: int, agora: datetime | None = None) -> list[dict]:
    """Um item por dia do período, do mais antigo ao mais novo, com zeros nos dias sem uso."""
    escopo = escopo_do(sessao, acesso)
    periodo = periodo_de(dias, agora)
    por_dia = _agrupar(
        _chamadas(sessao, escopo, periodo), _execucoes(sessao, escopo, periodo), lambda linha: linha.dia
    )
    itens = []
    for indice in range(dias):
        dia = periodo.primeiro_dia + timedelta(days=indice)
        totais = por_dia.get(dia, Totais())
        itens.append(
            {
                "dia": dia.isoformat(),
                "custo": _valor(totais.custo),
                "execucoes": totais.execucoes,
                "erros": totais.erros,
                "tokens": totais.tokens,
            }
        )
    return itens


def _area_do_agente(slug: str | None) -> str | None:
    """O agente geral não tem área (slug vazio); slug que o `seguranca/` não conhece também fica sem."""
    try:
        return nome_da_area(seg.area_do_slug(slug)) if slug else None
    except ValueError:
        return None


def _agentes_da_lista(
    sessao: Session, acesso: Acesso, escopo: Escopo, ids: list[str]
) -> dict[str, models.Agente]:
    """Os agentes que a pessoa pode listar. No uso pessoal, todos que ela mesma usou; nos outros escopos, só os
    que ela pode VER (o uso de um agente privado de outra pessoa não vira linha)."""
    if escopo.nome == "pessoal":
        linhas = sessao.scalars(select(models.Agente).where(models.Agente.id.in_(ids)))
        return {linha.id: linha for linha in linhas}
    do_pedido = AgentesDoPedido(sessao, acesso, ids=ids)
    return {linha.id: linha for linha in do_pedido.linhas if do_pedido.pode(seg.Acao.VER, linha.id)}


def saude_do_agente(ativo: bool, taxa_de_erro: float) -> str:
    if not ativo:
        return "inativo"
    if taxa_de_erro > TAXA_DE_ERRO_CRITICA:
        return "critico"
    if taxa_de_erro > TAXA_DE_ERRO_ATENCAO:
        return "atencao"
    return "saudavel"


def por_agente(sessao: Session, acesso: Acesso, dias: int, agora: datetime | None = None) -> list[dict]:
    """Um item por agente com uso no período, do mais usado ao menos usado."""
    escopo = escopo_do(sessao, acesso)
    periodo = periodo_de(dias, agora)
    chamadas = _chamadas(sessao, escopo, periodo)
    execucoes = _execucoes(sessao, escopo, periodo)
    totais_por_agente = _agrupar(chamadas, execucoes, lambda linha: linha.agente_id)
    if not totais_por_agente:
        return []
    ultimo_uso: dict[str, date] = {}
    for linha in (*chamadas, *execucoes):
        if linha.agente_id is not None:
            ultimo_uso[linha.agente_id] = max(linha.dia, ultimo_uso.get(linha.agente_id, linha.dia))
    agentes = _agentes_da_lista(sessao, acesso, escopo, list(totais_por_agente))
    itens = []
    for agente_id, totais in totais_por_agente.items():
        linha = agentes.get(agente_id)
        if linha is None:
            continue
        itens.append(
            {
                "agente_id": agente_id,
                "nome": linha.nome,
                "area": _area_do_agente(linha.area),
                "ativo": linha.ativo,
                "execucoes": totais.execucoes,
                "taxa_sucesso": _valor(1 - totais.taxa_de_erro),
                "latencia_media_ms": totais.latencia_media_ms,
                "tokens": totais.tokens,
                "custo": _valor(totais.custo),
                "ultimo_uso": ultimo_uso[agente_id].isoformat(),
                "saude": saude_do_agente(linha.ativo, totais.taxa_de_erro),
            }
        )
    return sorted(itens, key=lambda item: (-item["execucoes"], -item["tokens"], item["nome"]))


# ---------------------------------------------------------------- alertas
Alerta = tuple[dict, datetime]  # o item do contrato e o instante, para ordenar


def _agentes_do_alerta(sessao: Session, acesso: Acesso) -> dict[str, models.Agente]:
    """Os agentes cujos alertas a pessoa recebe: os que ela criou; para o Supervisor, também os da área que ela pode
    ver; para o AdminGlobal, todos os que ele pode ver (nunca um privado de outra pessoa)."""
    pessoa = acesso.pessoa
    if isinstance(pessoa, seg.AdminGlobal | seg.Supervisor):
        do_pedido = AgentesDoPedido(sessao, acesso)
        areas = {area.slug for area in pessoa.areas} if isinstance(pessoa, seg.Supervisor) else None
        return {
            linha.id: linha
            for linha in do_pedido.linhas
            if do_pedido.pode(seg.Acao.VER, linha.id)
            and (areas is None or linha.area in areas or linha.dono_id == pessoa.id)
        }
    linhas = sessao.scalars(select(models.Agente).where(models.Agente.dono_id == acesso.conta.id))
    return {linha.id: linha for linha in linhas}


def _alertas_de_ferramenta(sessao: Session, agentes: dict[str, models.Agente], desde: datetime) -> list[Alerta]:
    """Falhas repetidas da mesma ferramenta no mesmo agente viram um alerta só, com `ocorrencias`."""
    consulta = select(
        models.ExecucaoFerramenta.agente_id,
        models.ExecucaoFerramenta.ferramenta,
        models.ExecucaoFerramenta.tipo_erro,
        models.ExecucaoFerramenta.passo,
        models.ExecucaoFerramenta.momento,
        models.ExecucaoFerramenta.integracoes,
    ).where(
        models.ExecucaoFerramenta.momento >= desde,
        models.ExecucaoFerramenta.tipo_erro.is_not(None),
        models.ExecucaoFerramenta.tipo_erro != ERRO_QUE_NAO_E_FALHA,
        models.ExecucaoFerramenta.agente_id.in_(list(agentes)),
    )
    grupos: dict[tuple, dict] = {}
    for agente_id, ferramenta, tipo_erro, passo, momento, integracoes in sessao.execute(consulta):
        grupo = grupos.setdefault(
            (agente_id, ferramenta, tipo_erro), {"ocorrencias": 0, "momento": None, "passo": None, "integracoes": []}
        )
        grupo["ocorrencias"] += 1
        if grupo["momento"] is None or em_utc(momento) > grupo["momento"]:
            grupo.update(momento=em_utc(momento), passo=passo, integracoes=list(integracoes or ()))
    alertas = []
    for (agente_id, ferramenta, tipo_erro), grupo in grupos.items():
        nivel, o_que_houve, o_que_fazer = FALHAS_DE_FERRAMENTA.get(tipo_erro, FALHA_DESCONHECIDA)
        onde = f"{', '.join(grupo['integracoes'])} · {ferramenta}" if grupo["integracoes"] else ferramenta
        passo = grupo["passo"]
        alertas.append(
            (
                {
                    "id": f"al-{agente_id}-{ferramenta}-{tipo_erro}",
                    "nivel": nivel,
                    "agente": {"id": agente_id, "nome": agentes[agente_id].nome},
                    "falha": f"{o_que_houve} ({onde})",
                    "etapa": f"Passo {passo}: USAR {ferramenta}" if passo else f"USAR {ferramenta}",
                    "quando": iso(grupo["momento"]),
                    "ocorrencias": grupo["ocorrencias"],
                    "o_que_fazer": o_que_fazer,
                },
                grupo["momento"],
            )
        )
    return alertas


def _alertas_do_modelo(sessao: Session, agentes: dict[str, models.Agente], desde: datetime) -> list[Alerta]:
    """Turnos que terminaram em "limite": o modelo não respondeu, passou do tempo, dos passos ou repetiu um passo."""
    consulta = (
        select(
            models.Conversa.agente_id,
            models.Mensagem.motivo,
            func.count(),
            func.max(models.Mensagem.criada_em),
        )
        .select_from(models.Mensagem)
        .join(models.Conversa, models.Conversa.id == models.Mensagem.conversa_id)
        .where(
            models.Mensagem.autor == "agente",
            models.Mensagem.tipo == "limite",
            models.Mensagem.criada_em >= desde,
            models.Conversa.agente_id.in_(list(agentes)),
        )
        .group_by(models.Conversa.agente_id, models.Mensagem.motivo)
    )
    alertas = []
    for agente_id, motivo, ocorrencias, ultima in sessao.execute(consulta):
        if motivo not in LIMITES_DO_TURNO:
            continue
        nivel, o_que_houve, etapa, o_que_fazer = LIMITES_DO_TURNO[motivo]
        momento = em_utc(ultima)
        alertas.append(
            (
                {
                    "id": f"al-{agente_id}-{motivo}",
                    "nivel": nivel,
                    "agente": {"id": agente_id, "nome": agentes[agente_id].nome},
                    "falha": o_que_houve,
                    "etapa": etapa,
                    "quando": iso(momento),
                    "ocorrencias": ocorrencias,
                    "o_que_fazer": o_que_fazer,
                },
                momento,
            )
        )
    return alertas


def _alertas_de_automacao(sessao: Session, acesso: Acesso) -> list[Alerta]:
    """Automação da própria pessoa pausada por falha, por perda de acesso ou por agenda perdida (alerta da conta)."""
    consulta = select(models.Automacao).where(
        models.Automacao.dono_id == acesso.conta.id,
        models.Automacao.ativa.is_(False),
        models.Automacao.motivo_pausa.in_(list(PAUSAS_DE_AUTOMACAO)),
    )
    alertas = []
    for automacao in sessao.scalars(consulta):
        nivel, o_que_houve, o_que_fazer = PAUSAS_DE_AUTOMACAO[automacao.motivo_pausa]
        momento = em_utc(automacao.atualizada_em)
        alertas.append(
            (
                {
                    "id": f"al-automacao-{automacao.id}",
                    "nivel": nivel,
                    "agente": None,
                    "falha": f'A automação "{automacao.nome}" {o_que_houve}',
                    "etapa": "Automação",
                    "quando": iso(momento),
                    "ocorrencias": max(automacao.falhas_seguidas, 1),
                    "o_que_fazer": o_que_fazer,
                },
                momento,
            )
        )
    return alertas


def _alerta_de_limite(gasto: float, limite: float | None, agora: datetime) -> list[Alerta]:
    """Aviso em 80% do limite do mês e erro em 100%. Nesta versão é só aviso: nada é bloqueado."""
    if not limite or gasto / limite < AVISO_DO_LIMITE:
        return []
    fracao = gasto / limite
    o_que_fazer = "Acompanhe o gasto até o fim do mês. Nesta versão o limite é só um aviso: nada é bloqueado."
    if fracao >= 1:
        o_que_fazer += " Se precisar de mais, fale com o seu gestor."
    item = {
        "id": "al-limite",
        "nivel": "erro" if fracao >= 1 else "aviso",
        "agente": None,
        "falha": f"Gasto do mês em {round(fracao * 100)}% do seu limite",
        "etapa": "Limite de gasto",
        "quando": iso(agora),
        "ocorrencias": 1,
        "o_que_fazer": o_que_fazer,
    }
    return [(item, agora)]


def alertas(sessao: Session, acesso: Acesso, agora: datetime | None = None) -> list[dict]:
    """Alertas ativos (últimas 24 horas, ou o estado atual para pausa e limite), do mais grave e recente ao menos."""
    escopo_do(sessao, acesso)  # GestorDeAcessos não acompanha uso: 403 também aqui
    agora = em_utc(agora) if agora else datetime.now(UTC)
    desde = agora - JANELA_DOS_ALERTAS
    agentes = _agentes_do_alerta(sessao, acesso)
    encontrados: list[Alerta] = []
    if agentes:
        encontrados += _alertas_de_ferramenta(sessao, agentes, desde)
        encontrados += _alertas_do_modelo(sessao, agentes, desde)
    encontrados += _alertas_de_automacao(sessao, acesso)
    encontrados += _alerta_de_limite(gasto_do_mes(sessao, acesso, agora), limite_do_mes(acesso.pessoa), agora)
    encontrados.sort(key=lambda par: (GRAVIDADE[par[0]["nivel"]], -par[1].timestamp()))
    return [item for item, _ in encontrados[:MAXIMO_DE_ALERTAS]]
