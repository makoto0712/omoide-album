"""思い出アルバム拡張（omoide）：撮影マップ（GeoJSON）、タイムライン、oEmbed。"""

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings
from PIL import Image

from files.models import Category, Media
from files.tests import create_account
from files.tests.media_utils import SMALL_VIDEO, create_media
from omoide.models import MediaLocation

TOKYO = ZoneInfo("Asia/Tokyo")
STATION = (35.681236, 139.767125)
SKYTREE = (35.710063, 139.8107)


def jst(*args):
    return datetime(*args, tzinfo=TOKYO)


@override_settings(TIME_ZONE="Asia/Tokyo", FRONTEND_HOST="https://album.example.jp")
class OmoideTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = create_account(username="hanako", name="花子")

    def post(self, title, position=None, captured_at=None, **fields):
        fields.setdefault("state", "public")
        media = create_media(self.user, title=title, encoding_status="success", **fields)
        MediaLocation.objects.filter(media=media).delete()
        if position or captured_at:
            lat, lng = position or (None, None)
            MediaLocation.objects.create(media=media, latitude=lat, longitude=lng, captured_at=captured_at)
        return media

    def category(self, title, **fields):
        return Category.objects.create(title=title, user=self.user, **fields)


class GeoJSONTest(OmoideTestCase):
    url = "/api/v1/public/geojson"

    def titles(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return [f["properties"]["title"] for f in response.json()["features"]]

    def test_a_feature_has_the_exact_position_in_lng_lat_order(self):
        media = self.post("祭り", STATION, jst(2026, 8, 15, 19, 30))

        data = self.client.get(self.url).json()

        self.assertEqual(data["type"], "FeatureCollection")
        self.assertEqual(len(data["features"]), 1)
        feature = data["features"][0]
        self.assertEqual(feature["geometry"], {"type": "Point", "coordinates": [139.767125, 35.681236]})
        self.assertEqual(feature["properties"]["id"], media.friendly_token)
        self.assertEqual(feature["properties"]["type"], "image")
        self.assertEqual(feature["properties"]["captured_at"], "2026-08-15T19:30:00+09:00")
        self.assertEqual(feature["properties"]["page_url"], f"https://album.example.jp{media.get_absolute_url()}")
        self.assertTrue(feature["properties"]["thumbnail_url"].startswith("https://album.example.jp/"))

    def test_posts_that_must_not_be_shown_are_left_out(self):
        self.post("公開", STATION)
        self.post("場所なし", None, jst(2026, 8, 15))
        self.post("非公開", STATION, state="private")
        self.post("限定公開", STATION, state="unlisted")
        self.post("確認待ち", STATION, is_reviewed=False)
        self.post("パスワード付き", STATION, password="himitsu")
        self.post("権限制", STATION, category=[self.category("内部", is_rbac_category=True)])

        self.assertEqual(self.titles(), ["公開"])

    def test_filters_by_category_area_and_date(self):
        self.post("駅", STATION, jst(2026, 8, 15, 23, 59), category=[self.category("夏祭り")])
        self.post("塔", SKYTREE, jst(2026, 8, 16, 0, 0))

        self.assertEqual(self.titles(), ["塔", "駅"])
        self.assertEqual(self.titles(category="夏祭り"), ["駅"])
        self.assertEqual(self.titles(bbox="139.80,35.70,139.82,35.72"), ["塔"])
        # 日付の区切りは日本時間
        self.assertEqual(self.titles(**{"from": "2026-08-15", "to": "2026-08-15"}), ["駅"])
        self.assertEqual(self.titles(**{"from": "2026-08-16"}), ["塔"])


class MapPageTest(OmoideTestCase):
    def test_the_page_opens_and_keeps_the_selected_category(self):
        category = self.category("夏祭り")
        self.post("駅", STATION, category=[category])
        Category.objects.filter(pk=category.pk).update(media_count=1)

        response = self.client.get("/map", {"category": "夏祭り"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="omoide-map"')
        self.assertContains(response, '<option value="夏祭り" selected>夏祭り</option>', html=True)

    def test_empty_and_restricted_categories_are_not_offered(self):
        self.category("空のイベント")
        restricted = self.category("内部", is_rbac_category=True)
        Category.objects.filter(pk=restricted.pk).update(media_count=1)

        response = self.client.get("/map")

        self.assertNotContains(response, "空のイベント")
        self.assertNotContains(response, "内部")


class TimelineTest(OmoideTestCase):
    def titles(self, **params):
        response = self.client.get("/timeline", params)
        self.assertEqual(response.status_code, 200)
        return [item["media"].title for item in response.context["items"]]

    def test_sorted_by_capture_time_with_japanese_day_headings(self):
        self.post("二日目", STATION, jst(2026, 8, 16, 0, 5))
        self.post("一日目の夜", STATION, jst(2026, 8, 15, 19, 30))
        self.post("一日目の朝", STATION, jst(2026, 8, 15, 9, 0))

        self.assertEqual(self.titles(), ["一日目の朝", "一日目の夜", "二日目"])
        self.assertEqual(self.titles(order="new"), ["二日目", "一日目の夜", "一日目の朝"])

        html = self.client.get("/timeline").content.decode()
        self.assertEqual(re.findall(r'<div class="omoide-day">(.*?)</div>', html), ["2026年8月15日（土）", "2026年8月16日（日）"])
        self.assertEqual(re.findall(r'<div class="omoide-time">(.*?)</div>', html), ["09:00", "19:30", "00:05"])

    def test_the_period_includes_both_end_days(self):
        self.post("前日", None, jst(2026, 8, 14, 23, 59))
        self.post("初日", None, jst(2026, 8, 15, 0, 0))
        self.post("最終日", None, jst(2026, 8, 16, 23, 59))
        self.post("翌日", None, jst(2026, 8, 17, 0, 0))

        self.assertEqual(self.titles(**{"from": "2026-08-15", "to": "2026-08-16"}), ["初日", "最終日"])

    def test_the_upload_time_is_used_and_labelled_when_there_is_no_capture_time(self):
        self.post("日時なし")

        response = self.client.get("/timeline")

        item = response.context["items"][0]
        self.assertTrue(item["estimated"])
        self.assertEqual(item["when"], item["media"].add_date)
        self.assertContains(response, "投稿日時</span>")
        self.assertNotContains(response, "/map?focus=")

    def test_a_post_with_a_position_links_to_the_map(self):
        media = self.post("駅", STATION, jst(2026, 8, 15))

        response = self.client.get("/timeline")

        self.assertContains(response, f"/map?focus={media.friendly_token}")
        self.assertNotContains(response, "投稿日時</span>")

    def test_only_listed_posts_of_the_category_are_shown(self):
        category = self.category("夏祭り")
        self.post("公開", category=[category])
        self.post("別のイベント")
        self.post("非公開", state="private", category=[category])
        self.post("限定公開", state="unlisted", category=[category])

        self.assertEqual(self.titles(category="夏祭り"), ["公開"])

    def test_a_title_is_escaped(self):
        media = self.post("駅")
        Media.objects.filter(pk=media.pk).update(title="<script>alert(1)</script>")

        response = self.client.get("/timeline")

        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")


class OEmbedTest(OmoideTestCase):
    url = "/api/v1/public/oembed"

    def oembed(self, media, **params):
        return self.client.get(self.url, {"url": f"https://album.example.jp{media.get_absolute_url()}", **params})

    def test_a_photo_returns_its_own_size_and_an_absolute_url(self):
        media = self.post("祭り")

        response = self.oembed(media)

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual((data["version"], data["type"], data["title"], data["author_name"]), ("1.0", "photo", "祭り", "花子"))
        self.assertTrue(data["url"].startswith("https://album.example.jp/"))
        with Image.open((media.uploaded_poster or media.poster).path) as im:
            width, height = im.size
        self.assertLessEqual(data["width"], 640)
        self.assertAlmostEqual(data["width"] / data["height"], width / height, delta=0.02)

    def test_a_photo_fits_inside_the_requested_size(self):
        media = self.post("祭り")

        data = self.oembed(media, maxwidth=200, maxheight=50).json()

        self.assertLessEqual(data["width"], 200)
        self.assertLessEqual(data["height"], 50)

    def test_a_video_returns_a_player_of_the_requested_width(self):
        media = self.post("踊り", filename=SMALL_VIDEO)

        data = self.oembed(media, maxwidth=320).json()

        self.assertEqual((data["type"], data["width"], data["height"]), ("video", 320, 180))
        self.assertIn(f'src="https://album.example.jp/embed?m={media.friendly_token}"', data["html"])
        self.assertIn('width="320" height="180"', data["html"])

    def test_an_unlisted_post_can_be_embedded_but_a_private_one_cannot(self):
        self.assertEqual(self.oembed(self.post("限定公開", state="unlisted")).status_code, 200)
        self.assertEqual(self.oembed(self.post("非公開", state="private")).status_code, 404)

    def test_a_wrong_url_is_not_found(self):
        for url in ("", "https://album.example.jp/", "https://album.example.jp/view?m=nothing"):
            self.assertEqual(self.client.get(self.url, {"url": url}).status_code, 404, url)

    def test_a_broken_size_falls_back_to_the_default(self):
        media = self.post("踊り", filename=SMALL_VIDEO)

        data = self.oembed(media, maxwidth="abc").json()

        self.assertEqual((data["width"], data["height"]), (640, 360))
