'use strict';

const express = require('express');
const http = require('http');
const path = require('path');
const fs = require('fs');
const { WebSocketServer, WebSocket } = require('ws');

const PORT = process.env.PORT || 3000;
const DATA_DIR = path.join(__dirname, 'data');
const STATE_FILE = path.join(DATA_DIR, 'state.json');

// ---------------------------------------------------------------------------
// 状態モデル
// ---------------------------------------------------------------------------

const defaultState = {
  // 現在の配信状況
  broadcast: {
    status: 'preparing', // preparing | live | break | ended
    title: '',
    note: ''
  },
  // 配信中の試合（オーバーレイのスコアボードに出る）
  streamMatch: {
    pool: '',
    round: '',
    p1: { name: '', score: 0 },
    p2: { name: '', score: 0 }
  },
  // 会場で進行中の試合（プールごとの状況。1行1項目）
  activeMatches: [],
  // 次の配信予定
  upcoming: []
  // upcoming の各要素: { id, pool, round, p1, p2 }
};

let state = loadState();
let rev = 0;
let saveTimer = null;

function loadState() {
  try {
    const raw = fs.readFileSync(STATE_FILE, 'utf8');
    const loaded = JSON.parse(raw);
    return {
      broadcast: { ...defaultState.broadcast, ...loaded.broadcast },
      streamMatch: {
        ...defaultState.streamMatch,
        ...loaded.streamMatch,
        p1: { ...defaultState.streamMatch.p1, ...(loaded.streamMatch && loaded.streamMatch.p1) },
        p2: { ...defaultState.streamMatch.p2, ...(loaded.streamMatch && loaded.streamMatch.p2) }
      },
      activeMatches: Array.isArray(loaded.activeMatches) ? loaded.activeMatches : [],
      upcoming: Array.isArray(loaded.upcoming) ? loaded.upcoming : []
    };
  } catch {
    return JSON.parse(JSON.stringify(defaultState));
  }
}

function scheduleSave() {
  if (saveTimer) return;
  saveTimer = setTimeout(() => {
    saveTimer = null;
    fs.mkdir(DATA_DIR, { recursive: true }, (err) => {
      if (err) return console.error('保存失敗:', err);
      // 書いている途中で落ちてもファイルが壊れないよう、別名に書いてから入れ替える
      const tmp = `${STATE_FILE}.tmp`;
      fs.writeFile(tmp, JSON.stringify(state, null, 2), (err2) => {
        if (err2) return console.error('保存失敗:', err2);
        fs.rename(tmp, STATE_FILE, (err3) => {
          if (err3) console.error('保存失敗:', err3);
        });
      });
    });
  }, 300);
}

// 部分更新をマージする。クライアントは変更したセクションだけ送ればよい。
function applyUpdate(patch) {
  if (!patch || typeof patch !== 'object') return false;
  let changed = false;

  if (patch.broadcast && typeof patch.broadcast === 'object') {
    state.broadcast = { ...state.broadcast, ...sanitizeBroadcast(patch.broadcast) };
    changed = true;
  }
  if (patch.streamMatch && typeof patch.streamMatch === 'object') {
    const m = patch.streamMatch;
    state.streamMatch = {
      pool: str(m.pool, state.streamMatch.pool),
      round: str(m.round, state.streamMatch.round),
      p1: mergePlayer(state.streamMatch.p1, m.p1),
      p2: mergePlayer(state.streamMatch.p2, m.p2)
    };
    changed = true;
  }
  if (Array.isArray(patch.activeMatches)) {
    state.activeMatches = patch.activeMatches.map((s) => String(s).slice(0, 200)).slice(0, 50);
    changed = true;
  }
  if (Array.isArray(patch.upcoming)) {
    state.upcoming = patch.upcoming.filter((u) => u && typeof u === 'object').slice(0, 100).map((u) => ({
      id: str(u.id, '') || randomId(),
      pool: str(u.pool, ''),
      round: str(u.round, ''),
      p1: str(u.p1, ''),
      p2: str(u.p2, '')
    }));
    changed = true;
  }
  return changed;
}

function sanitizeBroadcast(b) {
  const out = {};
  if (typeof b.status === 'string' && ['preparing', 'live', 'break', 'ended'].includes(b.status)) {
    out.status = b.status;
  }
  if (typeof b.title === 'string') out.title = b.title.slice(0, 200);
  if (typeof b.note === 'string') out.note = b.note.slice(0, 500);
  return out;
}

function mergePlayer(cur, p) {
  if (!p || typeof p !== 'object') return cur;
  return {
    name: str(p.name, cur.name),
    score: Number.isFinite(Number(p.score)) ? Math.max(0, Math.min(999, Math.trunc(Number(p.score)))) : cur.score
  };
}

function str(v, fallback) {
  return typeof v === 'string' ? v.slice(0, 200) : fallback;
}

function randomId() {
  return Math.random().toString(36).slice(2, 10);
}

// ---------------------------------------------------------------------------
// HTTP + WebSocket
// ---------------------------------------------------------------------------

const app = express();
app.use(express.json({ limit: '256kb' }));
app.use(express.static(path.join(__dirname, 'public')));

app.get('/api/state', (req, res) => {
  res.json({ rev, state });
});

// REST でも更新できる（外部ツール・スクリプト連携用）
app.patch('/api/state', (req, res) => {
  if (applyUpdate(req.body)) {
    commit();
    res.json({ ok: true, rev, state });
  } else {
    res.status(400).json({ ok: false, error: '更新対象がありません' });
  }
});

const server = http.createServer(app);
const wss = new WebSocketServer({ server, path: '/ws' });

function commit() {
  rev += 1;
  scheduleSave();
  const msg = JSON.stringify({ type: 'state', rev, state });
  for (const client of wss.clients) {
    if (client.readyState === WebSocket.OPEN) client.send(msg);
  }
}

wss.on('connection', (ws) => {
  // 壊れた通信が1つ来ただけでサーバーごと落ちないように受け止める（接続は ws が閉じる）
  ws.on('error', (err) => console.warn('WebSocket エラー:', err.message));
  ws.send(JSON.stringify({ type: 'state', rev, state }));
  ws.on('message', (data) => {
    let msg;
    try {
      msg = JSON.parse(data);
    } catch {
      return;
    }
    if (!msg || typeof msg !== 'object') return;
    if (msg.type === 'update' && applyUpdate(msg.payload)) {
      commit();
    } else if (msg.type === 'ping') {
      ws.send(JSON.stringify({ type: 'pong' }));
    }
  });
});

server.listen(PORT, () => {
  console.log(`tournament-broadcast-api: http://localhost:${PORT}`);
  console.log(`  管理ページ:     http://localhost:${PORT}/`);
  console.log(`  オーバーレイ:   http://localhost:${PORT}/overlay.html`);
  console.log(`  次の試合表示:   http://localhost:${PORT}/upcoming.html`);
});
