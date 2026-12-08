"""Os agentes de um pedido (ou de uma execução de automação): lidos do banco e carregados numa `Plataforma` nova."""

from fastapi import HTTPException, status
from seguranca import permissoes as seg
from seguranca.permissoes import AcessoNegado
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.orquestrador import configuracao_do_agente
from app.permissoes import Acesso, plataforma_do_pedido

MENSAGEM_NAO_ENCONTRADO = "Agente não encontrado."
MENSAGEM_DESATIVADO = "Este agente foi desativado e só pode ser consultado."
NOME_DA_PLATAFORMA = "Plataforma"


class AgentesDoPedido:
    """Agentes lidos do banco e carregados numa `Plataforma` nova, para este pedido só."""

    def __init__(self, sessao: Session, acesso: Acesso, ids: list[str] | None = None):
        consulta = select(models.Agente)
        if ids is not None:
            consulta = consulta.where(models.Agente.id.in_(ids))
        self.sessao = sessao
        self.acesso = acesso
        self.linhas = list(sessao.scalars(consulta))
        convidados: dict[str, set[str]] = {}
        if self.linhas:
            for convite in sessao.scalars(
                select(models.AgenteConvidado).where(
                    models.AgenteConvidado.agente_id.in_([linha.id for linha in self.linhas])
                )
            ):
                convidados.setdefault(convite.agente_id, set()).add(convite.usuario_id)
        self.plataforma, self.agentes = plataforma_do_pedido(acesso, self.linhas, convidados)
        self._por_id = {linha.id: linha for linha in self.linhas}

    def pode(self, acao: seg.Acao, agente_id: str) -> bool:
        agente = self.agentes.get(agente_id)
        return agente is not None and self.acesso.pessoa.pode(acao, agente)

    def linha_visivel(self, agente_id: str) -> models.Agente:
        """A linha do agente, ou 404 se ele não existe ou a pessoa não pode VER."""
        if not self.pode(seg.Acao.VER, agente_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail=MENSAGEM_NAO_ENCONTRADO)
        return self._por_id[agente_id]

    def exigir_execucao(self, linha: models.Agente, execucao_id: str | None = None) -> None:
        """Primeira checagem, registrada pela Plataforma. Agente desativado tem mensagem própria."""
        try:
            self.plataforma.autorizar(self.acesso.pessoa, seg.Acao.EXECUTAR, self.agentes[linha.id], execucao_id)
        except AcessoNegado:
            if not linha.ativo:
                raise HTTPException(status.HTTP_403_FORBIDDEN, detail=MENSAGEM_DESATIVADO) from None
            raise

    def nome_do_dono(self, dono_id: str) -> str:
        if dono_id == seg.DONO_PLATAFORMA:
            return NOME_DA_PLATAFORMA
        dono = self.sessao.get(models.Usuario, dono_id)
        return dono.nome if dono else dono_id

    def ferramentas(self, linha: models.Agente) -> list[str]:
        return list(configuracao_do_agente(self.agentes[linha.id], linha.ferramentas or ())[0])
