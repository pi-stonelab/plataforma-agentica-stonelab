"""Teto de e-mails por pessoa (`ferramentas/limite_de_envios.py`): janela curta, dia, devolução e memória."""

import threading

import pytest
from ferramentas import limite_de_envios
from ferramentas.base import EfeitoIncerto, ErroFerramenta

ANA = "F0001"
BIA = "F0006"


class Relogio:
    def __init__(self):
        self.instante = 1_000_000.0

    def passar(self, segundos):
        self.instante += segundos

    def __call__(self):
        return self.instante


@pytest.fixture(autouse=True)
def relogio(monkeypatch):
    limite_de_envios.esquecer_tudo()
    relogio = Relogio()
    monkeypatch.setattr(limite_de_envios, "agora", relogio)
    yield relogio
    limite_de_envios.esquecer_tudo()


def enviar(id_usuario=ANA):
    with limite_de_envios.reservar(id_usuario):
        pass


def test_dentro_do_teto_todos_os_envios_passam_e_a_previa_tambem(relogio):
    for _ in range(limite_de_envios.POR_JANELA):
        limite_de_envios.exigir(ANA)
        enviar()
        relogio.passar(1)


def test_depois_do_maximo_na_janela_a_previa_e_o_envio_sao_recusados_com_a_mensagem(relogio):
    for _ in range(limite_de_envios.POR_JANELA):
        enviar()
    for tentativa in (limite_de_envios.exigir, lambda pessoa: enviar(pessoa)):
        with pytest.raises(ErroFerramenta) as erro:
            tentativa(ANA)
        assert erro.value.tipo_erro == "parametro_invalido"
        assert erro.value.mensagem == limite_de_envios.MENSAGEM_NA_JANELA
        assert "Nada foi enviado" in erro.value.mensagem


def test_a_janela_curta_se_abre_de_novo_com_o_tempo(relogio):
    for _ in range(limite_de_envios.POR_JANELA):
        enviar()
    relogio.passar(limite_de_envios.JANELA_EM_SEGUNDOS + 1)
    enviar()


def test_o_teto_do_dia_vale_mesmo_com_a_janela_curta_aberta(relogio):
    for _ in range(limite_de_envios.POR_DIA):
        enviar()
        relogio.passar(limite_de_envios.JANELA_EM_SEGUNDOS + 1)
    with pytest.raises(ErroFerramenta) as erro:
        enviar()
    assert erro.value.mensagem == limite_de_envios.MENSAGEM_NO_DIA
    relogio.passar(limite_de_envios.DIA_EM_SEGUNDOS)
    enviar()


def test_cada_pessoa_tem_o_seu_teto(relogio):
    for _ in range(limite_de_envios.POR_JANELA):
        enviar(ANA)
    enviar(BIA)


def test_envio_que_falha_sem_ter_saido_devolve_a_reserva(relogio):
    for _ in range(limite_de_envios.POR_JANELA):
        with pytest.raises(ConnectionError), limite_de_envios.reservar(ANA):
            raise ConnectionError("nada saiu")
    enviar()


def test_envio_que_pode_ter_saido_continua_contando(relogio):
    for _ in range(limite_de_envios.POR_JANELA):
        with pytest.raises(EfeitoIncerto), limite_de_envios.reservar(ANA):
            raise EfeitoIncerto
    with pytest.raises(ErroFerramenta):
        enviar()


def test_exigir_nao_conta_nada(relogio):
    for _ in range(limite_de_envios.POR_JANELA * 3):
        limite_de_envios.exigir(ANA)
    enviar()


def test_confirmacoes_ao_mesmo_tempo_nao_passam_juntas_do_teto():
    aprovadas, recusadas = [], []
    largada = threading.Barrier(limite_de_envios.POR_JANELA * 3)

    def confirmar():
        largada.wait()
        try:
            enviar()
            aprovadas.append(1)
        except ErroFerramenta:
            recusadas.append(1)

    fios = [threading.Thread(target=confirmar) for _ in range(limite_de_envios.POR_JANELA * 3)]
    for fio in fios:
        fio.start()
    for fio in fios:
        fio.join()
    assert len(aprovadas) == limite_de_envios.POR_JANELA and len(recusadas) == limite_de_envios.POR_JANELA * 2


def test_so_o_codigo_e_a_hora_ficam_guardados():
    enviar()
    assert set(limite_de_envios._ENVIOS) == {ANA}
    assert all(isinstance(instante, float) for instante in limite_de_envios._ENVIOS[ANA])


def test_a_memoria_tem_teto_de_pessoas_e_esquece_primeiro_quem_enviou_ha_mais_tempo(monkeypatch):
    monkeypatch.setattr(limite_de_envios, "LIMITE_DE_PESSOAS", 3)
    for pessoa in ("F1", "F2", "F3", "F4"):
        enviar(pessoa)
    assert list(limite_de_envios._ENVIOS) == ["F2", "F3", "F4"]
