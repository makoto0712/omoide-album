"""投稿済みの写真・動画から位置情報などのメタデータを削除する。

使い方:
    python manage.py strip_existing_metadata            # 全件
    python manage.py strip_existing_metadata --dry-run  # 対象の確認だけ
"""

from django.core.management.base import BaseCommand

from files.models import Media
from omoide.geo import save_location
from omoide.privacy import strip_media_metadata


class Command(BaseCommand):
    help = "投稿済みの写真・動画から位置情報などのメタデータを削除する"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        qs = Media.objects.filter(media_type__in=["image", "video"]).order_by("id")
        ok = failed = 0
        for media in qs.iterator():
            if options["dry_run"]:
                self.stdout.write(f"{media.friendly_token} {media.media_type} {media.title}")
                continue
            save_location(media)
            if strip_media_metadata(media):
                ok += 1
                if media.media_type == "image":
                    media.set_thumbnail(force=True)  # 向きを直した写真からサムネイルを作り直す
            else:
                failed += 1
                if media.state != "private":
                    media.state = "private"
                    media.save(update_fields=["state", "listable"])
                self.stdout.write(self.style.WARNING(f"処理できないため非公開: {media.friendly_token} {media.title}"))
        if not options["dry_run"]:
            self.stdout.write(self.style.SUCCESS(f"完了: 成功 {ok} 件 / 失敗 {failed} 件"))
