"""元ファイルから撮影場所（GPS）と撮影日時を読み取る。"""

import json
import logging
import re
import subprocess
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from django.conf import settings
from PIL import Image

from . import imaging  # noqa: F401  HEIC 読み込みの登録

logger = logging.getLogger(__name__)

GPS_IFD = 0x8825
EXIF_IFD = 0x8769
TAG_DATETIME = 0x0132
TAG_DATETIME_ORIGINAL = 0x9003
TAG_OFFSET_TIME_ORIGINAL = 0x9011

ISO6709 = re.compile(r"^\s*([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)?(?:CRS[^/]*)?/?\s*$")
VIDEO_LOCATION_KEYS = ("com.apple.quicktime.location.ISO6709", "location", "location-eng")


def local_tz():
    return ZoneInfo(getattr(settings, "OMOIDE_CAPTURE_TIME_ZONE", settings.TIME_ZONE))


def valid_position(lat, lng):
    return lat is not None and lng is not None and -90 <= lat <= 90 and -180 <= lng <= 180 and not (lat == 0 and lng == 0)


def _dms_to_deg(dms, ref):
    d, m, s = (float(x) for x in dms)
    deg = d + m / 60 + s / 3600
    if isinstance(ref, bytes):
        ref = ref.decode(errors="ignore")
    return -deg if ref in ("S", "W") else deg


def _parse_exif_datetime(value, offset=None):
    if not value:
        return None
    try:
        dt = datetime.strptime(value.strip().rstrip("\x00"), "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    if offset:
        m = re.match(r"^([+-])(\d{2}):(\d{2})$", offset.strip().rstrip("\x00"))
        if m:
            sign = 1 if m.group(1) == "+" else -1
            return dt.replace(tzinfo=timezone(sign * timedelta(hours=int(m.group(2)), minutes=int(m.group(3)))))
    return dt.replace(tzinfo=local_tz())


def from_image(path):
    result = {}
    with Image.open(path) as im:
        exif = im.getexif()
        gps = exif.get_ifd(GPS_IFD)
        if gps and 2 in gps and 4 in gps:
            try:
                lat = _dms_to_deg(gps[2], gps.get(1, "N"))
                lng = _dms_to_deg(gps[4], gps.get(3, "E"))
                if valid_position(lat, lng):
                    result["latitude"], result["longitude"] = lat, lng
                if 6 in gps:
                    alt = float(gps[6])
                    result["altitude"] = -alt if gps.get(5) in (1, b"\x01") else alt
            except (TypeError, ValueError, ZeroDivisionError):
                logger.info("omoide: invalid GPS data in %s", path)
        sub = exif.get_ifd(EXIF_IFD)
        captured = _parse_exif_datetime(sub.get(TAG_DATETIME_ORIGINAL), sub.get(TAG_OFFSET_TIME_ORIGINAL))
        captured = captured or _parse_exif_datetime(exif.get(TAG_DATETIME))
        if captured:
            result["captured_at"] = captured
    if result:
        result["source"] = "exif"
    return result


def _parse_video_datetime(value):
    if not value:
        return None
    value = value.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f%z"):
        try:
            return datetime.strptime(value.replace("Z", "+0000"), fmt)
        except ValueError:
            continue
    return None


def from_video(path):
    cmd = [getattr(settings, "FFPROBE_COMMAND", "ffprobe"), "-v", "error", "-show_entries", "format_tags", "-of", "json", path]
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0:
        return {}
    tags = (json.loads(out.stdout or "{}").get("format") or {}).get("tags") or {}
    result = {}
    for key in VIDEO_LOCATION_KEYS:
        m = ISO6709.match(tags.get(key, ""))
        if m:
            lat, lng = float(m.group(1)), float(m.group(2))
            if valid_position(lat, lng):
                result["latitude"], result["longitude"] = lat, lng
                if m.group(3):
                    result["altitude"] = float(m.group(3))
                break
    # Apple の creationdate は撮影地の時差付き。無ければ creation_time (UTC)
    captured = _parse_video_datetime(tags.get("com.apple.quicktime.creationdate")) or _parse_video_datetime(tags.get("creation_time"))
    if captured:
        result["captured_at"] = captured
    if result:
        result["source"] = "video"
    return result


def extract(media):
    path = media.media_file.path
    try:
        if media.media_type == "image":
            return from_image(path)
        if media.media_type == "video":
            return from_video(path)
    except Exception:
        logger.exception("omoide: failed to read location from %s", path)
    return {}


def save_location(media):
    """元ファイルから読み取って保存する。手入力済みのものは上書きしない。"""
    from .models import MediaLocation

    data = extract(media)
    if not data:
        return None
    existing = MediaLocation.objects.filter(media=media).first()
    if existing and existing.source == "manual":
        return existing
    obj, _ = MediaLocation.objects.update_or_create(media=media, defaults=data)
    return obj
