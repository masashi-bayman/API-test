#!/usr/bin/env python3
"""ただの遷移確認スクリプト（GETのみ・BeautifulSoup不要の一番簡単な形）。

各ページに順番にアクセスして、
  - ステータスコードが期待どおりか
  - （リダイレクト後の）最終URLが期待どおりか
  - ページ内に期待する文字列があるか
を確認する。ログイン不要・リンクをたどるだけのサイト監視ならこれで足りる。

使い方:  python3 check_pages.py
CHECKS のリストを自分のサイトに合わせて書き換えるだけ。
終了コード: 全部OK=0 / 1つでもNG=1
"""

import sys

import requests

BASE = "http://localhost:8901"
TIMEOUT = 10  # 秒。必ず設定する（設定しないと応答がないとき永久に待つ）

# ---------------------------------------------------------------------------
# チェック内容: ここを自分のサイトに合わせて書き換える
#   url          ... アクセスするURL
#   status       ... 期待するステータスコード（省略時 200）
#   final_url    ... リダイレクト後に到達しているはずのURL（省略可）
#   text         ... ページ内にあるはずの文字列（省略可）
#   auth         ... Basic認証 ("ユーザー", "パスワード")（省略可）
# ---------------------------------------------------------------------------
CHECKS = [
    # 1. ただのリンク遷移: 各ページが200で、期待した文言が表示されている
    {"url": f"{BASE}/nav/a", "text": "最初のページ"},
    {"url": f"{BASE}/nav/b", "text": "2番目"},
    {"url": f"{BASE}/nav/c", "text": "ゴール"},

    # 2. リダイレクト: 開始URLにアクセスすると最終的に /redirect/final に到達する
    {"url": f"{BASE}/redirect/start", "final_url": f"{BASE}/redirect/final", "text": "到達"},

    # 3. 異常系: エラーページがちゃんとエラーを返すことの確認
    {"url": f"{BASE}/status/404", "status": 404},
    {"url": f"{BASE}/status/500", "status": 500},

    # 4. 認証確認: Basic認証は「なしだと401」「ありだと200」の両方を見る
    {"url": f"{BASE}/basic", "status": 401},
    {"url": f"{BASE}/basic", "auth": ("qa", "qa123"), "text": "通過"},

    # 5. ログインが必要なページは「未ログインだと403」であること
    {"url": f"{BASE}/secret", "status": 403},
]


def run_check(session, check):
    """1件チェックして (成功か, 詳細メッセージ) を返す。"""
    url = check["url"]
    try:
        resp = session.get(url, timeout=TIMEOUT, auth=check.get("auth"))
    except requests.RequestException as e:
        return False, f"アクセス失敗: {e}"

    expected_status = check.get("status", 200)
    if resp.status_code != expected_status:
        return False, f"ステータス不一致: 期待={expected_status} 実際={resp.status_code}"

    if "final_url" in check and resp.url != check["final_url"]:
        return False, f"最終URL不一致: 期待={check['final_url']} 実際={resp.url}"

    if "text" in check and check["text"] not in resp.text:
        return False, f"文字列が見つからない: 「{check['text']}」"

    detail = f"status={resp.status_code}"
    if resp.history:
        detail += f" (リダイレクト{len(resp.history)}回)"
    return True, detail


def main():
    session = requests.Session()
    session.headers["User-Agent"] = "check-pages/0.1"
    failed = 0
    for i, check in enumerate(CHECKS, 1):
        ok, detail = run_check(session, check)
        mark = "✅" if ok else "❌"
        label = check["url"] + (" [Basic認証あり]" if check.get("auth") else "")
        print(f"{mark} {i:2d}. {label}  {detail}")
        if not ok:
            failed += 1
    print(f"\n結果: {len(CHECKS) - failed}/{len(CHECKS)} OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
