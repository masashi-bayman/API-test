#!/usr/bin/env python3
"""自分のサイトに ログイン → ボタン1 → ボタン2 → 再認証 の流れを自動実行するスクリプト。

仕組み:
  requests  ... Cookie を保持したままHTTPアクセス（ログインセッション維持）
  BeautifulSoup ... ページのHTMLを解析して「ボタンが属するフォーム」を見つける

「ボタンをタップ」は、実際には
  1. BeautifulSoup でボタンとその親フォームを探す
  2. フォーム内の hidden 入力（CSRFトークン等）を全部集める
  3. フォームの action へ POST する
という動きで再現している。JavaScriptで動くボタンには使えない点に注意
（その場合は Playwright / Selenium が必要）。

使い方:
  SITE_USERNAME=xxx SITE_PASSWORD=yyy python3 auto_flow.py

設定は下の CONFIG セクションを自分のサイトに合わせて書き換える。
終了コード: 成功=0 / 失敗=1（cronでの監視や通知に使える）
"""

import logging
import os
import sys
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

# ---------------------------------------------------------------------------
# CONFIG: ここを自分のサイトに合わせて書き換える
# ---------------------------------------------------------------------------

# 対象サイトのベースURL（環境変数で上書き可能）
BASE_URL = os.environ.get("TARGET_BASE_URL", "http://localhost:8900")

# ログイン情報は環境変数から渡す（スクリプトに直書きしない）
USERNAME = os.environ.get("SITE_USERNAME", "")
PASSWORD = os.environ.get("SITE_PASSWORD", "")

LOGIN_PAGE = "/login"                    # ログインフォームがあるページ
LOGIN_USER_FIELD = "username"            # ユーザー名の input name
LOGIN_PASS_FIELD = "password"            # パスワードの input name
AFTER_LOGIN_URL = "/mypage"              # ログイン成功後に到達するはずのURL

BUTTON1_SELECTOR = 'button[name="reserve"]'   # 1つ目に押すボタン（CSSセレクタ）
AFTER_BUTTON1_URL = "/confirm"                # ボタン1の後に到達するはずのURL

BUTTON2_SELECTOR = 'button[name="finalize"]'  # 2つ目に押すボタン
AFTER_BUTTON2_URL = "/auth2"                  # ボタン2の後に到達するはずのURL（再認証ページ）

REAUTH_PASS_FIELD = "password"           # 再認証フォームのパスワード input name
AFTER_REAUTH_URL = "/done"               # 再認証後に到達するはずのURL

TIMEOUT = 15  # 各リクエストのタイムアウト秒

# ---------------------------------------------------------------------------

log = logging.getLogger("auto_flow")


def build_form_data(form, extra=None, submit_button=None):
    """フォーム内の input / textarea / select を集めて送信データを作る。

    hidden のCSRFトークンなどを取りこぼさないことが目的。
    extra で指定した値（ユーザー名・パスワード等）は上書きされる。
    """
    data = {}
    for inp in form.find_all("input"):
        name = inp.get("name")
        if not name:
            continue
        itype = (inp.get("type") or "text").lower()
        if itype in ("checkbox", "radio"):
            if inp.has_attr("checked"):
                data[name] = inp.get("value", "on")
        elif itype not in ("submit", "button", "image", "file"):
            data[name] = inp.get("value", "")
    for ta in form.find_all("textarea"):
        if ta.get("name"):
            data[ta["name"]] = ta.get_text()
    for sel in form.find_all("select"):
        if not sel.get("name"):
            continue
        opt = sel.find("option", selected=True) or sel.find("option")
        if opt:
            data[sel["name"]] = opt.get("value", opt.get_text())
    # 押したボタン自身が name を持つ場合はそれも送る（サーバー側で分岐に使われる）
    if submit_button is not None and submit_button.get("name"):
        data[submit_button["name"]] = submit_button.get("value", "")
    if extra:
        data.update(extra)
    return data


