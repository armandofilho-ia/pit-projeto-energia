import os
import sys
import requests
import time
import random
from collections import deque
from datetime import datetime

url = "http://localhost:8000/api/readings"
# A mesma chave definida para a API, lida do ambiente para não ficar no código
CHAVE = os.environ.get("ENERGIA_CHAVE")
# Mesmo intervalo do painel: com os dois em 2 s, a meta de 2 s do RNF002 é atingida
INTERVALO_ENVIO_S = 2

# Fila local para guardar leituras enquanto a API estiver fora do ar.
# Cheia (100 leituras ≈ 3 min), o deque descarta a mais antiga para a memória não crescer sem limite.
fila_pendente = deque(maxlen=100)

# Níveis de corrente da carga (A): uma carga real alterna entre eles, como quando partes do circuito ligam e desligam
MODOS_DE_CARGA = {"ociosa": 0.12, "normal": 0.25, "alta": 0.40}
CHANCE_TROCAR_MODO = 0.03  # com envio a cada 2 s, dá em média uma troca por minuto
CHANCE_PICO = 0.025  # em média um pico a cada 80 s


def novo_estado_da_carga():
    normal = MODOS_DE_CARGA["normal"]
    return {"alvo": normal, "base": normal, "pico": 0.0}


def medir(estado):
    """Gera a próxima leitura (tensão, corrente, potência) e atualiza o estado da carga."""
    if random.random() < CHANCE_TROCAR_MODO:
        estado["alvo"] = random.choice(list(MODOS_DE_CARGA.values()))
    # Anda 15% até o novo nível por leitura: um equipamento real leva alguns segundos para estabilizar
    estado["base"] += 0.15 * (estado["alvo"] - estado["base"]) + random.gauss(0, 0.006)
    if random.random() < CHANCE_PICO:
        # Corrente de partida (um motor ligando, por exemplo): começa alta e cai pela metade a cada leitura
        estado["pico"] = random.uniform(0.30, 0.55)

    corrente = max(0.0, estado["base"] + estado["pico"] + random.gauss(0, 0.003))
    estado["pico"] *= 0.5
    # A fonte e os fios têm resistência: quanto mais corrente, menor a tensão que chega à carga
    tensao = 5.05 - 0.15 * corrente + random.gauss(0, 0.004)

    tensao, corrente = round(tensao, 2), round(corrente, 4)
    # Calculada com os valores já arredondados: V × I mostrado no painel bate com a potência (achado nº 2)
    return tensao, corrente, round(tensao * corrente, 4)


def tentar_enviar(dados):
    """Devolve True quando a leitura pode sair da fila: foi gravada ou foi recusada de vez."""
    try:
        resposta = requests.post(url, json=dados, headers={"X-Chave-Dispositivo": CHAVE}, timeout=5)
    except requests.exceptions.RequestException as e:
        print(f"Falha de comunicação com a API: {e}")
        return False

    if resposta.status_code == 200:
        print(f"Enviado: {dados}")
        return True
    if resposta.status_code == 401:
        # Chave errada é erro de configuração, não da leitura: descartar apagaria todas as leituras em silêncio
        sys.exit("Chave recusada pela API: confira se ENERGIA_CHAVE é a mesma nos dois terminais.")
    if 400 <= resposta.status_code < 500:
        # Recusada por ser inválida: reenviar daria o mesmo erro e travaria a fila inteira
        print(f"Leitura descartada (Status {resposta.status_code}): {resposta.text}")
        return True
    # 5xx: problema na API, a leitura em si pode estar certa, então fica para a próxima tentativa
    print(f"API com erro (Status {resposta.status_code}), leitura mantida na fila")
    return False


def main():
    if not CHAVE:
        sys.exit("Defina a variável ENERGIA_CHAVE antes de iniciar o simulador. Ex.: export ENERGIA_CHAVE=minha-chave")
    energy_wh = 0.0
    estado_da_carga = novo_estado_da_carga()
    ultimo_tempo = time.monotonic()
    print("Iniciando simulação da carga elétrica com envio protegido...")

    while True:
        agora = time.monotonic()
        dt_segundos = agora - ultimo_tempo
        ultimo_tempo = agora

        tensao, corrente, potencia = medir(estado_da_carga)
        energy_wh += potencia * (dt_segundos / 3600.0)

        fila_pendente.append({
            "device_id": "esp32_python",
            "voltage_v": tensao,
            "current_a": corrente,
            "power_w": potencia,
            "energy_wh": round(energy_wh, 6),
            # Hora da coleta, não do envio: vale também para leituras que esperam na fila
            "timestamp": datetime.now().isoformat(timespec="seconds")
        })

        # Envia na ordem de coleta; para na primeira falha para não embaralhar a ordem
        while fila_pendente and tentar_enviar(fila_pendente[0]):
            fila_pendente.popleft()
        if fila_pendente:
            print(f"Envio adiado. Leituras guardadas na fila: {len(fila_pendente)}")

        time.sleep(INTERVALO_ENVIO_S)


# Permite importar o módulo nos testes sem iniciar o loop infinito
if __name__ == "__main__":
    main()
