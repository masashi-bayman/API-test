# トーナメント配信管理ツール 利用マニュアル

このツールは、格闘ゲーム等のトーナメント配信で「いま何が起きているか」をWebから一括管理し、
OBS / XSplit のオーバーレイへ**リアルタイムに反映**するためのものです。
StreamControl の入力を、配信PCに触らずブラウザから全スタッフができるようになる、と考えてください。

---

## 1. 全体像

```
スタッフのスマホ/PC ──┐
スタッフのスマホ/PC ──┼─▶ 管理ページ (/) ─▶ サーバー (VPS) ─▶ OBSのブラウザソース
進行担当のPC       ──┘         │                  │            ├ /overlay.html   (スコアボード)
                              WebSocketで双方向・即時同期        └ /upcoming.html  (次の配信予定)
```

- サーバーが状態（配信状況・試合・予定）を一元管理します
- 誰かが管理ページで変更すると、**全員の管理ページとOBSのオーバーレイに即座に反映**されます
- 状態はサーバーの `data/state.json` に自動保存され、サーバーを再起動しても消えません

### ページ一覧

| URL | 誰が使う | 内容 |
|---|---|---|
| `/` | スタッフ | 管理ページ。ここからすべて操作する |
| `/overlay.html` | OBS | スコアボードオーバーレイ（背景透過） |
| `/upcoming.html` | OBS | 次の配信予定パネル（休憩・待機画面用） |
| `/api/state` | 外部ツール | 状態のJSON取得(GET)・更新(PATCH) |

---

## 2. セットアップ

### 2-1. ローカルで試す（動作確認）

Node.js 18以上が入っているPCで:

```bash
git clone <このリポジトリのURL>
cd API-test
npm install
npm start
```

ブラウザで `http://localhost:3000/` を開くと管理ページが表示されます。
別タブで `http://localhost:3000/overlay.html` を開き、管理ページを操作すると即座に反映されるのが確認できます。

### 2-2. Ubuntu VPS へのデプロイ

#### ① Node.js のインストール

```bash
sudo apt update
sudo apt install -y nodejs npm
node --version   # v18以上ならOK
```

#### ② アプリの配置

```bash
sudo git clone <このリポジトリのURL> /opt/tournament-broadcast
cd /opt/tournament-broadcast
sudo npm install --omit=dev
```

動作確認（Ctrl+C で止める）:

```bash
PORT=3000 node server.js
```

#### ③ systemd で常駐化（サーバー再起動後も自動起動）

