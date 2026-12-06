// Mesmo intervalo do simulador: com os dois em 2 s, a meta de 2 s do RNF002 é atingida
const INTERVALO_ATUALIZACAO_MS = 2000;
// 10 s = 5 envios perdidos seguidos (o simulador envia a cada 2 s); menos que isso faria o selo piscar à toa
const LIMITE_SEM_DADOS_MS = 10000;
const PONTOS_NO_GRAFICO = 30;
const CHAVE_LIMITE = 'energia.limitePotenciaW';
// 83,2 W = 26 V × 3,2 A, o máximo que o sensor mede: um limite acima disso nunca dispararia
const POTENCIA_MAXIMA_SENSOR = 83.2;

const AZUL = '#1d4ed8';
const AMBAR = '#f59e0b';
const VERMELHO = '#e11d48';

let ultimoTimestamp = null;
// Relógio do navegador, não o do servidor: os dois podem estar com horas diferentes
let momentoUltimaMudanca = null;
let buscandoDados = false;
let limitePotencia = lerLimiteSalvo();

// ---------- Funções de apoio ----------

// O banco guarda "2026-12-05 19:17:51" (ordem certa para ordenar); na tela o costume é 05/12/2026
function formatarData(textoBanco) {
    const [data, hora] = textoBanco.split(' ');
    const [ano, mes, dia] = data.split('-');
    return `${dia}/${mes}/${ano} ${hora}`;
}

// toISOString() converteria para UTC (3 h a mais em Teresina); a API compara com a hora local do banco
function paraIsoLocal(data) {
    const doisDigitos = (n) => String(n).padStart(2, '0');
    return `${data.getFullYear()}-${doisDigitos(data.getMonth() + 1)}-${doisDigitos(data.getDate())}` +
        `T${doisDigitos(data.getHours())}:${doisDigitos(data.getMinutes())}:${doisDigitos(data.getSeconds())}`;
}

function numero(valor, casas) {
    return valor.toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas });
}

function estaSemComunicacao(agora, momentoUltimaMudanca) {
    return momentoUltimaMudanca === null || agora - momentoUltimaMudanca > LIMITE_SEM_DADOS_MS;
}

function passouDoLimite(potencia) {
    return limitePotencia !== null && potencia > limitePotencia;
}

// localStorage pode falhar (aba anônima, armazenamento cheio); sem ele o painel funciona, só não lembra o limite
function lerLimiteSalvo() {
    try {
        const salvo = localStorage.getItem(CHAVE_LIMITE);
        return salvo === null ? null : Number(salvo);
    } catch {
        return null;
    }
}

function salvarLimite(valor) {
    try {
        if (valor === null) localStorage.removeItem(CHAVE_LIMITE);
        else localStorage.setItem(CHAVE_LIMITE, String(valor));
    } catch {
        console.warn('Não foi possível salvar o limite neste navegador');
    }
}

// ---------- Gráficos ----------

function criarGrafico(idCanvas) {
    const canvas = document.getElementById(idCanvas);
    const degrade = canvas.getContext('2d').createLinearGradient(0, 0, 0, 300);
    degrade.addColorStop(0, 'rgba(29, 78, 216, 0.22)');
    degrade.addColorStop(1, 'rgba(29, 78, 216, 0)');

    return new Chart(canvas, {
        type: 'line',
        data: {
            labels: [],
            datasets: [
                {
                    label: 'Potência (W)',
                    data: [],
                    borderColor: AZUL,
                    backgroundColor: degrade,
                    borderWidth: 2.5,
                    tension: 0.35,
                    fill: true,
                    pointRadius: 3,
                    pointHoverRadius: 6,
                },
                {
                    // Linha reta do limite: mostra no próprio gráfico onde começa o alerta
                    label: 'Limite (W)',
                    data: [],
                    borderColor: AMBAR,
                    borderDash: [6, 5],
                    borderWidth: 2,
                    pointRadius: 0,
                    fill: false,
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: false,
            interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: { label: (item) => `${item.dataset.label}: ${numero(item.parsed.y, 4)}` },
                },
            },
            scales: {
                y: { beginAtZero: true, suggestedMax: 3, grid: { color: '#eef2f8' }, border: { display: false } },
                x: { grid: { display: false }, ticks: { maxTicksLimit: 8, color: '#5b6785' } },
            },
        },
    });
}

