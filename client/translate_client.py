#!/usr/bin/env python3
"""テキストファイルから翻訳依頼を発行するCLIクライアント"""

import argparse
import json
import sys
import urllib.request
import urllib.error


def main():
    parser = argparse.ArgumentParser(
        description="テキストファイルを読み込み、翻訳APIに依頼を送信する"
    )
    parser.add_argument("file_path", help="原文テキストファイルのパス（'-'で標準入力から読み込み）")
    parser.add_argument("--title", required=True, help="作品タイトル")
    parser.add_argument("--author", required=True, help="著者名")
    parser.add_argument("--url", default=None, help="元のURL")
    parser.add_argument("--synopsis", default=None, help="あらすじ")
    parser.add_argument(
        "--api-url",
        default="http://localhost:5001",
        help="APIサーバーのURL (デフォルト: http://localhost:5001)",
    )
    args = parser.parse_args()

    # テキストを読み込む
    try:
        if args.file_path == "-":
            content = sys.stdin.read()
        else:
            with open(args.file_path, "r", encoding="utf-8") as f:
                content = f.read()
    except FileNotFoundError:
        print(f"エラー: ファイルが見つかりません: {args.file_path}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"エラー: 読み込みに失敗しました: {e}", file=sys.stderr)
        sys.exit(1)

    if not content.strip():
        print("エラー: 入力が空です", file=sys.stderr)
        sys.exit(1)

    # リクエストボディを構築
    payload = {
        "content": content,
        "title": args.title,
        "author": args.author,
    }
    if args.url is not None:
        payload["url"] = args.url
    if args.synopsis is not None:
        payload["synopsis"] = args.synopsis

    # APIに送信
    endpoint = f"{args.api_url.rstrip('/')}/enqueue-raw"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req) as resp:
            result = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        print(f"エラー: APIリクエスト失敗 (HTTP {e.code}): {body}", file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as e:
        print(f"エラー: APIサーバーに接続できません: {e.reason}", file=sys.stderr)
        sys.exit(1)

    print(f"翻訳依頼を送信しました")
    print(f"  task_id:  {result.get('task_id')}")
    print(f"  nickname: {result.get('nickname')}")


if __name__ == "__main__":
    main()
