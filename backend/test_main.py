# Instalação: pip install -r requirements.txt
# Rodar: python -m pytest -v
import json
import os
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

CHAVE_TESTE = "chave-de-teste"
# Precisa vir antes do import: o main recusa iniciar sem a chave
os.environ["ENERGIA_CHAVE"] = CHAVE_TESTE

# shortcut: importar o main roda init_db() no banco real (cria um medicoes.db vazio, ignorado pelo Git); mover init_db para o startup se isso incomodar
import main

LEITURA_VALIDA = {
    "device_id": "esp32_teste",
    "voltage_v": 5.02,
    "current_a": 0.3,
    "power_w": 1.506,
    "energy_wh": 0.01,
}


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    # Banco temporário: os testes nunca tocam no medicoes.db de verdade
    monkeypatch.setattr(main, "CAMINHO_BANCO", tmp_path / "teste.db")
    main.init_db()
    # Todo envio dos testes leva a chave certa; os testes de chave sobrescrevem o cabeçalho
    return TestClient(main.app, headers={"X-Chave-Dispositivo": CHAVE_TESTE})


def test_grava_leitura_valida(cliente):
    resposta = cliente.post("/api/readings", json=LEITURA_VALIDA)
    assert resposta.status_code == 200

    ultima = cliente.get("/api/readings/latest").json()
    for campo, valor in LEITURA_VALIDA.items():
        assert ultima[campo] == valor


def test_latest_banco_vazio(cliente):
    assert cliente.get("/api/readings/latest").json() == {"status": "vazio"}


def test_latest_devolve_a_ultima(cliente):
    cliente.post("/api/readings", json=LEITURA_VALIDA)
    cliente.post("/api/readings", json={**LEITURA_VALIDA, "current_a": 0.45})

    assert cliente.get("/api/readings/latest").json()["current_a"] == 0.45


@pytest.mark.parametrize("campo, valor", [
    ("current_a", -99),
    ("voltage_v", 1e9),
    ("power_w", -50),
    ("power_w", 1e9),
    ("energy_wh", -10),
])
def test_recusa_valor_fora_do_limite(cliente, campo, valor):
    resposta = cliente.post("/api/readings", json={**LEITURA_VALIDA, campo: valor})
    assert resposta.status_code == 422


def test_recusa_nan(cliente):
    # O json= do httpx recusa NaN antes de enviar; o ESP32 pode mandar, então o corpo vai como texto
    corpo = json.dumps({**LEITURA_VALIDA, "voltage_v": float("nan")})
    resposta = cliente.post(
        "/api/readings", content=corpo, headers={"content-type": "application/json"}
    )
    assert resposta.status_code == 422


def test_recusa_campo_faltando(cliente):
    leitura = {**LEITURA_VALIDA}
    del leitura["current_a"]
    assert cliente.post("/api/readings", json=leitura).status_code == 422


def test_grava_horario_da_coleta(cliente):
    leitura = {**LEITURA_VALIDA, "timestamp": "2026-12-05T10:00:00"}
    assert cliente.post("/api/readings", json=leitura).status_code == 200
    assert cliente.get("/api/readings/latest").json()["timestamp"] == "2026-12-05 10:00:00"


def test_sem_horario_usa_o_de_chegada(cliente):
    cliente.post("/api/readings", json=LEITURA_VALIDA)
    gravado = datetime.strptime(cliente.get("/api/readings/latest").json()["timestamp"], "%Y-%m-%d %H:%M:%S")
    assert abs(datetime.now() - gravado) < timedelta(seconds=5)


def test_recusa_horario_no_futuro(cliente):
    amanha = (datetime.now() + timedelta(days=1)).isoformat(timespec="seconds")
    resposta = cliente.post("/api/readings", json={**LEITURA_VALIDA, "timestamp": amanha})
    assert resposta.status_code == 422


@pytest.mark.parametrize("cabecalhos", [
    {"X-Chave-Dispositivo": ""},           # sem chave
    {"X-Chave-Dispositivo": "chave-errada"},
])
def test_recusa_envio_sem_chave_valida(cliente, cabecalhos):
    resposta = cliente.post("/api/readings", json=LEITURA_VALIDA, headers=cabecalhos)
    assert resposta.status_code == 401
    assert cliente.get("/api/readings/latest").json() == {"status": "vazio"}


def test_painel_le_sem_chave(cliente):
    cliente.post("/api/readings", json=LEITURA_VALIDA)
    sem_chave = TestClient(main.app)
    assert sem_chave.get("/api/readings/latest").json()["device_id"] == LEITURA_VALIDA["device_id"]



def gravar_com_horario(cliente, horario):
    cliente.post("/api/readings", json={**LEITURA_VALIDA, "timestamp": horario})


def test_historico_vazio(cliente):
    assert cliente.get("/api/readings").json() == []


def test_historico_em_ordem_cronologica(cliente):
    # Gravadas fora de ordem, como acontece quando a fila reenvia leituras antigas
    for horario in ["2026-12-05T10:00:02", "2026-12-05T10:00:01", "2026-12-05T10:00:03"]:
        gravar_com_horario(cliente, horario)
    horarios = [l["timestamp"] for l in cliente.get("/api/readings").json()]
    assert horarios == ["2026-12-05 10:00:01", "2026-12-05 10:00:02", "2026-12-05 10:00:03"]


def test_historico_limite_fica_com_as_mais_recentes(cliente):
    for segundo in range(1, 6):
        gravar_com_horario(cliente, f"2026-12-05T10:00:0{segundo}")
    horarios = [l["timestamp"] for l in cliente.get("/api/readings?limite=2").json()]
    assert horarios == ["2026-12-05 10:00:04", "2026-12-05 10:00:05"]


def test_historico_filtra_por_periodo(cliente):
    for dia in ["03", "04", "05"]:
        gravar_com_horario(cliente, f"2026-12-{dia}T12:00:00")
    resposta = cliente.get("/api/readings?inicio=2026-12-04T00:00:00&fim=2026-12-04T23:59:59").json()
    assert [l["timestamp"] for l in resposta] == ["2026-12-04 12:00:00"]


@pytest.mark.parametrize("limite", [0, 5000])
def test_historico_recusa_limite_fora_da_faixa(cliente, limite):
    assert cliente.get(f"/api/readings?limite={limite}").status_code == 422



def test_api_entrega_o_painel(cliente):
    resposta = cliente.get("/")
    assert resposta.status_code == 200
    assert "text/html" in resposta.headers["content-type"]