function preencherGrafico(grafico, leituras, idLegenda) {
    grafico.data.labels = leituras.map((l) => l.timestamp.split(' ')[1]);
    grafico.data.datasets[0].data = leituras.map((l) => l.power_w);
    const cores = leituras.map((l) => (passouDoLimite(l.power_w) ? VERMELHO : AZUL));
    grafico.data.datasets[0].pointBackgroundColor = cores;
    grafico.data.datasets[0].pointBorderColor = cores;
    grafico.data.datasets[1].data = limitePotencia === null ? [] : leituras.map(() => limitePotencia);
    grafico.update();
    document.getElementById(idLegenda).hidden = limitePotencia === null;
}

// ---------- Mostrador de potência ----------

// Escala que sempre mostra o limite com folga: 3 W cobre a carga do projeto (até ~2,5 W)
function escalaDoMostrador() {
    return limitePotencia === null ? 3 : Math.max(3, Math.ceil(limitePotencia * 1.5));
}

function atualizarMostrador(potencia) {
    const escala = escalaDoMostrador();
    const fracao = Math.min(Math.max(potencia / escala, 0), 1);
    // O arco tem pathLength 100, então a fração vira direto o tamanho do traço
    document.getElementById('arco-valor').style.strokeDasharray = `${fracao * 100} 100`;
    document.getElementById('escala-max').textContent = escala;
    document.getElementById('mostrador').classList.toggle('acima-do-limite', passouDoLimite(potencia));
    desenharMarcaDoLimite(escala);
}

function desenharMarcaDoLimite(escala) {
    const marca = document.getElementById('marca-limite');
    marca.style.display = limitePotencia === null ? 'none' : '';
    if (limitePotencia === null) return;

    // Arco de 180° com centro em (120, 125) e raio 100: o limite vira um ângulo e um traço atravessando o arco
    const angulo = Math.PI * (1 - Math.min(limitePotencia / escala, 1));
    const ponto = (raio) => [120 + raio * Math.cos(angulo), 125 - raio * Math.sin(angulo)];
    const [x1, y1] = ponto(86);
    const [x2, y2] = ponto(114);
    marca.setAttribute('x1', x1); marca.setAttribute('y1', y1);
    marca.setAttribute('x2', x2); marca.setAttribute('y2', y2);
}

// ---------- Navegação entre telas ----------

// A tela vem do endereço (#historico): o botão voltar do celular funciona e o link pode ser compartilhado
function mostrarTela() {
    const tela = location.hash.slice(1) || 'inicio';
    document.body.dataset.tela = tela;
    document.querySelectorAll('.tela').forEach((secao) => { secao.hidden = secao.id !== `tela-${tela}`; });
    document.querySelectorAll('.menu a').forEach((link) => link.classList.toggle('ativo', link.dataset.tela === tela));
    if (tela === 'historico') carregarHistorico();
}

window.addEventListener('hashchange', mostrarTela);

// ---------- Início: leitura ao vivo ----------

const graficoAoVivo = criarGrafico('grafico-ao-vivo');
const leiturasAoVivo = [];

function atualizarSelo() {
    const semComunicacao = estaSemComunicacao(Date.now(), momentoUltimaMudanca);
    document.getElementById('selo').classList.toggle('sem-comunicacao', semComunicacao);
    document.getElementById('selo-texto').textContent = semComunicacao ? 'Sem comunicação' : 'Recebendo dados';
}

function atualizarAlerta(potencia) {
    const acima = passouDoLimite(potencia);
    document.getElementById('alerta').hidden = !acima;
    if (acima) {
        document.getElementById('alerta-texto').textContent =
            `Potência acima do limite: ${numero(potencia, 2)} W, com limite de ${numero(limitePotencia, 2)} W`;
    }
    atualizarMostrador(potencia);
}

