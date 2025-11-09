#!/bin/bash

# データベース初期化スクリプト

echo "データベースを初期化しています..."

# データディレクトリに移動
cd "$(dirname "$0")/data"

# SQLiteデータベースが存在しない場合のみ作成
if [ ! -f "database.db" ]; then
    echo "SQLiteデータベースを作成しています..."
    sqlite3 database.db < ../api/task_ddl.sql
    echo "SQLiteデータベースが作成されました: data/database.db"
else
    echo "SQLiteデータベースは既に存在します: data/database.db"
fi

# JSONデータベースファイルが存在しない場合のみ作成
if [ ! -f "database.json" ]; then
    echo "JSONデータベースファイルを作成しています..."
    echo "{}" > database.json
    echo "JSONデータベースファイルが作成されました: data/database.json"
else
    echo "JSONデータベースファイルは既に存在します: data/database.json"
fi

echo "データベース初期化完了！"