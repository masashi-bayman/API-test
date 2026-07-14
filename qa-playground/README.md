# QA Playground — Web自動テストの練習サイト

Web自動テストで出会う代表的なパターンを1つに集めた練習用サイトです。
各ページに「🔍 QAメモ」として、そのパターンをどのツールでどうテストするかの解説が表示されます。

## 起動

```bash
python3 server.py
# → http://localhost:8901/ を開く（依存なし・Python標準ライブラリのみ）
```

認証が必要な箇所はすべて `qa / qa123` です。

## パターン一覧と「どのツールで押せるか」

| パターン | URL | requestsのみ | +BeautifulSoup | Playwright |
|---|---|:---:|:---:|:---:|
| リンク遷移（`<a>`タグ） | `/nav/a` → `/nav/c` | ✅ | ✅ | ✅ |
| リダイレクト連鎖 | `/redirect/start` | ✅ | ✅ | ✅ |
| エラーステータス | `/status/404` `/status/500` | ✅ | ✅ | ✅ |
| Basic認証 | `/basic` | ✅ `auth=` | ✅ | ✅ |
| POSTフォーム（CSRF付き） | `/form` | ❌ | ✅ | ✅ |
| セッションログイン | `/login` → `/secret` | ❌ | ✅ | ✅ |
| **JavaScriptのボタン** | `/js-button` | ❌ | ❌ | ✅ |
| 遅いページ（3秒） | `/slow` | ✅ timeout練習 | ✅ | ✅ |

ポイント:

- **「ただの遷移確認」（リンク・リダイレクト・ステータス）はGETだけで済む** — POSTもHTML解析も不要で一番簡単
- POSTが必要になるのは「フォームのボタン」だけ。hiddenのCSRFトークンを拾うためにBeautifulSoupを使う
- ボタンがJavaScript製だとrequests系は全滅。実ブラウザを動かすPlaywrightが必要

## check_pages.py — ただの遷移確認スクリプト

GETだけでできる範囲（遷移・リダイレクト・ステータス・Basic認証・文言）を一括チェックする、
一番シンプルな監視スクリプトです。BeautifulSoupすら使いません。

```bash
# server.py を起動した状態で
python3 check_pages.py
```

```
✅  1. http://localhost:8901/nav/a  status=200
✅  4. http://localhost:8901/redirect/start  status=200 (リダイレクト2回)
✅  7. http://localhost:8901/basic  status=401          ← 「認証なしだと拒否される」ことの確認
✅  8. http://localhost:8901/basic [Basic認証あり]  status=200
✅  9. http://localhost:8901/secret  status=403         ← 「未ログインだと見えない」ことの確認
結果: 9/9 OK
```

自分のサイトを監視したいときは、ファイル冒頭の `CHECKS` リストを書き換えるだけです。
1件ごとに指定できるのは:

```python
{"url": "https://example.com/page",
 "status": 200,                        # 期待ステータス（省略時200）
 "final_url": "https://example.com/x", # リダイレクト後の最終URL（省略可）
 "text": "ようこそ",                    # ページ内にあるはずの文字列（省略可）
 "auth": ("user", "pass")}             # Basic認証（省略可）
```

終了コードが 全OK=0 / NG=1 なので、cronに載せて失敗時だけ通知、という使い方ができます
（cron設定は `../automation/README.md` と同じ要領です）。

## 認証テストの考え方（QAメモまとめ)

認証まわりは「入れること」と「入れないこと」をワンセットで確認します:

1. 正しい認証情報 → 保護ページが **200** で見える
2. 認証なし → **401**（Basic認証）/ **403**（セッション）で拒否される
3. 間違った認証情報 → **401** で拒否される
4. ログアウト後・セッション切れ → 再び拒否される

`check_pages.py` の7〜9件目がこの形の実例になっています。

## 次のステップ

- POSTフォームやログインを自動化したくなったら → `../automation/auto_flow.py`（BeautifulSoup方式）
- JSボタンのサイトをテストしたくなったら → Playwright版（必要になったら追加します）
