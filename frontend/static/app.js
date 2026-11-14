// ===== Состояние =====
let token = localStorage.getItem('token') || null;
let currentUser = localStorage.getItem('username') || null;
let board = null;
let gameId = null;
let currentFen = null;
let currentElo = null;
let lastTurn = 'white';
let lastStatus = 'ongoing';
let gameStartTime = null;
let premoves = [];
let isBotThinking = false;
let isGameOver = false;
let timerInterval = null;
let activeGames = [];

// ===== Утилиты =====
function show(screenId) {
    document.querySelectorAll('.screen').forEach(s => s.classList.remove('active'));
    document.getElementById(screenId).classList.add('active');
}

async function api(path, opts = {}) {
    opts.headers = { ...(opts.headers || {}), 'Authorization': `Bearer ${token}` };
    const res = await fetch('/api' + path, opts);
    if (res.status === 401) { logout(); throw new Error('Unauthorized'); }
    if (!res.ok) {
        let detail = res.statusText;
        try { detail = (await res.json()).detail || detail; } catch (_) {}
        throw new Error(detail);
    }
    return res.json();
}

function setStatus(text) {
    document.getElementById('game-status').textContent = text;
}

// ===== Авторизация =====
async function register() {
    const username = document.getElementById('username').value.trim();
    const password = document.getElementById('password').value;
    const msg = document.getElementById('auth-msg');
    if (!username || !password) { msg.textContent = 'Заполните оба поля'; return; }
    try {
        const res = await fetch('/api/auth/register', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password }),
        });
        if (!res.ok) throw new Error((await res.json()).detail || 'Ошибка регистрации');
        msg.textContent = 'Регистрация успешна. Войдите.';
        msg.style.color = '#a6e3a1';
    } catch (err) {
        msg.textContent = err.message;
        msg.style.color = '#f38ba8';
    }
}

async function login() {
    const username = document.getElementById('username').value.trim();
    const password = document.getElementById('password').value;
    const msg = document.getElementById('auth-msg');
    if (!username || !password) { msg.textContent = 'Заполните оба поля'; return; }
    try {
        const body = new URLSearchParams();
        body.append('username', username);
        body.append('password', password);
        const res = await fetch('/api/auth/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body,
        });
        if (!res.ok) throw new Error('Неверный логин или пароль');
        const data = await res.json();
        token = data.access_token;
        currentUser = username;
        localStorage.setItem('token', token);
        localStorage.setItem('username', username);
        msg.textContent = '';
        await enterBossSelect();
    } catch (err) {
        msg.textContent = err.message;
        msg.style.color = '#f38ba8';
    }
}

function logout() {
    token = null;
    currentUser = null;
    localStorage.removeItem('token');
    localStorage.removeItem('username');
    show('auth-screen');
}

// ===== Экран выбора босса =====
async function enterBossSelect() {
    show('boss-select');
    document.getElementById('user-label').textContent = currentUser || '';
    await Promise.all([loadSpeedrunProgress(), loadActiveGames()]);
}

async function loadSpeedrunProgress() {
    const list = document.getElementById('speedrun-list');
    list.innerHTML = '<p>Загрузка рекордов...</p>';
    try {
        const rows = await api('/speedrun/progress');
        if (!rows.length) {
            list.innerHTML = '<p>Пока нет рекордов. Победи босса!</p>';
            return;
        }
        list.innerHTML = '<h3>Твои рекорды</h3>' + rows.map(r => {
            const sec = (r.best_time_ms / 1000).toFixed(2);
            return `<div class="speedrun-row"><span>Бот ${r.elo}</span><span>${sec} сек</span></div>`;
        }).join('');
    } catch (err) {
        list.innerHTML = `<p style="color:#f38ba8">Ошибка: ${err.message}</p>`;
    }
}