def submit_form(session, page_url, form, data):
    """フォームの action と method に従って送信する。"""
    action = urljoin(page_url, form.get("action") or page_url)
    method = (form.get("method") or "get").lower()
    log.debug("  %s %s data=%s", method.upper(), action, {k: "***" if "pass" in k else v for k, v in data.items()})
    if method == "post":
        return session.post(action, data=data, timeout=TIMEOUT)
    return session.get(action, params=data, timeout=TIMEOUT)


def click_button(session, resp, selector):
    """ページ内のボタンを探し、その親フォームを送信する（=ボタンタップの再現）。"""
    soup = BeautifulSoup(resp.text, "html.parser")
    button = soup.select_one(selector)
    if button is None:
        raise RuntimeError(f"ボタンが見つかりません: {selector}（ページ: {resp.url}）")
    form = button.find_parent("form")
    if form is None:
        raise RuntimeError(f"ボタン {selector} が属するフォームが見つかりません")
    data = build_form_data(form, submit_button=button)
    return submit_form(session, resp.url, form, data)


def expect_url(resp, expected_path, step_name):
    """遷移先URLが期待どおりか確認する。違ったら例外で中断。"""
    resp.raise_for_status()
    actual = resp.url.replace(BASE_URL, "") or "/"
    if actual.split("?")[0] != expected_path:
        raise RuntimeError(
            f"[{step_name}] 遷移先が期待と違います: 期待={expected_path} 実際={actual}"
        )
    log.info("  OK: %s に到達", expected_path)


def run_flow():
    session = requests.Session()
    session.headers["User-Agent"] = "auto-flow-script/0.1"

    # --- Step 1: ログイン ---
    log.info("Step 1: ログイン (%s%s)", BASE_URL, LOGIN_PAGE)
    resp = session.get(urljoin(BASE_URL, LOGIN_PAGE), timeout=TIMEOUT)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    # パスワード入力を含むフォームをログインフォームとみなす
    pass_input = soup.select_one(f'input[name="{LOGIN_PASS_FIELD}"]')
    if pass_input is None:
        raise RuntimeError("ログインフォームが見つかりません")
    form = pass_input.find_parent("form")
    data = build_form_data(form, extra={LOGIN_USER_FIELD: USERNAME, LOGIN_PASS_FIELD: PASSWORD})
    resp = submit_form(session, resp.url, form, data)
    expect_url(resp, AFTER_LOGIN_URL, "ログイン")

    # --- Step 2: 1つ目のボタン ---
    log.info("Step 2: ボタン1 をタップ (%s)", BUTTON1_SELECTOR)
    resp = click_button(session, resp, BUTTON1_SELECTOR)
    expect_url(resp, AFTER_BUTTON1_URL, "ボタン1")

    # --- Step 3: 2つ目のボタン ---
    log.info("Step 3: ボタン2 をタップ (%s)", BUTTON2_SELECTOR)
    resp = click_button(session, resp, BUTTON2_SELECTOR)
    expect_url(resp, AFTER_BUTTON2_URL, "ボタン2")

    # --- Step 4: 再認証 ---
    log.info("Step 4: 再認証")
    soup = BeautifulSoup(resp.text, "html.parser")
    pass_input = soup.select_one(f'input[name="{REAUTH_PASS_FIELD}"]')
    if pass_input is None:
        raise RuntimeError("再認証フォームが見つかりません")
    form = pass_input.find_parent("form")
    data = build_form_data(form, extra={REAUTH_PASS_FIELD: PASSWORD})
    resp = submit_form(session, resp.url, form, data)
    expect_url(resp, AFTER_REAUTH_URL, "再認証")

    log.info("✅ すべてのステップが完了しました")


def main():
    logging.basicConfig(
        level=logging.DEBUG if os.environ.get("DEBUG") else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    if not USERNAME or not PASSWORD:
        log.error("環境変数 SITE_USERNAME / SITE_PASSWORD を設定してください")
        return 1
    try:
        run_flow()
        return 0
    except Exception as e:
        log.error("❌ 失敗: %s", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