`/etc/systemd/system/tournament-broadcast.service` を作成:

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
sudo chown -R www-data:www-data /opt/tournament-broadcast
sudo systemctl daemon-reload
sudo systemctl enable --now tournament-broadcast
sudo systemctl status tournament-broadcast   # active (running) ならOK
```

#### ④ Nginx リバースプロキシ + HTTPS（推奨）

外部に公開するなら Nginx を前段に置き、HTTPS化するのが安全です。
**WebSocketを通すため `Upgrade` ヘッダーの転送設定が必須**です（これを忘れるとリアルタイム反映が動きません）。

```bash
sudo apt install -y nginx certbot python3-certbot-nginx
```

`/etc/nginx/sites-available/tournament-broadcast`:

```nginx
server {
    listen 80;
    server_name あなたのドメイン;

    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_read_timeout 3600s;   # WebSocketを切断させない
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/tournament-broadcast /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d あなたのドメイン   # HTTPS化（自動でwss://も有効になる）
```

#### ⑤ ファイアウォール

```bash
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
# Nginx経由にする場合、3000番は外部に開けない（開けなくてよい）
```

### 2-3. アクセス制限（重要）

**現状、管理ページに認証はありません。** URLを知っていれば誰でも更新できてしまうため、
イベントで使う際は次のいずれかを必ず行ってください。

**方法A: Nginx の Basic認証（推奨・簡単）**

```bash
sudo apt install -y apache2-utils
sudo htpasswd -c /etc/nginx/.htpasswd staff   # パスワードを設定
```

Nginx設定の `location /` に2行追加:

```nginx
        auth_basic "Staff Only";
        auth_basic_user_file /etc/nginx/.htpasswd;
```

> OBSのブラウザソースには `https://staff:パスワード@ドメイン/overlay.html` の形式でURLを指定すれば認証を通過できます。

**方法B: URLを信頼できるスタッフだけに共有**（クローズドなイベント向けの簡易運用）

---

## 3. 使い方（大会当日の運用）

### 3-1. 配信開始前

1. 管理ページ（`/`）を開く。右上が緑色の「**接続済み**」になっていることを確認
2. 「現在の配信状況」で **配信タイトル** を入力（例: `○○杯 スト6 シングルトーナメント`）
3. 「次の配信予定」に、配信する予定の試合をあらかじめ登録しておく
4. OBS側の設定（下記 3-5）を済ませ、状態を「**配信中**」に切り替えたら配信スタート

### 3-2. 管理ページの各セクション

#### 現在の配信状況
- **準備中 / 配信中 / 休憩中 / 終了** のボタンで状態をワンクリック切替。「配信中」のときオーバーレイに `● LIVE` バッジが出ます
- **配信タイトル**: `/upcoming.html`（次の配信予定パネル）に表示されます
- **お知らせ・テロップ**: 入力すると画面下部に丸型のテロップとして表示。空にすると消えます（「決勝は18:00頃開始」などの告知に）

#### 配信中の試合（スコアボード）
- プール・ラウンド・プレイヤー名を入力すると、**入力と同時に**オーバーレイに反映されます
- スコアは **＋/−ボタン** で更新（進行担当がスマホから押す運用がおすすめ）
- **⇄ 1P/2P入れ替え**: サイド変更時に名前とスコアをまとめて入れ替え
- **スコアリセット**: 両者のスコアを0に
- プレイヤー名が両方空のときはスコアボード自体が非表示になります（試合の合間に便利）

#### 会場で進行中の試合
- 1行に1つ、自由記述（例: `Pool A: Winners R2 進行中`）
- 配信していないプールの進行状況をスタッフ間で共有する用途です

#### 次の配信予定
- プール・ラウンド・プレイヤー2名を入れて「**＋ 予定に追加**」
- **↑↓** で順番の入れ替え、**✕** で削除
- **▶ 配信へ** を押すと、その試合が予定リストから外れてスコアボードにセットされます（スコアは自動で0-0にリセット）。**試合の切り替えはこのボタン1つで完結**します

### 3-3. 典型的な試合切り替えの流れ

1. 試合が終わったら → 次の試合を「次の配信予定」で確認
2. **▶ 配信へ** をクリック → スコアボードが新しい対戦カードで0-0に
3. 試合中はスコアの＋ボタンを押すだけ
4. プールの合間は状態を「休憩中」にし、待機画面に `/upcoming.html` を映しておく

### 3-4. 複数人での同時編集について

変更した項目だけがサーバーに送られる仕組みのため、
「Aさんがスコアを更新しながら、Bさんが次の予定を編集する」といった分担が安全にできます。
同じ1つの項目を同時に編集した場合のみ、後から送った内容が優先されます。

### 3-5. OBS の設定

1. ソース → **ブラウザ** を追加
2. URL: `https://あなたのドメイン/overlay.html`（ローカルなら `http://localhost:3000/overlay.html`）
3. 幅・高さ: 配信解像度に合わせる（例: **1920 × 1080**）
4. 背景は透過なので、ゲームキャプチャの上にそのまま重ねられます
5. 休憩画面用に、別シーンへ同様に `/upcoming.html` を追加

> **表示位置・デザインの微調整**: OBSブラウザソースの「カスタムCSS」欄が使えます。
> 例: スコアボードを画面下部に移す → `#board { top: auto !important; bottom: 40px; }`

XSplit でも同様に「Webページ」ソースとして追加できます。

---

## 4. 設定・カスタマイズ

| 項目 | 方法 |
|---|---|
| ポート番号 | 環境変数 `PORT`（systemdの `Environment=PORT=3000` を変更） |
| 状態の保存場所 | `data/state.json`（自動生成。バックアップはこのファイルをコピー） |
| 状態を初期化したい | サーバー停止 → `data/state.json` を削除 → 起動 |
| オーバーレイの色・フォント | `public/overlay.html` / `public/upcoming.html` 冒頭の `<style>` を編集（1P=青 `#3da9fc`、2P=赤 `#ef4565`） |
| 管理ページの見た目 | `public/index.html` 冒頭の `:root` のCSS変数 |

ファイルを編集したら、オーバーレイはOBS側でブラウザソースの「再読み込み」をしてください（サーバー再起動は不要。`server.js` を変更した場合のみ `sudo systemctl restart tournament-broadcast`）。

---

## 5. API リファレンス（外部ツール連携）

start.gg からの取り込みスクリプトや独自ツールから状態を操作できます。

### 状態の取得

```bash
curl https://あなたのドメイン/api/state
```

```json
{
  "rev": 42,
  "state": {
    "broadcast": { "status": "live", "title": "○○杯", "note": "" },
    "streamMatch": {
      "pool": "Pool A", "round": "Winners Final",
      "p1": { "name": "ダイゴ", "score": 2 },
      "p2": { "name": "トキド", "score": 1 }
    },
    "activeMatches": ["Pool B: Losers R1 進行中"],
    "upcoming": [
      { "id": "abc123", "pool": "Pool B", "round": "Losers Semi", "p1": "ふ〜ど", "p2": "sako" }
    ]
  }
}
```

### 状態の更新（部分更新）

変更したいセクションだけを送ります。送ったセクション以外は変わりません。

```bash
# スコアだけ更新
curl -X PATCH https://あなたのドメイン/api/state \
  -H 'Content-Type: application/json' \
  -d '{"streamMatch": {"p1": {"score": 3}}}'

# 配信状態を休憩中に
curl -X PATCH https://あなたのドメイン/api/state \
  -H 'Content-Type: application/json' \
  -d '{"broadcast": {"status": "break"}}'

# 予定リストを丸ごと入れ替え（upcomingは配列ごと置き換え）
curl -X PATCH https://あなたのドメイン/api/state \
  -H 'Content-Type: application/json' \
  -d '{"upcoming": [{"pool": "Pool A", "round": "GF", "p1": "A", "p2": "B"}]}'
```

#### フィールド仕様

| フィールド | 型 | 説明 |
|---|---|---|
| `broadcast.status` | string | `preparing` / `live` / `break` / `ended` のみ受理 |
| `broadcast.title` | string | 最大200文字 |
| `broadcast.note` | string | 最大500文字。空文字でテロップ非表示 |
| `streamMatch.pool` / `.round` | string | 最大200文字 |
| `streamMatch.p1` / `.p2` | object | `{ name, score }`。scoreは0〜999に丸められる |
| `activeMatches` | string[] | 配列ごと置き換え。最大50件 |
| `upcoming` | object[] | 配列ごと置き換え。最大100件。`id` 省略時は自動採番 |

### WebSocket

`wss://あなたのドメイン/ws` に接続すると、接続直後と変更のたびに全状態が届きます。

```
受信: { "type": "state", "rev": 42, "state": { ... } }
送信: { "type": "update", "payload": { 部分更新（PATCHと同じ形式） } }
```

`rev` は変更のたびに増えるリビジョン番号です。独自クライアントを作る場合、古い `rev` の受信は無視すると安全です。

---

## 6. トラブルシューティング

| 症状 | 確認すること |
|---|---|
| 管理ページ右上が「再接続中...」のまま | サーバーが起動しているか（`sudo systemctl status tournament-broadcast`）。Nginx経由ならWebSocket用の `Upgrade` ヘッダー設定（2-2④）があるか |
| 操作してもオーバーレイに反映されない | OBSのブラウザソースを再読み込み。URLが正しいか（http/httpsの違いに注意） |
| スコアボードが表示されない | プレイヤー名が両方空だと非表示になる仕様です。名前を入力してください |
| サーバー再起動で状態が消えた | `data/` ディレクトリの書き込み権限を確認（`sudo chown -R www-data:www-data /opt/tournament-broadcast`） |
| ポート3000に直接アクセスできてしまう | `sudo ufw deny 3000/tcp` で外部からの直接アクセスを塞ぐ（Nginx経由に一本化） |
| 状態がおかしくなったので初期化したい | `sudo systemctl stop tournament-broadcast && sudo rm /opt/tournament-broadcast/data/state.json && sudo systemctl start tournament-broadcast` |

ログの確認: `sudo journalctl -u tournament-broadcast -f`

---

## 7. 既知の制限・今後の予定

- **認証機能なし**（2-3の方法で保護してください）→ 管理ページへのログイン機能を追加予定
- キャラクター名・スポンサー名・国旗などの表示は未対応（要望に応じて追加）
- start.gg 連携（対戦カードの自動取り込み）は未実装。APIの土台はあるため追加可能
- 配信ソフト連携はブラウザソースのみ（StreamControl のようなXML/JSONファイル出力は未対応）

要望・不具合はこのリポジトリのIssueへ。