async function loadActiveGames() {
    const list = document.getElementById('active-games');
    try {
        activeGames = await api('/games/active');
        if (!activeGames.length) {
            list.innerHTML = '';
            return;
        }
        list.innerHTML = '<h3>Активные партии</h3>' + activeGames.map(g => {
            const started = g.started_at ? new Date(g.started_at).toLocaleString() : '';
            return `<div class="active-row">
                <span>Бот ${g.bot_elo} · ходов: ${g.moves_count} · ${started}</span>
                <button class="btn-resume" data-id="${g.id}" data-elo="${g.bot_elo}">Продолжить</button>
            </div>`;
        }).join('');
        list.querySelectorAll('.btn-resume').forEach(btn => {
            btn.addEventListener('click', () => resumeGame(btn.dataset.id, parseInt(btn.dataset.elo)));
        });
    } catch (err) {
        list.innerHTML = `<p style="color:#f38ba8">Ошибка: ${err.message}</p>`;
    }
}

// ===== Игра =====
async function startGame(elo) {
    try {
        const data = await api('/games/bot', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ elo }),
        });
        enterGameScreen(data.id, data.fen, elo, Date.now());
    } catch (err) {
        alert('Не удалось начать игру: ' + err.message);
    }
}

async function resumeGame(id, elo) {
    try {
        const data = await api(`/games/${id}`);
        const startedMs = data.started_at ? new Date(data.started_at).getTime() : Date.now();
        enterGameScreen(data.id, data.fen, elo, startedMs);
    } catch (err) {
        alert('Не удалось восстановить игру: ' + err.message);
    }
}

function enterGameScreen(id, fen, elo, startedMs) {
    gameId = id;
    currentFen = fen;
    currentElo = elo;
    lastTurn = 'white';
    lastStatus = 'ongoing';
    isGameOver = false;
    isBotThinking = false;
    premoves = [];
    gameStartTime = startedMs;

    show('game-screen');
    document.getElementById('game-title').textContent = `Бот ${elo}`;
    document.getElementById('btn-resign').disabled = false;
    document.getElementById('btn-resign').style.display = '';
    setStatus('Ход белых');
    updatePremovesUI();

    if (!board) initBoard();
    board.position(fen, false);
    startTimer();
}

function initBoard() {
    board = Chessboard('board', {
        draggable: true,
        position: 'start',
        orientation: 'white',
        pieceTheme: '/pieces/{piece}.png',
        onDrop: handleDrop,
    });
}

function handleDrop(source, target) {
    if (!gameId || isGameOver || isBotThinking) return 'snapback';
    if (lastTurn !== 'white') return 'snapback';

    let uci = source + target;
    const piece = board.position()[source];
    if (piece && piece[1] === 'P') {
        const targetRank = target[1];
        if ((piece[0] === 'w' && targetRank === '8') ||
            (piece[0] === 'b' && targetRank === '1')) {
            uci += 'q';
        }
    }

    sendMove(uci);
    return undefined;
}

async function sendMove(uci) {
    try {
        isBotThinking = true;
        setStatus('Бот думает...');

        const data = await api(`/games/${gameId}/move`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ move: uci }),
        });

        currentFen = data.fen;
        lastTurn = data.turn;
        lastStatus = data.status;

        const botReplied = data.moves.length >= 2;
        board.position(data.fen, botReplied);

        isBotThinking = false;
        updateGameStatus(data);

        if (data.status !== 'ongoing') {
            endGame(data.status, data.turn);
            return;
        }

        if (lastTurn === 'white' && premoves.length > 0) {
            const next = premoves.shift();
            updatePremovesUI();
            savePremoves();
            await sendMove(next);
        } else {
            setStatus('Ход белых');
        }
    } catch (err) {
        console.warn('Отклонено:', err.message);
        if (currentFen) board.position(currentFen, true);
        isBotThinking = false;
        if (!isGameOver) setStatus('Ход белых');
    }
}

