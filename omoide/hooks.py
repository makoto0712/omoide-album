"""MediaCMS から呼ばれる処理。"""

import logging
import os

from django.conf import settings

from . import imaging
from .geo import save_location
from .privacy import strip_file

logger = logging.getLogger(__name__)


def _set_media_file(media, new_path):
    """元ファイルを差し替えたとき (HEIC → PNG) に、Media のファイル名とサイズを更新する。
    Media.save() を呼ぶと media_init がもう一度走るので、update() で直接書き換える。"""
    from files.models import Media

    name = os.path.relpath(new_path, settings.MEDIA_ROOT)
    media.media_file.name = name
    media._Media__original_media_file = media.media_file
    size = os.path.getsize(new_path)
    Media.objects.filter(pk=media.pk).update(media_file=name, size=size)


def prepare_original(media):
    """撮影場所・日時を保存し、元ファイルのメタデータを削除して、拡大表示用 JPEG を作る。

    メタデータを削除できたら True。消せなかった場合は False を返し、呼び出し側で非公開にする。
    """
    save_location(media)
    new_path = strip_file(media)
    if new_path is None:
        return False
    if new_path != media.media_file.path:
        _set_media_file(media, new_path)
    if media.media_type == "image":
        try:
            if new_path.lower().endswith((".jpg", ".jpeg")):
                imaging.remove_display(new_path)  # JPEG は元ファイルをそのまま表示する
            else:
                imaging.make_display_jpeg(new_path)
        except Exception:
            logger.exception("omoide: failed to make display JPEG for %s", new_path)
    return True


# 互換のため（以前の名前）
def strip_media_metadata(media):
    return strip_file(media) is not None
