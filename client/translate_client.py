#!/usr/bin/env python3
"""テキストファイルから翻訳依頼を発行するCLIクライアント"""

import argparse
import json
import sys
import urllib.parse
import urllib.request
import urllib.error


def parse_term(value: str) -> dict:
    """'原語=訳語' 形式の文字列を {"source", "target"} に変換する"""
    if "=" not in value:
        raise argparse.ArgumentTypeError(f"'原語=訳語' の形式で指定してください: {value}")
    source, target = value.split("=", 1)
    source, target = source.strip(), target.strip()
    if not source or not target:
        raise argparse.ArgumentTypeError(f"原語と訳語の両方が必要です: {value}")
    return {"source": source, "target": target}


def load_glossary_file(path: str) -> list[dict]:
    """用語集ファイルを読み込む。
    - .json: [{"source": 原語, "target": 訳語}, ...] または {原語: 訳語, ...}
    - それ以外: 1行1組のタブ区切り（原語<TAB>訳語）。空行と '#' で始まる行は無視する"""
    with open(path, "r", encoding="utf-8") as f:
        if path.lower().endswith(".json"):
            data = json.load(f)
            if isinstance(data, dict):
                return [{"source": k, "target": v} for k, v in data.items()]
            if isinstance(data, list):
                return data
            raise ValueError("JSONはリストまたはオブジェクトである必要があります")
        entries = []
        for lineno, line in enumerate(f, 1):
            line = line.rstrip("\r\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
                raise ValueError(f"{lineno}行目: '原語<TAB>訳語' の形式ではありません: {line}")
            entries.append({"source": parts[0].strip(), "target": parts[1].strip()})
        return entries


def main():
    parser = argparse.ArgumentParser(
        description="テキストファイルを読み込み、翻訳APIに依頼を送信する"
    )
    parser.add_argument(
        "file_path",
        nargs="?",
        default=None,
        help="原文テキストファイルのパス（'-'で標準入力から読み込み）。--fetch-url を使うときは指定しない",
    )
    parser.add_argument(
        "--fetch-url",
        default=None,
        metavar="URL",
        help="原文のURL。指定すると、本文は送らずURLだけを送り、ページの取得と翻訳をサーバー側に任せる（/enqueue）",
    )
    parser.add_argument("--title", default=None, help="作品タイトル（ファイル指定時は必須。--fetch-url では省略するとページから取得）")
    parser.add_argument("--author", default=None, help="著者名（ファイル指定時は必須。--fetch-url では省略可）")
    parser.add_argument("--url", default=None, help="元のURL（ファイル指定時の参照用。--fetch-url とは同時に指定できない）")
    parser.add_argument("--synopsis", default=None, help="あらすじ")
    parser.add_argument(
        "--term",
        action="append",
        type=parse_term,
        default=[],
        metavar="原語=訳語",
        help="原語と訳語の対応（複数回指定可）。例: --term 'Harry=ハリー'",
    )
    parser.add_argument(
        "--glossary",
        default=None,
        metavar="FILE",
        help="用語集ファイル（.json、またはタブ区切りの '原語<TAB>訳語' テキスト）",
    )
    parser.add_argument(
        "--api-url",
        default="http://pgx.home.arpa:5001",
        help="APIサーバーのURL (デフォルト: http://pgx.home.arpa:5001)",
    )
    args = parser.parse_args()

    # 入力の組み合わせを確認する
    if args.fetch_url is not None:
        if args.file_path is not None:
            parser.error("--fetch-url とファイルパスは同時に指定できません")
        if args.url is not None:
            parser.error("--fetch-url と --url は同時に指定できません")
        if not urllib.parse.urlparse(args.fetch_url).scheme in ("http", "https"):
            parser.error("--fetch-url には http:// または https:// で始まるURLを指定してください")
    else:
        if args.file_path is None:
            parser.error("ファイルパスか --fetch-url のどちらかを指定してください")
        if not args.title or not args.author:
            parser.error("ファイルを指定するときは --title と --author が必要です")

    # テキストを読み込む（URL指定のときは本文を送らない）
    content = None
    if args.fetch_url is None:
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

    # 用語集を構築（ファイル → --term の順。同じ原語は後から指定したものを優先）
    glossary = []
    if args.glossary is not None:
        try:
            glossary.extend(load_glossary_file(args.glossary))
        except FileNotFoundError:
            print(f"エラー: 用語集ファイルが見つかりません: {args.glossary}", file=sys.stderr)
            sys.exit(1)
        except (ValueError, json.JSONDecodeError) as e:
            print(f"エラー: 用語集ファイルの読み込みに失敗しました: {e}", file=sys.stderr)
            sys.exit(1)
    glossary.extend(args.term)
    merged = {}
    for entry in glossary:
        merged[entry.get("source") if isinstance(entry, dict) else id(entry)] = entry
    glossary = list(merged.values())

    # リクエストボディを構築
    if args.fetch_url is not None:
        payload = {"url": args.fetch_url}
        if args.title:
            payload["title"] = args.title
        if args.author:
            payload["author"] = args.author
        endpoint_path = "/enqueue"
    else:
        payload = {
            "content": content,
            "title": args.title,
            "author": args.author,
        }
        if args.url is not None:
            payload["url"] = args.url
        endpoint_path = "/enqueue-raw"
    if args.synopsis is not None:
        payload["synopsis"] = args.synopsis
    if glossary:
        payload["glossary"] = glossary

    # APIに送信
    endpoint = f"{args.api_url.rstrip('/')}{endpoint_path}"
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
    if glossary:
        print(f"  glossary: {len(glossary)}件")


if __name__ == "__main__":
    main()
