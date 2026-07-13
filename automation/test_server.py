#!/usr/bin/env python3
"""auto_flow.py の動作確認用モックサイト（標準ライブラリのみ・依存なし）。

本物のサイトと同じ流れを再現する:
  /login   ログインフォーム（CSRFトークン付き）
  /mypage  ログイン後ページ。「予約する」ボタン
  /confirm 確認ページ。「確定する」ボタン
  /auth2   再認証ページ（パスワード再入力）
  /done    完了ページ

起動:  python3 test_server.py   (ポート8900)
ログイン情報:  user / secret123
"""

import http.cookies
import http.server
import secrets
import urllib.parse

PORT = 8900
USERNAME = "user"
PASSWORD = "secret123"

sessions = {}  # sid -> {"logged_in": bool, "csrf": str, "step": str}


def page(title, body):
    return f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><title>{title}</title></head>
<body><h1>{title}</h1>{body}</body></html>""".encode()


class Handler(http.server.BaseHTTPRequestHandler):
    # ---- セッション管理 ----
    def get_session(self):
        cookie = http.cookies.SimpleCookie(self.headers.get("Cookie", ""))
        sid = cookie["sid"].value if "sid" in cookie else None
        if sid and sid in sessions:
            return sid, sessions[sid]
        sid = secrets.token_hex(16)
        sessions[sid] = {"logged_in": False, "csrf": secrets.token_hex(8), "step": ""}
        return sid, sessions[sid]

    def reply(self, body, status=200, location=None, sid=None):
        self.send_response(status)
        if sid:
            self.send_header("Set-Cookie", f"sid={sid}; Path=/; HttpOnly")
        if location:
            self.send_header("Location", location)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def form_body(self):
        length = int(self.headers.get("Content-Length", 0))
        return dict(urllib.parse.parse_qsl(self.rfile.read(length).decode()))

    # ---- GET ----
    def do_GET(self):
        sid, sess = self.get_session()
        path = self.path.split("?")[0]

        if path == "/login":
            body = page("ログイン", f"""
<form method="post" action="/login">
  <input type="hidden" name="csrf_token" value="{sess['csrf']}">
  <p>ユーザー名 <input type="text" name="username"></p>
  <p>パスワード <input type="password" name="password"></p>
  <button type="submit">ログイン</button>
</form>""")
            return self.reply(body, sid=sid)

        if not sess["logged_in"]:
            return self.reply(page("要ログイン", '<a href="/login">ログインしてください</a>'), 403, sid=sid)

        if path == "/mypage":
            body = page("マイページ", f"""
<p>ようこそ。</p>
<form method="post" action="/reserve">
  <input type="hidden" name="csrf_token" value="{sess['csrf']}">
  <button type="submit" name="reserve" value="1">予約する</button>
</form>""")
            return self.reply(body, sid=sid)

        if path == "/confirm" and sess["step"] == "reserved":
            body = page("確認", f"""
<p>この内容で確定しますか？</p>
<form method="post" action="/finalize">
  <input type="hidden" name="csrf_token" value="{sess['csrf']}">
  <button type="submit" name="finalize" value="1">確定する</button>
</form>""")
            return self.reply(body, sid=sid)

        if path == "/auth2" and sess["step"] == "finalized":
            body = page("再認証", f"""
<p>確定にはパスワードの再入力が必要です。</p>
<form method="post" action="/auth2">
  <input type="hidden" name="csrf_token" value="{sess['csrf']}">
  <p>パスワード <input type="password" name="password"></p>
  <button type="submit">認証する</button>
</form>""")
            return self.reply(body, sid=sid)

        if path == "/done" and sess["step"] == "done":
            return self.reply(page("完了", "<p>すべての手続きが完了しました 🎉</p>"), sid=sid)

        self.reply(page("404", "<p>ページがないか、手順どおりに進んでいません</p>"), 404, sid=sid)

    # ---- POST ----
    def do_POST(self):
        sid, sess = self.get_session()
        data = self.form_body()

        # CSRFトークン検証（本物のサイト同様、hiddenを送り忘れると失敗する）
        if data.get("csrf_token") != sess["csrf"]:
            return self.reply(page("エラー", "<p>CSRFトークンが不正です</p>"), 400, sid=sid)

        if self.path == "/login":
            if data.get("username") == USERNAME and data.get("password") == PASSWORD:
                sess["logged_in"] = True
                return self.reply(b"", 303, location="/mypage", sid=sid)
            return self.reply(page("ログイン失敗", "<p>ユーザー名かパスワードが違います</p>"), 401, sid=sid)

        if not sess["logged_in"]:
            return self.reply(page("要ログイン", ""), 403, sid=sid)

        if self.path == "/reserve" and data.get("reserve"):
            sess["step"] = "reserved"
            return self.reply(b"", 303, location="/confirm", sid=sid)

        if self.path == "/finalize" and data.get("finalize") and sess["step"] == "reserved":
            sess["step"] = "finalized"
            return self.reply(b"", 303, location="/auth2", sid=sid)

        if self.path == "/auth2" and sess["step"] == "finalized":
            if data.get("password") == PASSWORD:
                sess["step"] = "done"
                return self.reply(b"", 303, location="/done", sid=sid)
            return self.reply(page("再認証失敗", "<p>パスワードが違います</p>"), 401, sid=sid)

        self.reply(page("404", ""), 404, sid=sid)

    def log_message(self, fmt, *args):
        print(f"[mock] {args[0]} -> {args[1]}")


if __name__ == "__main__":
    print(f"モックサイト起動: http://localhost:{PORT}/login (user / secret123)")
    http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
