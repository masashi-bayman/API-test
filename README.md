# tournament-broadcast

格闘ゲーム等のトーナメント配信で、**配信に載せる情報をWebから一括管理**するツールです。
StreamControl のように配信オーバーレイの内容を更新できますが、入力はブラウザから誰でも（配信PCに触らずに）行えます。

- スタッフは **管理ページ** から状況を更新
- OBS / XSplit には **オーバーレイページ** をブラウザソースとして追加
- 更新は WebSocket で**即時に全画面へ反映**（リアルタイム）

## 管理できる情報

| 項目 | 内容 |
|---|---|
| 現在の配信状況 | 準備中 / 配信中 / 休憩中 / 終了、配信タイトル、お知らせテロップ |
| 配信中の試合 | プール・ラウンド・両プレイヤー名・スコア（スコアボードに表示） |
| 会場で進行中の試合 | プールごとの進行状況（自由記述） |
| 次の配信予定 | 予定リスト（追加・並べ替え・削除、ワンクリックでスコアボードへ送出） |

## ページ構成

| URL | 用途 |
|---|---|
| `/` | 管理ページ（スタッフが操作） |
| `/overlay.html` | スコアボードオーバーレイ（OBSブラウザソース用・背景透過） |
| `/upcoming.html` | 次の配信予定オーバーレイ（休憩画面・待機画面用） |
| `GET /api/state` | 現在の状態をJSONで取得 |
| `PATCH /api/state` | JSONで部分更新（外部ツール連携用） |

## ローカルで動かす

```bash
npm install
npm start
# http://localhost:3000 を開く
```

ポートは環境変数 `PORT` で変更できます。状態は `data/state.json` に保存され、再起動しても保持されます。

## OBSでの設定

1. ソース → ブラウザ を追加
2. URL に `http://<サーバー>:3000/overlay.html` を指定
3. 幅・高さは配信解像度に合わせる（例: 1920×1080）
4. 背景は透過なので、ゲーム画面の上にそのまま重ねられます

## Ubuntu VPS へのデプロイ

### 1. Node.js のインストール（未導入の場合）

```bash
sudo apt update
sudo apt install -y nodejs npm
```

### 2. アプリの配置と起動確認

```bash
git clone <このリポジトリ> /opt/tournament-broadcast
cd /opt/tournament-broadcast
npm install --omit=dev
PORT=3000 node server.js   # 動作確認できたら Ctrl+C
```

### 3. systemd で常駐化

`/etc/systemd/system/tournament-broadcast.service`:

```ini
[Unit]
Description=Tournament Broadcast Control
After=network.target

[Service]
WorkingDirectory=/opt/tournament-broadcast
ExecStart=/usr/bin/node server.js
Environment=PORT=3000
Restart=always
User=www-data

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now tournament-broadcast
```

### 4. Nginx リバースプロキシ（推奨）

WebSocket を通すため `Upgrade` ヘッダーの転送が必要です。

```nginx
server {
    listen 80;
    server_name example.com;

    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
    }
}
```

HTTPS化（Let's Encrypt / certbot）をすれば、オーバーレイ・管理ページとも `wss://` で自動的に暗号化されます。

> **注意:** 現状は認証なしのため、URLを知っていれば誰でも更新できます。イベント運用ではNginxのBasic認証をかけるか、信頼できるメンバーだけにURLを共有してください（認証機能は今後追加予定）。

## 仕組み

- サーバー: Node.js + Express + ws（WebSocket）
- 状態はサーバーがメモリ上に一元管理し、変更のたびに `rev`（リビジョン番号）を上げて全クライアントへ配信
- クライアントは変更したセクションだけを送信（部分更新）するので、複数人が同時に別項目を編集しても上書き事故が起きにくい設計
- `data/state.json` に自動保存（gitには含まれません）
