#!/usr/bin/env bash
# 思い出アルバム 復元（新しいサーバーで、手順書の「復元」の流れに沿って使う）
#   ./deploy/omoide/restore.sh backups/db-20260101-031500.dump
# 写真・動画は事前に rclone で media_files/ に戻しておくこと。
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$APP_DIR"
DUMP="${1:?使い方: restore.sh <db-....dump>}"

read -r -p "データベースを $DUMP の内容で置き換えます。よろしいですか？ [yes/NO] " ans
[ "$ans" = "yes" ] || { echo "中止しました"; exit 1; }

docker compose stop web celery_worker celery_beat
docker compose exec -T db pg_restore -U mediacms -d mediacms --clean --if-exists --no-owner < "$DUMP"
docker compose up -d
echo "復元しました。サイトを開いて確認してください。"
