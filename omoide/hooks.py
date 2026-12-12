"""MediaCMS から呼ばれる処理。"""

import hashlib
import logging
import os

from django.conf import settings

from . import imaging
from .geo import save_location
from .privacy import strip_file

logger = logging.getLogger(__name__)


def _md5(path):
    digest = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _update_file_info(media, new_path):
    """メタデータを削除してファイルの中身が変わったので、Media の記録を新しいファイルに合わせる。

    - ファイル名（HEIC → PNG で拡張子が変わったとき）
    - サイズ（MediaCMS と同じ「1.2MB」の形）
    - md5sum（動画・音声で MediaCMS が記録している場合。動画の分割変換で使われる）
    Media.save() を呼ぶと media_init がもう一度走るので、update() で直接書き換える。"""
    from files.helpers import show_file_size
    from files.models import Media

    fields = {"size": show_file_size(os.path.getsize(new_path))}
    if new_path != media.media_file.path:
        name = os.path.relpath(new_path, settings.MEDIA_ROOT)
        media.media_file.name = name
        media._Media__original_media_file = media.media_file
        fields["media_file"] = name
    if media.md5sum:
        fields["md5sum"] = _md5(new_path)
    for key, value in fields.items():
        if key != "media_file":
            setattr(media, key, value)
    Media.objects.filter(pk=media.pk).update(**fields)


def prepare_original(media):
    """撮影場所・日時を保存し、元ファイルのメタデータを削除して、拡大表示用 JPEG を作る。

    メタデータを削除できたら True。消せなかった場合は False を返し、呼び出し側で非公開にする。
    """
    save_location(media)
    new_path = strip_file(media)
    if new_path is None:
        return False
    _update_file_info(media, new_path)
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
