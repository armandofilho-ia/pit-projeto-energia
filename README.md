# ENERGIA - Sistema Inteligente de Monitoramento e Análise do Consumo de Energia Elétrica

## Sobre o Projeto
Este projeto, desenvolvido como parte do Projeto Integrador I do Piauí Instituto de Tecnologia (PIT), consiste em um sistema MVP (Minimum Viable Product) focado no controle e na tomada de decisão do consumidor por meio da análise de dados históricos de consumo de energia elétrica, não se limitando à premissa básica de "vender economia de energia".

O sistema simula a coleta de parâmetros elétricos de um dispositivo IoT (ESP32 com sensor INA219) e os transmite para uma API backend. Os dados são armazenados e exibidos em tempo real num painel web, que funciona no computador e no celular.

## Arquitetura do Sistema
- **Simulador do dispositivo (`simulador/`):** faz o papel do ESP32 durante o MVP. Gera tensão, corrente, potência e energia acumulada de uma carga DC de 5 V e envia uma leitura a cada 2 s.
- **API (`backend/`):** FastAPI + SQLite. Recebe as leituras (protegidas por uma chave), valida os valores, guarda no banco e entrega o painel.
- **Painel (`frontend/`):** HTML, CSS e JavaScript com Chart.js. Telas de Início (leitura ao vivo), Histórico e Ajustes.
- **Protótipo (`frontend/maquete/`):** maquete visual feita na Entrega 3, com dados fictícios. Não se conecta à API; fica no repositório como registro do processo.

```
ESP32 / simulador  --POST /api/readings (com chave)-->  API + SQLite  --GET /api/...-->  Painel (navegador)
```

## Tecnologias Utilizadas
- **Backend:** Python, FastAPI, Uvicorn, Pydantic
- **Banco de Dados:** SQLite
- **Simulação IoT:** Python (Requests)
- **Frontend:** HTML5, CSS3, JavaScript, Chart.js, Font Awesome
- **Testes:** pytest

## Como Executar o Projeto Localmente

**1. Clone o repositório e configure o ambiente**
```bash
git clone https://github.com/armandofilho-ia/pit-projeto-energia.git
cd pit-projeto-energia
python -m venv venv
# No Linux/WSL/macOS:
source venv/bin/activate
# No Windows:
venv\Scripts\activate
# Instale as dependências:
pip install -r requirements.txt
```

**2. Defina a chave do dispositivo**

A API só grava leituras que chegam com a chave certa, para ninguém na rede gravar dados falsos. A chave fica numa variável de ambiente, e não no código, porque o repositório é público. Escolha um valor e use o **mesmo** nos dois terminais:
```bash
# Linux/WSL/macOS
export ENERGIA_CHAVE=uma-chave-que-voce-escolher
# Windows (PowerShell)
$env:ENERGIA_CHAVE="uma-chave-que-voce-escolher"
```

**3. Suba a API (terminal 1)**
```bash
uvicorn main:app --app-dir backend --host 0.0.0.0 --port 8000
```
Sem a `ENERGIA_CHAVE` definida, a API não sobe e explica o que falta.

**4. Inicie o simulador (terminal 2, com a mesma chave definida)**
```bash
python simulador/simulador_esp32.py
```

**5. Abra o painel**
- No computador: **http://localhost:8000**
- No celular, na mesma rede Wi-Fi: **http://IP-DO-COMPUTADOR:8000**. O IP aparece com `ipconfig` (Windows) ou `ip addr` (Linux). No WSL, use o IP do Windows.

**6. Rode os testes**
```bash
python -m pytest -v
```
Os testes usam um banco temporário e a própria chave de teste, então não precisam da API rodando nem mexem no `medicoes.db`.

## Como o ESP32 real se conecta
O ESP32 faz o mesmo que o simulador: um `POST` em `http://IP-DO-COMPUTADOR:8000/api/readings` a cada 2 s, com o cabeçalho `X-Chave-Dispositivo` e o corpo:
```json
{
  "device_id": "esp32_sala",
  "voltage_v": 5.02,
  "current_a": 0.2513,
  "power_w": 1.2615,
  "energy_wh": 0.0421,
  "timestamp": "2026-12-05T19:17:51"
}
```
- `timestamp` é opcional. Para mandar o horário da coleta, o ESP32 precisa acertar o relógio pela internet (NTP). Sem ele, a API usa o horário de chegada.
- Respostas: **200** gravada; **401** chave errada ou ausente; **422** valor fora dos limites (a leitura deve ser descartada, não reenviada).

## Rotas da API
| Rota | O que faz |
|---|---|
| `POST /api/readings` | Grava uma leitura. Exige o cabeçalho `X-Chave-Dispositivo`. |
| `GET /api/readings/latest` | Última leitura gravada. |
| `GET /api/readings?inicio=&fim=&limite=` | Histórico em ordem cronológica. `inicio` e `fim` são opcionais (ex.: `2026-12-05T10:00:00`); `limite` vai de 1 a 1000 (padrão 100). |
| `GET /` | O painel. |

## Decisões do projeto
- **Atualização a cada 2 s** (RNF002): o simulador envia e o painel consulta no mesmo intervalo.
- **Falha de comunicação** (RNF003): o painel mostra "Sem comunicação" depois de 10 s sem leitura nova, o equivalente a 5 envios perdidos seguidos.
- **Limites aceitos pela API:** tensão de 0 a 26 V e corrente de 0 a 3,2 A (limites do INA219 com shunt de 0,1 Ω); potência de 0 a 83,2 W (26 V × 3,2 A); energia nunca negativa; horário até 1 minuto no futuro.
- **Wi-Fi caindo:** o dispositivo guarda até 100 leituras numa fila e reenvia quando a API volta, com o horário em que cada leitura foi coletada.
- **Alerta de potência** (RF006): só visual. O limite é definido na tela de Ajustes e fica salvo no navegador de cada aparelho.
- **Carga simulada:** alterna entre três níveis de consumo (ociosa, normal e alta), com transições graduais e picos curtos de corrente, como um motor ligando. A tensão cai um pouco quando a corrente sobe, como numa fonte real.

## Estrutura de pastas
```
pit-projeto-energia/
├── backend/
│   ├── main.py                 # API: recebe, valida e guarda as leituras; entrega o painel
│   └── test_main.py            # testes da API
├── simulador/
│   ├── simulador_esp32.py      # faz o papel do ESP32 e envia uma leitura a cada 2 s
│   └── test_simulador.py       # testes do simulador
├── frontend/
│   ├── index.html              # painel: telas de Início, Histórico e Ajustes
│   ├── style.css
│   ├── script.js
│   └── maquete/                # protótipo visual da Entrega 3 (dados fictícios)
│       ├── index.html
│       ├── style.css
│       └── script.js
├── requirements.txt            # dependências com versões fixas
└── README.md
```
