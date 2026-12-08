"""動画を変換する画質の上限を、エンコードプロファイルの有効/無効に反映する。

上限は環境変数 OMOIDE_MAX_RESOLUTION（既定 720）。起動のたびに prestart.sh から呼ばれる。
対象は H.264 の画質別プロファイルだけ（VP9/H.265/プレビューには触らない）。
上限以下を有効、上限を超えるものを無効にする。
"""

import os

from django.core.management.base import BaseCommand

from files.models import EncodeProfile


class Command(BaseCommand):
    help = "動画の変換画質の上限（OMOIDE_MAX_RESOLUTION、既定 720）をプロファイルに反映する"

    def add_arguments(self, parser):
        parser.add_argument("--max", type=int, default=None, help="上限（例: 720, 1080）")

    def handle(self, *args, **options):
        limit = options["max"] or int(os.getenv("OMOIDE_MAX_RESOLUTION", "720"))
        changed = []
        for p in EncodeProfile.objects.filter(codec="h264", resolution__isnull=False):
            want = p.resolution <= limit
            if p.active != want:
                p.active = want
                p.save(update_fields=["active"])
                changed.append(f"{p.name}={'有効' if want else '無効'}")
        active = list(EncodeProfile.objects.filter(codec="h264", active=True).order_by("resolution").values_list("resolution", flat=True))
        self.stdout.write(f"動画の変換上限 {limit}p: 有効な画質 {active}" + (f"（変更: {', '.join(changed)}）" if changed else ""))
