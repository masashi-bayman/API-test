# auto_flow — ログイン→ボタン→ボタン→再認証 自動実行スクリプト

自分のWebサイトに対して「定期的にアクセスし、ログインして、決まったボタンを順に押し、
各ページで遷移先URLが期待どおりかを確認する」流れを自動化するPythonスクリプトです。

> **注意:** 必ず自分が管理しているサイト、または自動アクセスが許可されているサイトにだけ使ってください。

## 仕組み

「ボタンをタップ」は実際には次の動きで再現しています:

1. `BeautifulSoup` でページを解析し、指定したボタンと**その親フォーム**を見つける
2. フォーム内の hidden 入力（CSRFトークン等）を全部集める
3. フォームの `action` に `requests` でPOSTする（Cookieはセッションで自動維持）

そのため **JavaScriptで動くボタン（フォーム送信ではないもの）には使えません**。
その場合は Playwright / Selenium が必要です（必要になったら拡張できます）。

## ファイル

| ファイル | 内容 |
|---|---|
| `auto_flow.py` | 本体。ログイン → ボタン1 → ボタン2 → 再認証 → URL確認 |
| `test_server.py` | 動作確認用のモックサイト（依存なし・標準ライブラリのみ） |

## まず動かしてみる（モックサイトで）

```bash
pip3 install requests beautifulsoup4

# ターミナル1: モックサイトを起動（ポート8900）
python3 test_server.py

# ターミナル2: スクリプトを実行
SITE_USERNAME=user SITE_PASSWORD=secret123 python3 auto_flow.py
```

成功すると次のように表示され、終了コード0で終わります:

```
Step 1: ログイン (http://localhost:8900/login)
  OK: /mypage に到達
Step 2: ボタン1 をタップ (button[name="reserve"])
  OK: /confirm に到達
Step 3: ボタン2 をタップ (button[name="finalize"])
  OK: /auth2 に到達
Step 4: 再認証
  OK: /done に到達
✅ すべてのステップが完了しました
```

どこかで失敗（ログイン失敗・ボタンが見つからない・遷移先URLが期待と違う）すると
`❌ 失敗: ...` と理由が表示され、終了コード1で終わります。

## 自分のサイトに合わせる

`auto_flow.py` の先頭 **CONFIGセクション** を書き換えるだけです。

```python
BASE_URL = "https://あなたのサイト"
LOGIN_PAGE = "/login"                        # ログインページのパス
LOGIN_USER_FIELD = "username"                # ユーザー名 input の name属性
LOGIN_PASS_FIELD = "password"                # パスワード input の name属性
AFTER_LOGIN_URL = "/mypage"                  # ログイン後に到達するはずのURL

BUTTON1_SELECTOR = 'button[name="reserve"]'  # 押したいボタンのCSSセレクタ
AFTER_BUTTON1_URL = "/confirm"
...
```

input の name属性やボタンのセレクタは、ブラウザでそのページを開いて
**F12（開発者ツール）→ 要素を右クリック → 「Copy selector」** で調べられます。

セレクタの例:

| ボタンのHTML | セレクタ |
|---|---|
| `<button name="reserve">` | `button[name="reserve"]` |
| `<button id="submit-btn">` | `#submit-btn` |
| `<input type="submit" value="予約">` | `input[type="submit"]` |
| フォームが1つだけのページ | `form button` |

ログイン情報はスクリプトに書かず、環境変数で渡します:

```bash
SITE_USERNAME=あなたのID SITE_PASSWORD=あなたのパスワード python3 auto_flow.py
```

デバッグしたいときは `DEBUG=1` を付けると、送信内容（パスワードは伏せ字）まで表示されます。

## 定期実行（VPS上で）

### cron（簡単・おすすめ）

```bash
crontab -e
```

```cron
# 15分ごとに実行し、結果をログファイルに追記
*/15 * * * * SITE_USERNAME=xxx SITE_PASSWORD=yyy /usr/bin/python3 /opt/automation/auto_flow.py >> /var/log/auto_flow.log 2>&1
```

パスワードをcrontabに直書きしたくない場合は、`/opt/automation/.env` (権限600) に書いて読み込む形にします:

```cron
*/15 * * * * . /opt/automation/.env && /usr/bin/python3 /opt/automation/auto_flow.py >> /var/log/auto_flow.log 2>&1
```

```bash
# /opt/automation/.env の中身（chmod 600 で保護）
export SITE_USERNAME=xxx
export SITE_PASSWORD=yyy
```

### 失敗に気づく

スクリプトは失敗時に終了コード1で終わるので、通知と組み合わせられます:

```cron
*/15 * * * * . /opt/automation/.env && /usr/bin/python3 /opt/automation/auto_flow.py >> /var/log/auto_flow.log 2>&1 || echo "auto_flow failed $(date)" >> /var/log/auto_flow_error.log
```

（Discord/LINE通知などを足したくなったら拡張できます）

## よくあるつまずき

| 症状 | 原因と対処 |
|---|---|
| `ボタンが見つかりません` | セレクタがページのHTMLと合っていない。`DEBUG=1` で実行し、実際のHTMLをブラウザのF12で確認 |
| ログイン後のURLが期待と違う | サイトによってはログイン後 `/` や `/home` にリダイレクトされる。実際の遷移先に `AFTER_LOGIN_URL` を合わせる |
| CSRFエラーになる | フォームの hidden は自動で拾うが、Cookie側のトークンとJSで生成するトークンには非対応 → Playwright検討 |
| ボタンを押しても何も起きないサイト | ボタンがJavaScript製（`<button onclick=...>` 等）。requests+BS4では不可 → Playwright検討 |