async function buscarDados() {
    if (buscandoDados) return;
    buscandoDados = true;

    try {
        const resposta = await fetch('/api/readings/latest');
        const leitura = await resposta.json();
        if (leitura.status === 'vazio') return;

        document.getElementById('tensao').textContent = numero(leitura.voltage_v, 2);
        document.getElementById('corrente').textContent = numero(leitura.current_a, 4);
        document.getElementById('potencia').textContent = numero(leitura.power_w, 3);
        document.getElementById('energia').textContent = numero(leitura.energy_wh, 4);
        document.getElementById('ultima-leitura').textContent = formatarData(leitura.timestamp);
        document.getElementById('info-dispositivo').textContent = leitura.device_id;
        document.getElementById('info-ultima').textContent = formatarData(leitura.timestamp);
        atualizarAlerta(leitura.power_w);

        // A primeira leitura não conta: ao abrir o painel ela pode ser antiga (de ontem, por exemplo)
        // Fica depois da formatação: uma leitura que quebra o painel não pode deixar o selo verde
        if (ultimoTimestamp !== null && leitura.timestamp !== ultimoTimestamp) {
            momentoUltimaMudanca = Date.now();
        }

        // O painel consulta mais rápido do que pode chegar leitura nova: só entra no gráfico se mudou
        if (leitura.timestamp !== ultimoTimestamp) {
            leiturasAoVivo.push(leitura);
            if (leiturasAoVivo.length > PONTOS_NO_GRAFICO) leiturasAoVivo.shift();
            preencherGrafico(graficoAoVivo, leiturasAoVivo, 'legenda-limite');
        }
        ultimoTimestamp = leitura.timestamp;
    } catch (erro) {
        console.error('Erro na comunicação:', erro);
    } finally {
        buscandoDados = false;
        // finally: roda também no return antecipado e no erro, quando o selo mais precisa mudar
        atualizarSelo();
    }
}

// ---------- Histórico ----------

const graficoHistorico = criarGrafico('grafico-historico');
let periodoAtual = 'hora';

function intervaloDoPeriodo() {
    const agora = new Date();
    if (periodoAtual === 'hora') return { inicio: new Date(agora - 60 * 60 * 1000), fim: agora };
    if (periodoAtual === 'hoje') {
        const meiaNoite = new Date(agora.getFullYear(), agora.getMonth(), agora.getDate());
        return { inicio: meiaNoite, fim: agora };
    }
    return {
        inicio: new Date(document.getElementById('periodo-inicio').value),
        fim: new Date(document.getElementById('periodo-fim').value),
    };
}

// Soma só os aumentos: se o dispositivo reinicia, a energia acumulada volta a zero e a diferença simples daria negativo
function energiaNoPeriodo(leituras) {
    let total = 0;
    for (let i = 1; i < leituras.length; i++) {
        total += Math.max(0, leituras[i].energy_wh - leituras[i - 1].energy_wh);
    }
    return total;
}

function preencherResumo(leituras) {
    const potencias = leituras.map((l) => l.power_w);
    const temDados = leituras.length > 0;
    document.getElementById('resumo-media').textContent =
        temDados ? numero(potencias.reduce((a, b) => a + b, 0) / potencias.length, 3) : '--';
    document.getElementById('resumo-pico').textContent = temDados ? numero(Math.max(...potencias), 3) : '--';
    document.getElementById('resumo-energia').textContent = temDados ? numero(energiaNoPeriodo(leituras), 4) : '--';
    document.getElementById('resumo-total').textContent = leituras.length;
}

