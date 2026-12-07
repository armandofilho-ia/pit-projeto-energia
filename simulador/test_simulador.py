# Rodar: python -m pytest -v
import random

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



def gerar_leituras(quantidade):
    # Semente fixa só no teste: a mesma sequência de sorteios toda vez, então uma falha sempre se repete igual
    random.seed(42)
    estado = simulador_esp32.novo_estado_da_carga()
    return [simulador_esp32.medir(estado) for _ in range(quantidade)]


def test_carga_simulada_respeita_os_limites_da_api():
    for tensao, corrente, potencia in gerar_leituras(1000):
        assert 0 <= tensao <= 26
        assert 0 <= corrente <= 3.2
        assert 0 <= potencia <= 26 * 3.2


def test_potencia_bate_com_tensao_vezes_corrente():
    for tensao, corrente, potencia in gerar_leituras(1000):
        assert potencia == round(tensao * corrente, 4)


def test_carga_simulada_tem_picos_e_variacao_gradual():
    correntes = [corrente for _, corrente, _ in gerar_leituras(1000)]
    # Acima de 0,6 A só com pico: o modo mais alto fica em 0,40 A
    assert any(corrente > 0.6 for corrente in correntes)
    # Fora dos picos, leituras seguidas são parecidas (o simulador antigo pulava até 0,40 A de uma para outra)
    saltos = sorted(abs(b - a) for a, b in zip(correntes, correntes[1:]))
    assert saltos[len(saltos) // 2] < 0.02
