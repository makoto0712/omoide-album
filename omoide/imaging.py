"""画像まわりの共通処理: HEIC 読み込みの登録と、拡大表示用 JPEG。"""

import logging
import os

from django.conf import settings
from PIL import Image

logger = logging.getLogger(__name__)

try:  # HEIC/HEIF を Pillow で開けるようにする（pillow-heif が無い環境では何もしない）
    from pillow_heif import register_heif_opener

    register_heif_opener()
    HEIF_SUPPORTED = True
except ImportError:  # pragma: no cover
    HEIF_SUPPORTED = False

DISPLAY_SUFFIX = ".display.jpg"


def display_max_size():
    return getattr(settings, "OMOIDE_DISPLAY_MAX_SIZE", 2048)


def display_path(original_path):
    return original_path + DISPLAY_SUFFIX


def make_display_jpeg(original_path):
    """PNG などで保管している写真から、拡大表示用の JPEG（長辺 2048px）を作る。"""
    with Image.open(original_path) as im:
        if getattr(im, "is_animated", False):
            return None  # アニメーション GIF/WebP は元ファイルのまま表示する
        im.load()
        icc = im.info.get("icc_profile")
        out = im
        if out.mode in ("RGBA", "LA") or (out.mode == "P" and "transparency" in out.info):
            rgba = out.convert("RGBA")
            out = Image.new("RGB", rgba.size, (255, 255, 255))
            out.paste(rgba, mask=rgba.getchannel("A"))
        elif out.mode != "RGB":
            out = out.convert("RGB")
        out.thumbnail((display_max_size(), display_max_size()), Image.Resampling.LANCZOS)
        path = display_path(original_path)
        tmp = path + ".tmp"
        options = {"quality": getattr(settings, "OMOIDE_DISPLAY_QUALITY", 90), "optimize": True, "progressive": True}
        if icc:
            options["icc_profile"] = icc
        out.save(tmp, "JPEG", **options)
    os.replace(tmp, path)
    return path


def remove_display(original_path):
    path = display_path(original_path)
    if os.path.isfile(path):
        os.remove(path)


def display_url(media):
    """拡大表示に使う URL。表示用 JPEG があればそれ、無ければ元ファイル。"""
    from files import helpers

    if media.media_type == "image" and media.media_file:
        path = display_path(media.media_file.path)
        if os.path.isfile(path):
            return helpers.url_from_path(path)
    return media.original_media_url
