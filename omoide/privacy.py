"""アップロードされた写真・動画から位置情報などのメタデータを取り除く。

- JPEG / PNG / WebP: 同じ形式のまま、EXIF・XMP・コメントを削除し、色プロファイルだけ残す。
- HEIC / HEIF / AVIF / TIFF（ブラウザで表示できない形式）: 劣化させないよう PNG に変換して保管する。
- 向き (Orientation) が付いている写真は、画素を実際に回転させてから保存する
  (MediaCMS のサムネイル生成は向き情報を見ないため、縦写真が横倒しになるのを防ぐ)。
  回転が不要な JPEG は quality="keep" で保存するので画質はほぼ劣化しない。
- 動画: ffmpeg で再エンコードせずに (-c copy) コンテナとストリームのメタデータを削除。回転情報は保持。

処理後のファイルパスを返す（PNG に変換したときは拡張子が変わる）。消せなかった場合は None。
"""

import logging
import os
import subprocess
import tempfile

from django.conf import settings
from PIL import Image, ImageOps

from . import imaging  # noqa: F401  HEIC 読み込みの登録

logger = logging.getLogger(__name__)

EXIF_ORIENTATION = 0x0112
KEEP_FORMATS = {"JPEG": "JPEG", "MPO": "JPEG", "PNG": "PNG", "WEBP": "WEBP"}
TO_PNG_FORMATS = {"HEIF", "AVIF", "TIFF"}
# メタデータを持たない、または持っていても位置情報を含まない形式
IMAGE_FORMATS_WITHOUT_METADATA = {"GIF", "BMP"}


def _replace(src_path, tmp_path, dest_path):
    os.chmod(tmp_path, os.stat(src_path).st_mode & 0o777)
    os.replace(tmp_path, dest_path)
    if dest_path != src_path and os.path.exists(src_path):
        os.remove(src_path)


def strip_image(path):
    with Image.open(path) as im:
        fmt = im.format
        if fmt in IMAGE_FORMATS_WITHOUT_METADATA:
            return path
        if fmt in KEEP_FORMATS:
            save_format, dest = KEEP_FORMATS[fmt], path
        elif fmt in TO_PNG_FORMATS:
            save_format, dest = "PNG", os.path.splitext(path)[0] + ".png"
        else:
            logger.warning("omoide: unsupported image format %s for %s", fmt, path)
            return None

        icc_profile = im.info.get("icc_profile")
        orientation = im.getexif().get(EXIF_ORIENTATION, 1)
        needs_rotation = orientation not in (None, 1)
        out = ImageOps.exif_transpose(im) if needs_rotation else im
        if save_format == "PNG" and out.mode not in ("RGB", "RGBA", "L", "LA", "P", "I", "I;16"):
            out = out.convert("RGBA" if "A" in out.mode else "RGB")

        options = {"exif": Image.Exif().tobytes()}
        if icc_profile:
            options["icc_profile"] = icc_profile
        if save_format == "JPEG":
            options["quality"] = 95 if needs_rotation else "keep"
        elif save_format == "WEBP":
            options["lossless"] = bool(im.info.get("lossless"))
            options["quality"] = 95
        elif save_format == "PNG":
            options["optimize"] = True

        fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
        os.close(fd)
        try:
            out.save(tmp_path, save_format, **options)
        except Exception:
            os.remove(tmp_path)
            raise
    _replace(path, tmp_path, dest)
    return dest


def strip_video(path):
    ext = os.path.splitext(path)[1] or ".mp4"
    fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(path), suffix=ext)
    os.close(fd)
    cmd = [
        getattr(settings, "FFMPEG_COMMAND", "ffmpeg"),
        "-y",
        "-loglevel",
        "error",
        "-i",
        path,
        "-map",
        "0:v",
        "-map",
        "0:a?",
        "-map_metadata",
        "-1",
        "-map_metadata:s:v",
        "-1",
        "-map_metadata:s:a",
        "-1",
        "-map_chapters",
        "-1",
        "-c",
        "copy",
        "-movflags",
        "+faststart",
        tmp_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0 or os.path.getsize(tmp_path) == 0:
        logger.warning("omoide: ffmpeg failed for %s: %s", path, result.stderr[-2000:])
        os.remove(tmp_path)
        return None
    _replace(path, tmp_path, path)
    return path


def strip_file(media):
    """Media の元ファイルからメタデータを取り除き、処理後のパスを返す。失敗したら None。"""
    path = media.media_file.path
    if not getattr(settings, "OMOIDE_STRIP_METADATA", True):
        return path
    try:
        if media.media_type == "image":
            return strip_image(path)
        if media.media_type == "video":
            return strip_video(path)
        return path  # 音声・PDF は対象外
    except Exception:
        logger.exception("omoide: failed to strip metadata from %s", path)
        return None
