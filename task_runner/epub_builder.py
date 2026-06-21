import logging
import os
import shutil
import sqlite3
import subprocess
import tempfile
import zipfile

import requests
from tinydb import TinyDB

import markdown as markdown_module
import sender as sender_module

logger = logging.getLogger("epub_builder")


def _download_image(image_url: str, temp_dir: str):
    """指定URLから画像をダウンロードし、temp_dirに保存。保存したファイルパスを返す。"""
    try:
        image_response = requests.get(image_url, timeout=30)
        image_response.raise_for_status()
        content_type = image_response.headers.get('content-type', '')
        if 'jpeg' in content_type or 'jpg' in content_type:
            extension = '.jpg'
        elif 'png' in content_type:
            extension = '.png'
        else:
            extension = '.jpg'
        image_path = os.path.join(temp_dir, f"random_image{extension}")
        with open(image_path, 'wb') as f:
            f.write(image_response.content)
        logger.info(f"画像を保存しました: {image_path}")
        return image_path
    except Exception as e:
        logger.error(f"画像のダウンロードに失敗しました: {e}")
        return None


def _patch_epub_writing_mode(epub_path: str) -> None:
    """EPUBのEPUB/content.opfにprimary-writing-modeメタタグを挿入する"""
    temp_epub_path = epub_path + '.tmp'
    opf_target = 'EPUB/content.opf'
    patched = False
    with zipfile.ZipFile(epub_path, 'r') as zin:
        names = zin.namelist()
        with zipfile.ZipFile(temp_epub_path, 'w') as zout:
            if 'mimetype' in names:
                zout.writestr(
                    zin.getinfo('mimetype'),
                    zin.read('mimetype'),
                    compress_type=zipfile.ZIP_STORED,
                )
            for item in zin.infolist():
                if item.filename == 'mimetype':
                    continue
                data = zin.read(item.filename)
                if item.filename == opf_target:
                    content = data.decode('utf-8')
                    meta_tag = '<meta name="primary-writing-mode" content="horizontal-rl"/>'
                    content = content.replace('</metadata>', f'    {meta_tag}\n  </metadata>', 1)
                    data = content.encode('utf-8')
                    patched = True
                    logger.info("content.opfにprimary-writing-modeを挿入しました")
                zout.writestr(item, data)
    if not patched:
        logger.warning(f"{opf_target} が見つからなかったためパッチをスキップしました")
    os.replace(temp_epub_path, epub_path)


def generate_and_send_epub(
    task_id: str,
    database_path: str,
    tinydb_path: str,
    mail_to: str,
    mail_from: str = "sender@example.com",
) -> None:
    """翻訳済みタスクのePubを生成してKindleにメール送信する"""
    conn = sqlite3.connect(database_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    result = cursor.execute(
        "SELECT tq.title as title, tq.author AS author_name FROM task_queue tq WHERE tq.task_id = ?",
        (task_id,),
    ).fetchone()
    cursor.close()
    conn.close()

    if not result:
        raise ValueError(f"Task not found: {task_id}")

    title = result['title']
    author_name = result['author_name']

    script_dir = os.path.dirname(os.path.abspath(__file__))
    css_file = os.path.join(script_dir, 'epub.css')
    font_file = os.path.join('fonts', 'NotoSerifJP-VariableFont_wght.ttf')

    temp_dir = tempfile.mkdtemp()
    try:
        jsondb = TinyDB(tinydb_path)
        file_path = markdown_module.write_markdown_from_translated(task_id, jsondb, output_dir=temp_dir)

        image_path = _download_image('https://picsum.photos/768/1024', temp_dir)

        epub_path = os.path.join(temp_dir, f"{title}.epub")
        cmdline = [
            "pandoc", "-f", "markdown", file_path, "-o", epub_path,
            "--resource-path=.:fonts",
            "--embed-resources=true",
            f"--epub-embed-font={font_file}",
            "--split-level=1",
            "--metadata", f"title=\"{title}\"",
            "--metadata", "lang=ja-JP",
            "--metadata", f"author=\"{author_name}\"",
            "--metadata", "page-progression-direction=rtl",
            "--css", css_file,
        ]
        if image_path:
            cmdline.extend(["--epub-cover-image", image_path])

        logger.debug(f"Running: {' '.join(cmdline)}")
        subprocess.run(cmdline, check=True, cwd=script_dir)
        logger.info(f"ePubファイルを生成しました: {epub_path}")

        _patch_epub_writing_mode(epub_path)

        sender_module.send_email(mail_to, epub_path, mail_from)
        logger.info(f"ePubをメール送信しました: task_id={task_id}, to={mail_to}")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
