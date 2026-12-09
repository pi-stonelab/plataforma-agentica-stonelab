"""O agendador das automações: de tempos em tempos olha as que venceram e entrega cada uma a um pool de threads.

Roda dentro do processo da API, que precisa ser um só (a reserva abaixo protege de duas instâncias no mesmo banco,
mas nada aqui divide o trabalho entre elas). O semáforo do `LLMClient` continua limitando as chamadas ao modelo.
"""

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import agenda, automacoes, models
from app.datas import em_utc

logger = logging.getLogger(__name__)

TRABALHADORES = 2


class Agendador:
    """`iniciar` e `parar` ligam e desligam a repetição; `rodar_uma_vez` é um ciclo só (os testes chamam este, sem thread).

    `executar(automacao_id, execucao_linha_id)` roda uma rodada. `pool` troca o `ThreadPoolExecutor`: os testes passam um
    que executa na hora."""

    def __init__(
        self,
        fabrica_de_sessao: Callable[[], Session],
        executar: Callable[[str, str], None],
        relogio: Callable[[], datetime] | None = None,
        intervalo: float = 30.0,
        pool=None,
    ):
        self._fabrica_de_sessao = fabrica_de_sessao
        self._executar = executar
        self._relogio = relogio or (lambda: datetime.now(UTC))
        self._intervalo = intervalo
        self._pool = pool or ThreadPoolExecutor(max_workers=TRABALHADORES, thread_name_prefix="automacao")
        self._parar = threading.Event()
        self._fio: threading.Thread | None = None

    def iniciar(self) -> None:
        if self._fio is not None:
            return
        self._parar.clear()
        self._fio = threading.Thread(target=self._repetir, name="agendador", daemon=True)
        self._fio.start()

    def parar(self) -> None:
        """Para a repetição e não aceita rodada nova. Uma rodada em andamento termina (ou fica "rodando" até a próxima
        subida, que a marca como interrompida)."""
        self._parar.set()
        if self._fio is not None:
            self._fio.join(timeout=5)
            self._fio = None
        self._pool.shutdown(wait=False, cancel_futures=True)

    def encerrar_interrompidas(self) -> int:
        """Na subida: rodadas que ficaram "rodando" de uma API que caiu viram `falhou` com `motivo = "reinicio"`."""
        with self._fabrica_de_sessao() as sessao:
            return automacoes.encerrar_execucoes_interrompidas(sessao)

    def entregar(self, automacao_id: str, execucao_linha_id: str) -> None:
        self._pool.submit(self._executar, automacao_id, execucao_linha_id)

    def rodar_uma_vez(self) -> int:
        """Reserva e entrega as automações ativas que venceram. Devolve quantas.

        A reserva é uma atualização condicional da `proxima_execucao`: se outra instância já pegou, nenhuma linha muda
        e esta pula a automação. A nova data parte de agora, então rodada perdida (API fora do ar) não é recuperada.
        A execução única é diferente: roda mesmo atrasada, até `automacoes.ATRASO_QUE_AINDA_RODA`; passando disso, ela
        é encerrada como perdida e não roda. De um jeito ou de outro, a reserva a encerra e ela não repete."""
        agora = self._relogio()
        reservadas = []
        with self._fabrica_de_sessao() as sessao:
            vencidas = list(
                sessao.scalars(
                    select(models.Automacao).where(
                        models.Automacao.ativa.is_(True), models.Automacao.proxima_execucao <= agora
                    )
                )
            )
            for automacao in vencidas:
                try:
                    reserva = self._reservar(sessao, automacao, agora)
                except Exception as erro:  # noqa: BLE001
                    sessao.rollback()
                    logger.error("automacao=%s não reservada: tipo=%s", automacao.id, type(erro).__name__)
                    continue
                if reserva is not None:
                    reservadas.append((automacao.id, reserva))
        for automacao_id, execucao_linha_id in reservadas:
            self.entregar(automacao_id, execucao_linha_id)
        return len(reservadas)

    def _reservar(self, sessao: Session, automacao: models.Automacao, agora: datetime) -> str | None:
        """O id da linha da execução, ou None se outra instância reservou antes (ou se a execução única estava velha
        demais e foi encerrada como perdida)."""
        unica = automacao.frequencia == agenda.UMA_VEZ
        perdida = unica and agora - em_utc(automacao.proxima_execucao) > automacoes.ATRASO_QUE_AINDA_RODA
        if unica:
            valores = {
                "ativa": False,
                "motivo_pausa": automacoes.PAUSA_PERDIDA if perdida else automacoes.PAUSA_CONCLUIDA,
            }
        else:
            nova = agenda.proxima_execucao(
                automacao.frequencia, automacao.dias_semana, automacao.hora, agora, automacao.data_unica
            )
            valores = {"proxima_execucao": nova}
        mudadas = sessao.execute(
            update(models.Automacao)
            .where(
                models.Automacao.id == automacao.id,
                models.Automacao.proxima_execucao == automacao.proxima_execucao,
                models.Automacao.ativa.is_(True),
            )
            .values(**valores)
        ).rowcount
        sessao.commit()
        if mudadas != 1:
            return None
        if perdida:
            automacoes.registrar_ciclo(
                f"AUTOMACAO_PAUSADA_{automacoes.PAUSA_PERDIDA.upper()}", automacao.dono_id, automacao.id
            )
            return None
        return automacoes.abrir_execucao(sessao, automacao.id, automacoes.ORIGEM_AGENDA, agora).id

    def _repetir(self) -> None:
        while not self._parar.is_set():
            try:
                self.rodar_uma_vez()
            except Exception as erro:  # noqa: BLE001
                logger.error("agendador: ciclo falhou: tipo=%s", type(erro).__name__)
            self._parar.wait(self._intervalo)