function endGame(status, turn) {
    isGameOver = true;
    stopTimer();
    premoves = [];
    updatePremovesUI();
    document.getElementById('btn-resign').disabled = true;
    document.getElementById('btn-resign').style.display = 'none';

    if (status === 'checkmate' && turn === 'black') {
        recordSpeedrun();
    } else if (status === 'resigned') {
        setStatus('Вы сдались.');
    }
}

function updateGameStatus(data) {
    if (data.status === 'checkmate') {
        const winner = data.turn === 'white' ? 'Чёрные' : 'Белые';
        setStatus(`Мат! Победили ${winner}.`);
    } else if (data.status === 'stalemate') {
        setStatus('Пат. Ничья.');
    } else if (data.status === 'draw') {
        setStatus('Ничья.');
    } else if (data.status === 'resigned') {
        setStatus('Вы сдались.');
    } else {
        let txt = data.turn === 'white' ? 'Ход белых' : 'Ход чёрных';
        setStatus(txt + (data.bot_elo ? ` (бот ${data.bot_elo})` : ''));
    }
}

// ===== Сдаться =====
async function resign() {
    if (!gameId || isGameOver) return;
    if (!confirm('Сдаться? Партия будет завершена.')) return;
    try {
        await api(`/games/${gameId}/resign`, { method: 'POST' });
        endGame('resigned', lastTurn);
    } catch (err) {
        alert('Не удалось сдаться: ' + err.message);
    }
}

// ===== Спидран =====
async function recordSpeedrun() {
    try {
        const res = await api(`/speedrun/complete/${gameId}`, { method: 'POST' });
        if (res.new_record) {
            setStatus(`🏆 Победа! Новый рекорд: ${(res.time_ms / 1000).toFixed(2)} сек`);
        } else {
            setStatus(`Победа! Лучшее время: ${(res.best_time_ms / 1000).toFixed(2)} сек`);
        }
    } catch (err) {
        setStatus('Победа! (не удалось сохранить рекорд)');
    }
}

// ===== Таймер =====
function startTimer() {
    stopTimer();
    const el = document.getElementById('timer');
    timerInterval = setInterval(() => {
        if (!gameStartTime || isGameOver) return;
        const sec = ((Date.now() - gameStartTime) / 1000).toFixed(1);
        el.textContent = `⏱ ${sec} сек`;
    }, 100);
}

function stopTimer() {
    if (timerInterval) clearInterval(timerInterval);
    timerInterval = null;
}

// ===== Премувы =====
function updatePremovesUI() {
    const el = document.getElementById('premoves');
    el.textContent = premoves.length ? 'Премувы: ' + premoves.join(', ') : '';
}

async function savePremoves() {
    if (!gameId || isGameOver) return;
    try {
        await api(`/games/${gameId}/premoves`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(premoves),
        });
    } catch (e) { /* игнорируем */ }
}

// ===== Навигация =====
function backToSelect() {
    if (gameId && !isGameOver) savePremoves();
    stopTimer();
    gameId = null;
    currentFen = null;
    currentElo = null;
    premoves = [];
    isGameOver = false;
    isBotThinking = false;
    enterBossSelect();
}

// ===== Инициализация =====
window.addEventListener('DOMContentLoaded', () => {
    // Проверка, что все элементы на месте
    const required = ['btn-register', 'btn-login', 'btn-logout', 'btn-back', 'btn-resign'];
    required.forEach(id => {
        if (!document.getElementById(id)) {
            console.error(`Элемент #${id} не найден в DOM!`);
        }
    });

    document.getElementById('btn-register').addEventListener('click', register);
    document.getElementById('btn-login').addEventListener('click', login);
    document.getElementById('btn-logout').addEventListener('click', logout);
    document.getElementById('btn-back').addEventListener('click', backToSelect);
    document.getElementById('btn-resign').addEventListener('click', resign);

    document.querySelectorAll('.boss').forEach(btn => {
        btn.addEventListener('click', () => startGame(parseInt(btn.dataset.elo)));
    });

    if (token && currentUser) enterBossSelect();
    else show('auth-screen');
});