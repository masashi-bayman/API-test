#!/usr/bin/env python3
"""QA練習用テストサイト（標準ライブラリのみ・依存なし）。

Web自動テストで出会う代表的なパターンを1つのサイトに集めたもの。
各ページに「QAメモ」として、どのツールでテストできるかの解説が書いてある。

起動:  python3 server.py   (ポート8901)

パターン一覧:
  /nav/a → /nav/b → /nav/c   ただのリンク遷移（GETのみ・一番簡単）
  /redirect/start            リダイレクトの連鎖（302×2回）
  /form                      POSTフォーム（CSRFトークン付き）
  /js-button                 JavaScriptのボタン（requestsでは押せない）
  /basic                     Basic認証（qa / qa123）
  /login                     セッションログイン（qa / qa123）
  /status/404, /status/500   エラーステータス
  /slow                      3秒かかるページ（タイムアウトテスト用）
"""

import base64
import http.cookies
import http.server
import secrets
import time
import urllib.parse

PORT = 8901
USER, PASS = "qa", "qa123"

sessions = {}  # sid -> {"logged_in": bool, "csrf": str}


def page(title, body, memo=""):
    memo_html = f'<div class="memo"><strong>🔍 QAメモ:</strong> {memo}</div>' if memo else ""
    return f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><title>{title} | QA Playground</title>
