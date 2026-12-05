from fastapi import FastAPI, Request, Depends, Header, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from datetime import datetime, timedelta
import os
import secrets
import sqlite3
from pathlib import Path
from fastapi.staticfiles import StaticFiles

app = FastAPI()

# Ano-mês-dia no banco: a ordem alfabética do texto é a ordem do tempo, o que permite ordenar e filtrar por período
FORMATO_BANCO = "%Y-%m-%d %H:%M:%S"

# Lida do ambiente, e não escrita aqui, porque o repositório é público: uma chave no código não protegeria nada
CHAVE_DISPOSITIVO = os.environ.get("ENERGIA_CHAVE")
if not CHAVE_DISPOSITIVO:
    raise RuntimeError("Defina a variável ENERGIA_CHAVE antes de iniciar a API. Ex.: export ENERGIA_CHAVE=minha-chave")

# Caminho fixo ao lado do main.py: assim o banco é o mesmo, seja qual for a pasta onde o uvicorn é iniciado
CAMINHO_BANCO = Path(__file__).parent / "medicoes.db"

# O painel vem da mesma API, então funciona em qualquer aparelho da rede pelo IP do computador
PASTA_PAINEL = Path(__file__).parent.parent / "frontend"

# Inicializa o banco de dados SQLite
def init_db():
    conn = sqlite3.connect(CAMINHO_BANCO)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS leituras (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            device_id TEXT,
            timestamp TEXT,
            voltage_v REAL,
            current_a REAL,
            power_w REAL,
            energy_wh REAL
        )
    ''')
    conn.commit()
    conn.close()

init_db()

# Folga para pequenas diferenças entre o relógio do dispositivo e o do servidor
TOLERANCIA_RELOGIO = timedelta(minutes=1)

# Define o formato dos dados que o ESP32 vai enviar
class Leitura(BaseModel):
    device_id: str
    voltage_v: float = Field(ge=0, le=26, allow_inf_nan=False)
    current_a: float = Field(ge=0, le=3.2, allow_inf_nan=False)
    # Máximo físico do sensor: tensão máxima × corrente máxima
    power_w: float = Field(ge=0, le=26 * 3.2, allow_inf_nan=False)
    # Energia acumulada nunca diminui, então nunca é negativa
    energy_wh: float = Field(ge=0, allow_inf_nan=False)
    # Horário da coleta: leituras reenviadas pela fila guardam a hora em que foram medidas.
    # Opcional para um dispositivo que ainda não envia o campo continuar funcionando.
    timestamp: datetime | None = None

    @field_validator("timestamp")
    @classmethod
    def recusa_horario_no_futuro(cls, valor):
        if valor is None:
            return valor
        if valor.tzinfo is not None:
            # Com fuso horário: converte para a hora local, a mesma usada no banco
            valor = valor.astimezone().replace(tzinfo=None)
        if valor > datetime.now() + TOLERANCIA_RELOGIO:
            raise ValueError("horário no futuro: confira o relógio do dispositivo")
        return valor

@app.exception_handler(RequestValidationError)
async def erro_de_validacao(request: Request, exc: RequestValidationError):
    # não devolve o valor recebido: NaN não pode ser convertido para JSON
    erros = [{"loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": erros})

def verificar_chave(x_chave_dispositivo: str | None = Header(default=None)):
    # compare_digest leva o mesmo tempo com chave certa ou errada: a chave não vaza pelo tempo de resposta
    if x_chave_dispositivo is None or not secrets.compare_digest(
        x_chave_dispositivo.encode(), CHAVE_DISPOSITIVO.encode()
    ):
        raise HTTPException(status_code=401, detail="chave do dispositivo ausente ou inválida")

# Só a gravação exige a chave; o GET do painel continua aberto para qualquer um ver
@app.post("/api/readings", dependencies=[Depends(verificar_chave)])
def receber_leitura(leitura: Leitura):
    conn = sqlite3.connect(CAMINHO_BANCO)
    cursor = conn.cursor()
    horario = (leitura.timestamp or datetime.now()).strftime(FORMATO_BANCO)

    cursor.execute('''
        INSERT INTO leituras (device_id, timestamp, voltage_v, current_a, power_w, energy_wh)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (leitura.device_id, horario, leitura.voltage_v, leitura.current_a, leitura.power_w, leitura.energy_wh))
    
    conn.commit()
    conn.close()
    return {"status": "sucesso"}

@app.get("/api/readings/latest")
def obter_ultima_leitura():
    conn = sqlite3.connect(CAMINHO_BANCO)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM leituras ORDER BY id DESC LIMIT 1')
    row = cursor.fetchone()
    conn.close()
    
    if row:
        return dict(row)
    return {"status": "vazio"}


@app.get("/api/readings")
def consultar_historico(
    inicio: datetime | None = None,
    fim: datetime | None = None,
    # Teto para uma consulta não devolver milhares de linhas e travar o painel no celular
    limite: int = Query(default=100, ge=1, le=1000),
):
    filtros, valores = [], []
    if inicio:
        filtros.append("timestamp >= ?")
        valores.append(inicio.strftime(FORMATO_BANCO))
    if fim:
        filtros.append("timestamp <= ?")
        valores.append(fim.strftime(FORMATO_BANCO))
    where = (" WHERE " + " AND ".join(filtros)) if filtros else ""

    conn = sqlite3.connect(CAMINHO_BANCO)
    conn.row_factory = sqlite3.Row
    # As mais recentes primeiro, para o LIMIT cortar as antigas
    linhas = conn.execute(
        f"SELECT * FROM leituras{where} ORDER BY timestamp DESC, id DESC LIMIT ?", (*valores, limite)
    ).fetchall()
    conn.close()
    # Devolve em ordem cronológica, que é a ordem em que o gráfico e a tabela leem
    return [dict(linha) for linha in reversed(linhas)]


# Por último: montado em "/", ele pegaria qualquer caminho, então as rotas /api precisam vir antes
app.mount("/", StaticFiles(directory=PASTA_PAINEL, html=True), name="painel")
