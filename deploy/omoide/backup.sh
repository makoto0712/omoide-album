#!/usr/bin/env bash
# 思い出アルバム バックアップ（毎日 cron で実行する想定）
#  1. データベースを backups/db-日時.dump に書き出す（BACKUP_KEEP_DAYS 日より古いものは消す）
#  2. BACKUP_REMOTE（rclone のリモート:バケット）が設定されていれば、
#     DB の書き出しと media_files（写真・動画）を送る。消えたファイルは deleted/日時/ に退避する
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$APP_DIR"
# .env から必要な項目だけ読む（実行時に環境変数で指定した値が優先）
env_get() { [ -f .env ] && grep -E "^$1=" .env | tail -1 | cut -d= -f2- || true; }
BACKUP_DIR="${BACKUP_DIR-$(env_get BACKUP_DIR)}"
BACKUP_KEEP_DAYS="${BACKUP_KEEP_DAYS-$(env_get BACKUP_KEEP_DAYS)}"
BACKUP_REMOTE="${BACKUP_REMOTE-$(env_get BACKUP_REMOTE)}"

BACKUP_DIR="${BACKUP_DIR:-$APP_DIR/backups}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
REMOTE="${BACKUP_REMOTE:-}"
TS="$(date +%Y%m%d-%H%M%S)"

mkdir -p "$BACKUP_DIR"
echo "[$(date '+%F %T')] DB を書き出しています"
docker compose exec -T db pg_dump -U mediacms -d mediacms --format=custom > "$BACKUP_DIR/db-$TS.dump.tmp"
mv "$BACKUP_DIR/db-$TS.dump.tmp" "$BACKUP_DIR/db-$TS.dump"
find "$BACKUP_DIR" -name 'db-*.dump' -mtime +"$KEEP_DAYS" -delete
echo "[$(date '+%F %T')] DB: $BACKUP_DIR/db-$TS.dump ($(du -h "$BACKUP_DIR/db-$TS.dump" | cut -f1))"

if [ -n "$REMOTE" ]; then
  echo "[$(date '+%F %T')] $REMOTE へ送っています"
  rclone copy "$BACKUP_DIR" "$REMOTE/db" --include 'db-*.dump'
  rclone sync media_files "$REMOTE/media_files" \
    --exclude 'tmp/**' --exclude 'chunks/**' \
    --backup-dir "$REMOTE/deleted/$TS" --transfers 4
  echo "[$(date '+%F %T')] 送信完了"
else
  echo "BACKUP_REMOTE が未設定なので、外部への送信はしていません"
fi