<style>
  body {{ font-family: sans-serif; max-width: 720px; margin: 24px auto; padding: 0 16px; line-height: 1.8; }}
  .memo {{ background: #fff7e0; border: 1px solid #e0c060; border-radius: 8px; padding: 10px 14px; font-size: 14px; margin-top: 24px; }}
  a.back {{ font-size: 13px; }}
  code {{ background: #eee; padding: 1px 6px; border-radius: 4px; }}
  li {{ margin: 8px 0; }}
  button, input[type=submit] {{ padding: 6px 16px; }}
</style></head>
<body><h1>{title}</h1>{body}{memo_html}
<p><a class="back" href="/">← 一覧に戻る</a></p></body></html>""".encode()


INDEX = """
<p>Web自動テストの練習用サイトです。パターンごとに難易度が違います。</p>
<ol>
  <li><a href="/nav/a">リンク遷移（GETのみ）</a> — requestsだけでOK。一番簡単</li>
  <li><a href="/redirect/start">リダイレクト連鎖</a> — 最終到達URLの確認練習</li>
  <li><a href="/form">POSTフォーム</a> — BeautifulSoupでhidden項目を拾ってPOST</li>
  <li><a href="/js-button">JavaScriptボタン</a> — requestsでは<strong>押せない</strong>ことを体験する</li>
  <li><a href="/basic">Basic認証</a> — qa / qa123（requestsのauth=で突破）</li>
  <li><a href="/login">セッションログイン</a> — qa / qa123（Cookie維持の練習）</li>
  <li><a href="/status/404">404ページ</a> / <a href="/status/500">500ページ</a> — 異常系の確認</li>
  <li><a href="/slow">遅いページ（3秒）</a> — タイムアウト設定の練習</li>
</ol>
"""


class Handler(http.server.BaseHTTPRequestHandler):
    # ---------- 共通 ----------
    def get_session(self):
        cookie = http.cookies.SimpleCookie(self.headers.get("Cookie", ""))
        sid = cookie["sid"].value if "sid" in cookie else None
        if sid and sid in sessions:
            return sid, sessions[sid]
        sid = secrets.token_hex(16)
        sessions[sid] = {"logged_in": False, "csrf": secrets.token_hex(8)}
        return sid, sessions[sid]

    def reply(self, body, status=200, location=None, sid=None, headers=None):
        self.send_response(status)
        if sid:
            self.send_header("Set-Cookie", f"sid={sid}; Path=/; HttpOnly")
        if location:
            self.send_header("Location", location)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # ---------- GET ----------
    def do_GET(self):
        sid, sess = self.get_session()
        path = self.path.split("?")[0]

        if path == "/":
            return self.reply(page("QA Playground", INDEX), sid=sid)

        # 1. リンク遷移（GETのみ）
        if path == "/nav/a":
            return self.reply(page("ページA", '<p>ここは最初のページ。</p><p><a href="/nav/b">次のページへ →</a></p>',
                "ただの<code>&lt;a&gt;</code>リンク。requestsでGETするだけで遷移確認できる。POSTは不要。"), sid=sid)
        if path == "/nav/b":
            return self.reply(page("ページB", '<p>2番目のページ。</p><p><a href="/nav/c">最後のページへ →</a></p>',
                "URLが <code>/nav/b</code> かどうか、ページ内に「2番目」という文字があるか、をチェックするのが遷移確認の基本。"), sid=sid)
        if path == "/nav/c":
            return self.reply(page("ページC（ゴール）", "<p>リンク遷移のゴールです 🎉</p>",
                "check_pages.py はこの3ページを status=200・期待テキスト・期待URL で確認している。"), sid=sid)

        # 2. リダイレクト連鎖
        if path == "/redirect/start":
            return self.reply(b"", 302, location="/redirect/middle", sid=sid)
        if path == "/redirect/middle":
            return self.reply(b"", 302, location="/redirect/final", sid=sid)
        if path == "/redirect/final":
            return self.reply(page("リダイレクト終点", "<p>302 → 302 を経てここに到達。</p>",
                "requestsは自動でリダイレクトを追う。<code>resp.url</code> が最終URL、<code>resp.history</code> に経由が入る。到達URLの検証はここを見る。"), sid=sid)

        # 3. POSTフォーム
        if path == "/form":
            return self.reply(page("POSTフォーム", f"""
<form method="post" action="/form">
  <input type="hidden" name="csrf_token" value="{sess['csrf']}">
  <p>お名前: <input type="text" name="name" value=""></p>
  <button type="submit" name="send" value="1">送信する</button>
</form>""",
                "hidden の <code>csrf_token</code> を送らないと400になる。BeautifulSoupでフォームを解析して全input を集めてPOSTする必要がある（auto_flow.py 方式）。"), sid=sid)
        if path == "/form/done":
            return self.reply(page("送信完了", "<p>フォームが送信されました 🎉</p>"), sid=sid)

        # 4. JavaScriptボタン
        if path == "/js-button":
            return self.reply(page("JavaScriptボタン", """
<p>このボタンはフォームではなく、JavaScriptで画面遷移します。</p>
<button onclick="location.href='/js-button/done'">JSで遷移するボタン</button>""",
                "HTMLに<code>&lt;form&gt;</code>がないので、requests+BeautifulSoupでは押せない。HTMLを見ても遷移先はJSの中。こういうサイトはPlaywright/Seleniumの出番。"), sid=sid)
        if path == "/js-button/done":
            return self.reply(page("JS遷移のゴール", "<p>実ブラウザ（またはURL直叩き）でしか来られないページ。</p>",
                "ちなみにJSを読んでURLを直接GETすれば到達はできる。ただし「ボタンが正しく動くか」のテストにはなっていない点に注意。"), sid=sid)

        # 5. Basic認証
        if path == "/basic":
            auth = self.headers.get("Authorization", "")
            expected = "Basic " + base64.b64encode(f"{USER}:{PASS}".encode()).decode()
            if auth != expected:
                return self.reply(page("401", "<p>認証が必要です</p>"), 401,
                                  headers={"WWW-Authenticate": 'Basic realm="QA Playground"'}, sid=sid)
            return self.reply(page("Basic認証OK", "<p>Basic認証を通過しました 🎉</p>",
                "requestsなら <code>requests.get(url, auth=('qa', 'qa123'))</code> の1行。認証なしだと401が返ることの確認もセットでテストする。"), sid=sid)

        # 6. セッションログイン
        if path == "/login":
            return self.reply(page("ログイン", f"""
<form method="post" action="/login">
  <input type="hidden" name="csrf_token" value="{sess['csrf']}">
  <p>ユーザー名: <input type="text" name="username"></p>
  <p>パスワード: <input type="password" name="password"></p>
  <button type="submit">ログイン</button>
</form>""",
                "qa / qa123 でログインすると <code>/secret</code> に入れる。Cookieのセッション維持は requests.Session() が自動でやってくれる。"), sid=sid)
        if path == "/secret":
            if not sess["logged_in"]:
                return self.reply(page("403", '<p>ログインが必要です。<a href="/login">ログインへ</a></p>',
                    "未ログインで保護ページに来ると403。『ログインしていない状態では見えないこと』の確認も大事な認証テスト。"), 403, sid=sid)
            return self.reply(page("会員ページ", "<p>ログイン済みの人だけが見えるページ 🎉</p>",
                "ログイン後にこのページが200で見えること＋ログアウト/未ログインだと403になること、の両方でワンセット。"), sid=sid)

        # 7. エラーステータス
        if path == "/status/404":
            return self.reply(page("404", "<p>存在しないページの動作確認用。</p>"), 404, sid=sid)
        if path == "/status/500":
            return self.reply(page("500", "<p>サーバーエラーの動作確認用。</p>"), 500, sid=sid)

        # 8. 遅いページ
        if path == "/slow":
            time.sleep(3)
            return self.reply(page("遅いページ", "<p>3秒かけて返しました。</p>",
                "requestsの<code>timeout=</code>を3秒未満にすると失敗する。タイムアウトを設定しないと永久に待つ事故があるので、自動テストでは必ず指定する。"), sid=sid)

        return self.reply(page("404", "<p>ページが見つかりません</p>"), 404, sid=sid)

    # ---------- POST ----------
    def do_POST(self):
        sid, sess = self.get_session()
        length = int(self.headers.get("Content-Length", 0))
        data = dict(urllib.parse.parse_qsl(self.rfile.read(length).decode()))

        if data.get("csrf_token") != sess["csrf"]:
            return self.reply(page("400", "<p>CSRFトークンが不正です（hiddenを送り忘れていませんか？）</p>"), 400, sid=sid)

        if self.path == "/form":
            return self.reply(b"", 303, location="/form/done", sid=sid)

        if self.path == "/login":
            if data.get("username") == USER and data.get("password") == PASS:
                sess["logged_in"] = True
                return self.reply(b"", 303, location="/secret", sid=sid)
            return self.reply(page("ログイン失敗", "<p>ユーザー名かパスワードが違います</p>"), 401, sid=sid)

        return self.reply(page("404", ""), 404, sid=sid)

    def log_message(self, fmt, *args):
        print(f"[qa-playground] {args[0]} -> {args[1]}")


if __name__ == "__main__":
    print(f"QA Playground 起動: http://localhost:{PORT}/  (認証は qa / qa123)")
    http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
