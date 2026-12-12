"""思い出アルバム拡張（omoide）：投稿時の撮影場所の保存と、メタデータの削除。"""

import hashlib
import io
import os
from datetime import datetime, timedelta, timezone

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from PIL import Image

from files.helpers import show_file_size
from files.models import Media
from files.tests import create_account
from files.tests.media_utils import SMALL_VIDEO, create_media
from omoide.models import MediaLocation

GPS_IFD = 0x8825
EXIF_IFD = 0x8769


def jpeg_with_gps():
    exif = Image.Exif()
    exif[0x010F] = "ExampleCamera"  # 端末名
    exif[GPS_IFD] = {1: "N", 2: (35.0, 40.0, 18.0), 3: "E", 4: (139.0, 45.0, 36.0)}
    exif[EXIF_IFD] = {0x9003: "2026:08:15 19:30:00", 0x9011: "+09:00"}
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (200, 100, 50)).save(buf, "JPEG", exif=exif.tobytes())
    return buf.getvalue()


def md5_of(path):
    with open(path, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


@override_settings(OMOIDE_STRIP_METADATA=True)
class StripOnUploadTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = create_account()

    def upload_jpeg(self):
        media = Media(user=self.user, title="祭り")
        media._do_not_transcode = True
        media.media_file.save("photo.jpg", ContentFile(jpeg_with_gps()), save=False)
        media.save()
        media.refresh_from_db()
        return media

    def test_the_location_and_capture_time_are_saved_before_the_metadata_is_removed(self):
        media = self.upload_jpeg()

        location = MediaLocation.objects.get(media=media)
        self.assertAlmostEqual(location.latitude, 35 + 40 / 60 + 18 / 3600, places=6)
        self.assertAlmostEqual(location.longitude, 139 + 45 / 60 + 36 / 3600, places=6)
        self.assertEqual(location.captured_at, datetime(2026, 8, 15, 19, 30, tzinfo=timezone(timedelta(hours=9))))
        self.assertEqual(location.source, "exif")

    def test_the_stored_photo_has_no_exif_left(self):
        media = self.upload_jpeg()

        with Image.open(media.media_file.path) as im:
            exif = im.getexif()
            self.assertEqual(dict(exif), {})
            self.assertEqual(dict(exif.get_ifd(GPS_IFD)), {})
        self.assertEqual(media.state, "public")
        self.assertEqual(media.size, show_file_size(os.path.getsize(media.media_file.path)))

    def test_a_video_keeps_an_md5sum_and_size_that_match_the_stripped_file(self):
        media = create_media(self.user, filename=SMALL_VIDEO)

        self.assertEqual(media.media_type, "video")
        self.assertEqual(media.md5sum, md5_of(media.media_file.path))
        self.assertEqual(media.size, show_file_size(os.path.getsize(media.media_file.path)))
        self.assertNotEqual(media.state, "private")


class PublicApiTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = create_account()

    def test_only_public_media_is_listed(self):
        public = create_media(self.user, title="公開", state="public")
        create_media(self.user, title="非公開", state="private")

        response = self.client.get("/api/v1/public/media")

        self.assertEqual(response.status_code, 200)
        self.assertEqual([m["id"] for m in response.json()["results"]], [public.friendly_token])
        self.assertTrue(response.json()["results"][0]["page_url"].startswith("http"))

    def test_a_private_media_is_not_found(self):
        private = create_media(self.user, title="非公開", state="private")

        response = self.client.get(f"/api/v1/public/media/{private.friendly_token}")

        self.assertEqual(response.status_code, 404)
