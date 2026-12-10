"""Tabelas da plataforma. Os dados sintéticos (lojistas, funcionários) moram no banco do mock."""

from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

# JSONB no Postgres; JSON simples no SQLite dos testes.
Json = JSON().with_variant(JSONB(), "postgresql")


def agora() -> datetime:
    return datetime.now(UTC)


class Usuario(Base):
    """Quem entra na plataforma.

    Cargo, carteiras e situação NÃO ficam aqui: vêm do diretório do mock a cada pedido
    (`id_funcionario`), para não haver duas fontes. `id_funcionario` vazio só para perfis sem
    funcionário no mock (hoje, o GestorDeAcessos), que nunca usam ferramentas.
    """

    __tablename__ = "usuarios"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # o `sub` do token
    id_funcionario: Mapped[str | None] = mapped_column(String(32), unique=True)
    nome: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)  # sempre minúsculo
    senha_hash: Mapped[str] = mapped_column(String(100))
    # Nome da classe de `seguranca/` (AdminGlobal, Supervisor, Colaborador, Auditor, GestorDeAcessos).
    perfil: Mapped[str] = mapped_column(String(32))
    # Slug da área (`atendimento`/`financeiro`) só para quem não está no diretório do mock; para os
    # demais a área vem do cargo.
    area: Mapped[str | None] = mapped_column(String(32))
    areas_extras: Mapped[list] = mapped_column(Json, default=list)  # slugs, só do Supervisor
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Agente(Base):
    """Um agente da plataforma. As ferramentas ficam no código (D10); aqui só os nomes."""

    __tablename__ = "agentes"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # letras, dígitos, "_" e "-"
    nome: Mapped[str] = mapped_column(String(120))
    objetivo: Mapped[str] = mapped_column(Text, default="")
    area: Mapped[str | None] = mapped_column(String(32))  # slug; vazio só no agente geral
    # Id de `usuarios`, ou "plataforma" no agente geral (seguranca.DONO_PLATAFORMA).
    dono_id: Mapped[str] = mapped_column(String(32), index=True)
    visibilidade: Mapped[str] = mapped_column(String(16), default="privado")
    ferramentas: Mapped[list] = mapped_column(Json, default=list)
    # O roteiro de trabalho que quem criou escreveu, em linguagem comum. Vazio nos agentes da demo e nos antigos: o
    # prompt é então só o da plataforma. Nunca dá permissão: quem libera ferramenta e lojista é o catálogo.
    instrucoes: Mapped[str] = mapped_column(Text, default="")
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class AgenteHistorico(Base):
    """Uma linha por versão do agente (criação e cada edição), para ver o que mudou e quem mudou."""

    __tablename__ = "agente_historico"
    __table_args__ = (UniqueConstraint("agente_id", "versao"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    agente_id: Mapped[str] = mapped_column(ForeignKey("agentes.id"), index=True)
    versao: Mapped[int] = mapped_column(Integer)
    autor_id: Mapped[str] = mapped_column(String(32))
    motivo: Mapped[str] = mapped_column(String(16))  # "criacao" ou "edicao"
    nome: Mapped[str] = mapped_column(String(120))
    objetivo: Mapped[str] = mapped_column(Text, default="")
    instrucoes: Mapped[str] = mapped_column(Text, default="")
    ferramentas: Mapped[list] = mapped_column(Json, default=list)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Rascunho(Base):
    """O agente em criação (frontend/CONTRATO_API.md, §6.4). É de quem o abriu: os outros recebem 404.

    A `ficha` guarda só nomes e textos; objetos de ferramenta, risco e custo são calculados a cada leitura, com o
    catálogo e as permissões da pessoa naquele momento.
    """

    __tablename__ = "rascunhos"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # "rs_" + hex
    dono_id: Mapped[str] = mapped_column(ForeignKey("usuarios.id"), index=True)
    etapa: Mapped[str] = mapped_column(String(12), default="proposta")  # "proposta" ou "aprovado"
    descricao: Mapped[str] = mapped_column(Text)
    perguntas: Mapped[list] = mapped_column(Json, default=list)
    respostas: Mapped[dict] = mapped_column(Json, default=dict)
    conversa: Mapped[list] = mapped_column(Json, default=list)  # os ajustes em conversa: {"autor": "pessoa" | "plataforma", "texto": ...}
    ficha: Mapped[dict] = mapped_column(Json)
    mensagem: Mapped[str | None] = mapped_column(Text)
    testado: Mapped[bool] = mapped_column(Boolean, default=False)
    agente_id: Mapped[str | None] = mapped_column(String(64))  # preenchido quando vira agente (ou quando a edição é salva)
    # Rascunho de edição: o agente que ele vai atualizar e a versão dele quando a edição abriu. Vazios na criação.
    agente_origem_id: Mapped[str | None] = mapped_column(String(64))
    agente_versao_base: Mapped[int | None] = mapped_column(Integer)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class AgenteConvidado(Base):
    __tablename__ = "agente_convidados"

    agente_id: Mapped[str] = mapped_column(ForeignKey("agentes.id"), primary_key=True)
    usuario_id: Mapped[str] = mapped_column(ForeignKey("usuarios.id"), primary_key=True)


class Conversa(Base):
    """Uma conversa de uma pessoa com um agente. Só a dona vê (os outros recebem 404)."""

    __tablename__ = "conversas"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    usuario_id: Mapped[str] = mapped_column(ForeignKey("usuarios.id"), index=True)
    agente_id: Mapped[str] = mapped_column(ForeignKey("agentes.id"))
    titulo: Mapped[str | None] = mapped_column(String(60))
    # "chat" ou "automacao" (execução de uma automação). `automacao_id` fica vazio no chat e quando a automação é apagada.
    origem: Mapped[str] = mapped_column(String(10), default="chat")
    automacao_id: Mapped[str | None] = mapped_column(String(40), index=True)
    # `Turno.estado` do último turno que terminou em "pergunta" (ponto 8 do CLAUDE.md). Fica só no
    # servidor: o cliente nunca manda estado.
    estado: Mapped[dict | None] = mapped_column(Json)
    criada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)


class Mensagem(Base):
    __tablename__ = "mensagens"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    conversa_id: Mapped[str] = mapped_column(ForeignKey("conversas.id"), index=True)
    ordem: Mapped[int] = mapped_column(Integer)  # posição na conversa (desempata horários iguais)
    autor: Mapped[str] = mapped_column(String(10))  # "usuario" ou "agente"
    texto: Mapped[str] = mapped_column(Text)
    # Só do agente: "final", "pergunta" ou "limite" (Turno.tipo); "motivo" no limite.
    tipo: Mapped[str | None] = mapped_column(String(16))
    motivo: Mapped[str | None] = mapped_column(String(32))
    trajetoria: Mapped[list | None] = mapped_column(Json)  # o rastro (ação e nome, sem argumentos)
    uso: Mapped[dict | None] = mapped_column(Json)  # chamadas, tokens, latência e custo do turno
    execucao_id: Mapped[str | None] = mapped_column(String(64))  # liga ao registro das ferramentas
    # Prévia de escrita esperando a pessoa (`Confirmacao`, §4.9): só os campos mascarados que a interface
    # mostra. Os argumentos reais ficam na fila de `ferramentas/confirmacoes.py`, nunca aqui.
    confirmacao: Mapped[dict | None] = mapped_column(Json)
    # Só na resposta à confirmação de `criar_automacao`: a automação criada. Some quando ela é apagada.
    automacao_id: Mapped[str | None] = mapped_column(String(40), index=True)
    criada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Auditoria(Base):
    __tablename__ = "auditoria"

    id: Mapped[int] = mapped_column(primary_key=True)
    quando: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    id_usuario: Mapped[str] = mapped_column(Text, index=True)
    acao: Mapped[str] = mapped_column(Text)
    alvo: Mapped[str] = mapped_column(Text)
    permitido: Mapped[bool] = mapped_column(Boolean)
    execucao_id: Mapped[str | None] = mapped_column(String(64), index=True)


class ExecucaoFerramenta(Base):
    __tablename__ = "execucoes_ferramenta"

    id: Mapped[int] = mapped_column(primary_key=True)
    momento: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    execucao_id: Mapped[str | None] = mapped_column(Text, index=True)
    passo: Mapped[int | None] = mapped_column(Integer)
    agente_id: Mapped[str | None] = mapped_column(Text)
    ferramenta: Mapped[str] = mapped_column(Text)
    id_usuario: Mapped[str | None] = mapped_column(Text, index=True)
    integracoes: Mapped[list] = mapped_column(Json)
    acesso: Mapped[str | None] = mapped_column(Text)
    categorias_dados: Mapped[list] = mapped_column(Json)
    status: Mapped[str] = mapped_column(Text)
    tipo_erro: Mapped[str | None] = mapped_column(Text)
    camada_bloqueio: Mapped[str | None] = mapped_column(Text)
    duracao_ms: Mapped[int] = mapped_column(Integer)
    referencia_externa: Mapped[str | None] = mapped_column(Text)


class UsoModelo(Base):
    __tablename__ = "uso_modelo"

    id: Mapped[int] = mapped_column(primary_key=True)
    momento: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
    usuario_id: Mapped[str] = mapped_column(String(32), index=True)
    conversa_id: Mapped[str] = mapped_column(String(40), index=True)
    execucao_id: Mapped[str] = mapped_column(String(64), index=True)
    modelo: Mapped[str] = mapped_column(Text)
    tokens_entrada: Mapped[int] = mapped_column(Integer)
    tokens_saida: Mapped[int] = mapped_column(Integer)
    latencia_ms: Mapped[int] = mapped_column(Integer)
    custo_simulado: Mapped[float] = mapped_column(Float)


class Automacao(Base):
    """Um agente que roda sozinho numa agenda, em nome do dono e com as permissões que ele tem na hora da execução."""

    __tablename__ = "automacoes"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # "au_" + hex
    dono_id: Mapped[str] = mapped_column(ForeignKey("usuarios.id"), index=True)
    agente_id: Mapped[str] = mapped_column(ForeignKey("agentes.id"))
    nome: Mapped[str] = mapped_column(String(80))
    instrucao: Mapped[str] = mapped_column(Text)  # vai ao agente como a pergunta do turno; sem dado pessoal
    frequencia: Mapped[str] = mapped_column(String(16))  # diaria, dias_uteis, semanal ou uma_vez
    dias_semana: Mapped[list] = mapped_column(Json, default=list)  # 0 = segunda ... 6 = domingo; só na semanal
    hora: Mapped[str] = mapped_column(String(5))  # "HH:MM", horário de Brasília
    data_unica: Mapped[date | None] = mapped_column(Date)  # o dia (Brasília) da agenda uma_vez; vazio nas outras
    criada_por: Mapped[str] = mapped_column(String(8), default="tela")  # tela ou chat (a ferramenta criar_automacao)
    # Para onde a automação envia e se o envio sai sozinho: {sozinho, liberar_texto_de_terceiros, destinos: [{ferramenta,
    # destino}]}, até 10 destinos, também mais de um por forma de envio (e-mail digitado, canal do Slack, chat do Telegram). Vazio: tudo vira prévia.
    envio: Mapped[dict | None] = mapped_column(Json, default=None)
    ativa: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    # manual, falhas_seguidas, sem_acesso; na agenda uma_vez também concluida (já rodou) ou perdida (a API estava fora)
    motivo_pausa: Mapped[str | None] = mapped_column(String(20))
    falhas_seguidas: Mapped[int] = mapped_column(Integer, default=0)
    proxima_execucao: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)  # UTC
    criada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class AutomacaoExecucao(Base):
    """Uma execução de automação (pela agenda ou por "rodar agora"). Liga a automação à conversa que ela gerou."""

    __tablename__ = "automacao_execucoes"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # "ae_" + hex
    automacao_id: Mapped[str] = mapped_column(ForeignKey("automacoes.id"), index=True)
    execucao_id: Mapped[str] = mapped_column(String(64), index=True)  # o mesmo do evento, do registro e do uso do modelo
    conversa_id: Mapped[str | None] = mapped_column(String(40), index=True)
    origem: Mapped[str] = mapped_column(String(10))  # agenda ou manual
    # rodando, concluida, sem_novidades, aguardando_voce, falhou ou negada
    situacao: Mapped[str] = mapped_column(String(20), index=True)
    motivo: Mapped[str | None] = mapped_column(String(32))  # Turno.motivo, reinicio, sem_acesso, erro_interno...
    inicio: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    fim: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ConfirmacaoPendente(Base):
    """Prévia de automação esperando a pessoa (`ferramentas/confirmacoes.py`). O pedido inteiro vai cifrado em
    `dados_cifrados`: tem o conteúdo da ação, que é dado de lojista. A linha sai quando a prévia é decidida ou descartada."""

    __tablename__ = "confirmacoes_pendentes"

    id: Mapped[str] = mapped_column(String(20), primary_key=True)  # o `confirmacao_id`
    id_usuario: Mapped[str] = mapped_column(String(32), index=True)
    execucao_id: Mapped[str | None] = mapped_column(String(64), index=True)
    dados_cifrados: Mapped[str] = mapped_column(Text)
    criada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class CredencialExterna(Base):
    """A conta externa que uma pessoa ligou em Conectores (um provedor por linha, com a soma dos escopos).

    `segredos` é um bloco cifrado com Fernet (`app/credenciais_banco.py`): token de acesso e de renovação, a conta
    exibida e os dados da integração (cloudid, chat, SMTP). Fora dele só o que não é segredo."""

    __tablename__ = "credenciais_externas"
    __table_args__ = (UniqueConstraint("id_usuario", "servico", name="uq_credencial_pessoa_servico"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    id_usuario: Mapped[str] = mapped_column(String(32), index=True)
    servico: Mapped[str] = mapped_column(String(40))
    escopos: Mapped[list] = mapped_column(Json, default=list)
    expira_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # vazio: o token não vence
    segredos: Mapped[str] = mapped_column(Text)
    criada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class PedidoOAuth(Base):
    """Uma autorização em andamento (o `state` do OAuth ou o código de vínculo do Telegram). Vale 10 minutos.

    Guarda só o resumo (SHA-256) do `state`: quem lê o banco não consegue usar um pedido em aberto."""

    __tablename__ = "pedidos_oauth"

    estado_resumo: Mapped[str] = mapped_column(String(64), primary_key=True)
    id_usuario: Mapped[str] = mapped_column(String(32), index=True)
    servico: Mapped[str] = mapped_column(String(40))
    escopos: Mapped[list] = mapped_column(Json, default=list)
    verificador: Mapped[str] = mapped_column(Text)  # cifrado (Fernet); vazio quando o serviço não usa PKCE
    conta: Mapped[str] = mapped_column(String(40), default="")
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
    expira_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class LinkDeAcesso(Base):
    """Um link de login enviado por e-mail (magic link). Vale `LINK_DE_ACESSO_MINUTOS` e uma vez só.

    Guarda só o resumo (SHA-256) do token: quem lê o banco não consegue entrar com um link em aberto. Usar o link
    apaga a linha (e os outros links da mesma pessoa)."""

    __tablename__ = "links_de_acesso"

    resumo: Mapped[str] = mapped_column(String(64), primary_key=True)
    id_usuario: Mapped[str] = mapped_column(String(32), index=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    expira_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class PreferenciaDeEnvio(Base):
    """Por onde a pessoa quer que o `enviar_email` envie (`plataforma`, `smtp_proprio`, `gmail` ou `outlook`)."""

    __tablename__ = "preferencias_de_envio"

    id_usuario: Mapped[str] = mapped_column(String(32), primary_key=True)
    rota: Mapped[str] = mapped_column(String(20))
    atualizada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)
