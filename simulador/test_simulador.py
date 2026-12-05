# Rodar: python -m pytest -v
import pytest
import requests

import simulador_esp32


class RespostaFalsa:
    def __init__(self, status_code):
        self.status_code = status_code
        self.text = ""


@pytest.mark.parametrize("status, sai_da_fila", [
    (200, True),   # gravada
    (422, True),   # inválida: reenviar não adianta
    (500, False),  # erro na API: tentar de novo depois
])
def test_decide_se_leitura_sai_da_fila(monkeypatch, status, sai_da_fila):
    monkeypatch.setattr(simulador_esp32.requests, "post", lambda *a, **k: RespostaFalsa(status))
    assert simulador_esp32.tentar_enviar({}) is sai_da_fila


def test_mantem_leitura_quando_api_esta_fora(monkeypatch):
    def sem_conexao(*a, **k):
        raise requests.exceptions.ConnectionError("API fora do ar")
    monkeypatch.setattr(simulador_esp32.requests, "post", sem_conexao)
    assert simulador_esp32.tentar_enviar({}) is False


def test_para_quando_a_chave_e_recusada(monkeypatch):
    monkeypatch.setattr(simulador_esp32.requests, "post", lambda *a, **k: RespostaFalsa(401))
    with pytest.raises(SystemExit):
        simulador_esp32.tentar_enviar({})
