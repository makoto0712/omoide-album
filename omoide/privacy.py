"""アップロードされた写真・動画から位置情報などのメタデータを取り除く。

- 写真 (JPEG/PNG/WebP): EXIF・XMP・コメントを削除し、色プロファイルだけ残す。
  向き (Orientation) が付いている写真は、画素を実際に回転させてから保存する
  (MediaCMS のサムネイル生成は向き情報を見ないため、縦写真が横倒しになるのを防ぐ)。
  回転が不要な JPEG は quality="keep" で保存するので画質はほぼ劣化しない。
- 動画: ffmpeg で再エンコードせずに (-c copy) コンテナとストリームのメタデータを削除。
  回転情報 (display matrix) は保持される。

消せなかった場合は False を返す。呼び出し側は公開しない扱いにする (fail closed)。
"""

import logging
import os
import subprocess
import tempfile

from django.conf import settings
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

EXIF_ORIENTATION = 0x0112
IMAGE_SAVE_FORMATS = {"JPEG": "JPEG", "MPO": "JPEG", "PNG": "PNG", "WEBP": "WEBP"}
# メタデータを持たない、または持っていても位置情報を含まない形式
IMAGE_FORMATS_WITHOUT_METADATA = {"GIF", "BMP"}


def _replace_atomically(src_path, tmp_path):
    os.chmod(tmp_path, os.stat(src_path).st_mode & 0o777)
    os.replace(tmp_path, src_path)


def strip_image(path):
    with Image.open(path) as im:
        fmt = im.format
        if fmt in IMAGE_FORMATS_WITHOUT_METADATA:
            return True
        save_format = IMAGE_SAVE_FORMATS.get(fmt)
        if save_format is None:
            logger.warning("omoide: unsupported image format %s for %s", fmt, path)
            return False

        icc_profile = im.info.get("icc_profile")
        orientation = im.getexif().get(EXIF_ORIENTATION, 1)
        needs_rotation = orientation not in (None, 1)
        out = ImageOps.exif_transpose(im) if needs_rotation else im

        options = {"exif": Image.Exif().tobytes()}
        if icc_profile:
            options["icc_profile"] = icc_profile
        if save_format == "JPEG":
            options["quality"] = 95 if needs_rotation else "keep"
        elif save_format == "WEBP":
            options["lossless"] = bool(im.info.get("lossless"))
            options["quality"] = 95

        fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
        os.close(fd)
        try:
            out.save(tmp_path, save_format, **options)
        except Exception:
            os.remove(tmp_path)
            raise
    _replace_atomically(path, tmp_path)
    return True


def strip_video(path):
    ext = os.path.splitext(path)[1] or ".mp4"
    fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(path), suffix=ext)
    os.close(fd)
    cmd = [
        getattr(settings, "FFMPEG_COMMAND", "ffmpeg"),
        "-y", "-loglevel", "error",
        "-i", path,
        "-map", "0:v", "-map", "0:a?",
        "-map_metadata", "-1",
        "-map_metadata:s:v", "-1",
        "-map_metadata:s:a", "-1",
        "-map_chapters", "-1",
        "-c", "copy",
        "-movflags", "+faststart",
        tmp_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0 or os.path.getsize(tmp_path) == 0:
        logger.warning("omoide: ffmpeg failed for %s: %s", path, result.stderr[-2000:])
        os.remove(tmp_path)
        return False
    _replace_atomically(path, tmp_path)
    return True


def strip_media_metadata(media):
    """Media の元ファイルを上書きして、メタデータを取り除く。成功したら True。"""
    if not getattr(settings, "OMOIDE_STRIP_METADATA", True):
        return True
    path = media.media_file.path
    try:
        if media.media_type == "image":
            return strip_image(path)
        if media.media_type == "video":
            return strip_video(path)
        return True  # 音声・PDF は対象外
    except Exception:
        logger.exception("omoide: failed to strip metadata from %s", path)
        return False