async function carregarHistorico() {
    const { inicio, fim } = intervaloDoPeriodo();
    const parametros = new URLSearchParams({ inicio: paraIsoLocal(inicio), fim: paraIsoLocal(fim), limite: 1000 });

    try {
        const resposta = await fetch(`/api/readings?${parametros}`);
        const leituras = await resposta.json();
        preencherGrafico(graficoHistorico, leituras, 'legenda-limite-historico');
        preencherResumo(leituras);

        // Mais recente no topo: é a que a pessoa procura primeiro na tabela
        const corpo = document.getElementById('historico-linhas');
        corpo.replaceChildren(...[...leituras].reverse().map((l) => {
            const linha = document.createElement('tr');
            const colunas = [formatarData(l.timestamp), numero(l.voltage_v, 2), numero(l.current_a, 4),
                numero(l.power_w, 4), numero(l.energy_wh, 4)];
            colunas.forEach((texto, i) => {
                const celula = document.createElement('td');
                celula.textContent = texto;
                if (i === 3 && passouDoLimite(l.power_w)) celula.classList.add('acima-do-limite');
                linha.appendChild(celula);
            });
            return linha;
        }));

        document.getElementById('historico-vazio').hidden = leituras.length > 0;
        document.getElementById('historico-nota').textContent =
            leituras.length === 1000 ? 'Mostrando as 1000 mais recentes do período' : '';
    } catch (erro) {
        console.error('Erro ao carregar o histórico:', erro);
    }
}

document.querySelectorAll('.filtro').forEach((botao) => {
    botao.addEventListener('click', () => {
        periodoAtual = botao.dataset.periodo;
        document.querySelectorAll('.filtro').forEach((b) => b.classList.toggle('ativo', b === botao));
        document.getElementById('periodo-livre').hidden = periodoAtual !== 'livre';
        if (periodoAtual !== 'livre') carregarHistorico();
    });
});

document.getElementById('periodo-livre').addEventListener('submit', (evento) => {
    evento.preventDefault();
    const erro = document.getElementById('periodo-erro');
    const { inicio, fim } = intervaloDoPeriodo();

    if (isNaN(inicio) || isNaN(fim)) {
        erro.textContent = 'Preencha a data de início e a de fim';
    } else if (inicio > fim) {
        erro.textContent = 'A data de início precisa ser antes da data de fim';
    } else {
        erro.hidden = true;
        carregarHistorico();
        return;
    }
    erro.hidden = false;
});

// ---------- Ajustes: limite do alerta ----------

const campoLimite = document.getElementById('limite');
const deslizante = document.getElementById('limite-deslizante');

function mostrarLimiteNosCampos() {
    campoLimite.value = limitePotencia ?? '';
    if (limitePotencia !== null) deslizante.value = Math.min(limitePotencia, Number(deslizante.max));
}

function aplicarLimite(novoLimite, mensagem) {
    limitePotencia = novoLimite;
    salvarLimite(limitePotencia);
    mostrarLimiteNosCampos();
    const ok = document.getElementById('limite-ok');
    ok.textContent = mensagem;
    ok.hidden = false;
    // Redesenha na hora: quem acabou de mudar o limite quer ver o efeito sem esperar a próxima leitura
    preencherGrafico(graficoAoVivo, leiturasAoVivo, 'legenda-limite');
    if (leiturasAoVivo.length) atualizarAlerta(leiturasAoVivo.at(-1).power_w);
}

function esconderMensagens() {
    document.getElementById('limite-erro').hidden = true;
    document.getElementById('limite-ok').hidden = true;
}

document.getElementById('form-limite').addEventListener('submit', (evento) => {
    evento.preventDefault();
    const erro = document.getElementById('limite-erro');
    const valor = Number(campoLimite.value);

    if (campoLimite.value.trim() === '' || !(valor > 0) || valor > POTENCIA_MAXIMA_SENSOR) {
        erro.textContent = 'Informe um limite entre 0,01 e 83,2 W';
        erro.hidden = false;
        document.getElementById('limite-ok').hidden = true;
        return;
    }
    erro.hidden = true;
    aplicarLimite(valor, `Limite salvo: ${numero(valor, 2)} W`);
});

document.getElementById('desligar-alerta').addEventListener('click', () => {
    document.getElementById('limite-erro').hidden = true;
    aplicarLimite(null, 'Alerta desligado');
});

// O deslizante é o jeito rápido no celular; o campo numérico aceita valores fora da faixa dele
deslizante.addEventListener('input', () => { campoLimite.value = deslizante.value; esconderMensagens(); });
campoLimite.addEventListener('input', esconderMensagens);

// ---------- Início ----------

mostrarLimiteNosCampos();
mostrarTela();
desenharMarcaDoLimite(escalaDoMostrador());
buscarDados();
setInterval(buscarDados, INTERVALO_ATUALIZACAO_MS);
