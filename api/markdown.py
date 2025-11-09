import os
import re
from tinydb import TinyDB, Query
from typing import Optional

def write_markdown_from_translated(task_id: str, tinydb, output_dir: str = None) -> str:
    """
    TinyDBの指定task_idのtranslated配列をMarkdown形式でファイル出力する。
    originalは```で囲み、translatedはそのまま書き出し。
    ファイル名は<task_id>.json。
    出力先ディレクトリをoutput_dirで指定可能。
    """
    db = tinydb
    Task = Query()
    result = db.get(Task.task_id == task_id)
    if not result or 'translations' not in result:
        raise Exception(f"No translated data found for task_id={task_id}")
    db.close()
    md_content =  markdown_from_list(result, output_dir)
    filename = f"{task_id}.md"
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        filepath = os.path.join(output_dir, filename)
    else:
        filepath = filename
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(md_content)
    return filepath


def markdown_from_list(translated_list: dict[str, str | list[dict[str,str]]],output_dir: Optional[str] = None) -> str:
    """
    translated_listのtranslated配列をMarkdown形式で文字列として返す。
    originalは脚注で、translatedはそのまま書き出し。
    """
    translations = translated_list['translations']
    lines = []
    for index, item in enumerate(translations):
        translated = item['translation'] if type(item) is dict and 'translation' in item else ''
        # 文字列の先頭の空白文字を取り除く
        translated = translated.lstrip()

        lines.append(f"[^{index}]" + translated)
        lines.append("")

    for index, item in enumerate(translations):
        original = item['original'] if type(item) is dict and 'original' in item else ''
        # 複数の改行文字を1つの改行文字に変換
        original = re.sub(r'\n+', '\n', original)
        #original = '\n'.join(original.split('\n'))
        lines.append(f"[^{index}]:{original}")

    return '\n'.join(lines)

