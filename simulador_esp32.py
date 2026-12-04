import requests
import time
import random
from collections import deque

url = "http://localhost:8000/api/readings"
energy_wh = 0.0
ultimo_tempo = time.monotonic()

# Fila local para armazenar leituras quando a API estiver fora do ar (máx. 100 registros)
fila_pendente = deque(maxlen=100)

def enviar_leitura(dados):
    try:
        resposta = requests.post(url, json=dados, timeout=5)
        if resposta.status_code == 200:
            return True
        print(f"API recusou leitura (Status {resposta.status_code}): {resposta.text}")
        return False
    except requests.exceptions.RequestException as e:
        print(f"Falha de comunicação com a API: {e}")
        return False

print("Iniciando simulação da carga elétrica com envio protegido...")

while True:
    agora = time.monotonic()
    dt_segundos = agora - ultimo_tempo
    ultimo_tempo = agora

    voltage = 5.02
    current = random.uniform(0.10, 0.50)
    power = voltage * current
    energy_wh += power * (dt_segundos / 3600.0)

    payload = {
        "device_id": "esp32_python",
        "voltage_v": round(voltage, 2),
        "current_a": round(current, 4),
        "power_w": round(power, 4),
        "energy_wh": round(energy_wh, 6)
    }

    # Adiciona a nova leitura ao final da fila
    fila_pendente.append(payload)

    # Tenta enviar todas as leituras acumuladas na ordem em que foram coletadas
    while fila_pendente:
        proxima = fila_pendente[0]
        if enviar_leitura(proxima):
            fila_pendente.popleft()
            print(f"Enviado: {proxima} | Pendentes na fila: {len(fila_pendente)}")
        else:
            print(f"Envio adiado. Leituras guardadas na fila: {len(fila_pendente)}")
            break

    time.sleep(3)
