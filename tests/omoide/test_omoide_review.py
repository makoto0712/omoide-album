"""思い出アルバム拡張（omoide）：承認制（管理者が確認してから公開する）。"""

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from actions.models import MediaAction
from files.forms import MediaMetadataForm
from files.methods import copy_video
from files.models import Category, Comment, Media, Playlist, PlaylistMedia
from files.tests import create_account
from files.tests.media_utils import IMAGE_JPG, SMALL_VIDEO, create_media, fixture_path


@override_settings(MEDIA_IS_REVIEWED=False, ADMIN_EMAIL_LIST=["unei@example.jp"])
class ReviewTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hanako = create_account(username="hanako", name="花子")
        cls.taro = create_account(username="taro_y", name="太郎")
        cls.editor = create_account(username="unei", name="運営", is_editor=True)

    def setUp(self):
        cache.clear()
        mail.outbox = []

    def post(self, title="盆踊り", user=None, **fields):
        return create_media(user or self.hanako, title=title, **fields)

    def approve(self, media):
        self.client.force_login(self.editor)
        response = self.client.post("/review", {"action": "approve", "media": [media.friendly_token]})
        self.client.logout()
        return response


class WhoCanSeeAPendingPostTest(ReviewTestCase):
    """確認前の投稿は、投稿者と管理者だけが見られる。URL を知っていても開けない。"""

    def setUp(self):
        super().setUp()
        self.media = self.post()

    def status(self, url, user=None, **extra):
        self.client.logout()
        if user:
            self.client.force_login(user)
        return self.client.get(url, **extra).status_code

    def assert_only_owner_and_editor(self, url, ok, denied, **extra):
        got = {name: self.status(url, user, **extra) for name, user in [("anon", None), ("taro", self.taro), ("hanako", self.hanako), ("editor", self.editor)]}
        self.assertEqual(got, {"anon": denied, "taro": denied, "hanako": ok, "editor": ok})

    def test_a_new_post_waits_for_review(self):
        self.assertFalse(self.media.is_reviewed)
        self.assertFalse(self.media.listable)

    def test_the_media_api(self):
        url = f"/api/v1/media/{self.media.friendly_token}"
        # 未ログインの 400 は、非公開の投稿に対する MediaCMS のもとの返し方と同じ
        got = [self.status(url, user) for user in (None, self.taro, self.hanako, self.editor)]
        self.assertEqual(got, [400, 401, 200, 200])

    def test_the_files_served_by_nginx(self):
        self.assert_only_owner_and_editor("/api/v1/media-auth", 204, 403, HTTP_X_ORIGINAL_URI=self.media.media_file.url)

    def test_the_comments(self):
        self.assert_only_owner_and_editor(f"/api/v1/media/{self.media.friendly_token}/comments", 200, 400)

    def test_the_page_does_not_give_away_the_title(self):
        url = self.media.get_absolute_url()
        self.assertNotContains(self.client.get(url), "盆踊り")
        self.client.force_login(self.hanako)
        self.assertContains(self.client.get(url), "盆踊り")

    def test_the_list_of_all_comments(self):
        Comment.objects.create(media=self.media, user=self.hanako, text="楽しかった")
        self.assertEqual(self.client.get("/api/v1/comments").json()["results"], [])

    def test_a_playlist(self):
        playlist = Playlist.objects.create(user=self.hanako, title="夏")
        PlaylistMedia.objects.create(playlist=playlist, media=self.media)
        self.assertEqual(self.client.get(f"/api/v1/playlists/{playlist.friendly_token}").json()["playlist_media"], [])

    def test_others_cannot_add_it_to_their_playlist(self):
        playlist = Playlist.objects.create(user=self.taro, title="夏")
        self.client.force_login(self.taro)
        response = self.client.put(f"/api/v1/playlists/{playlist.friendly_token}", {"type": "add", "media_friendly_token": self.media.friendly_token}, content_type="application/json")
        self.assertEqual(response.status_code, 400)

    def test_the_watch_history(self):
        MediaAction.objects.create(media=self.media, user=self.taro, action="watch")
        self.client.force_login(self.taro)
        self.assertEqual(self.client.get("/api/v1/user/action/watch").json()["results"], [])

    def test_the_picture_of_its_category(self):
        category = Category.objects.create(title="夏祭り", user=self.hanako)
        self.media.category.add(category)
        category.media_count = 1
        self.assertNotEqual(category.thumbnail_url, self.media.thumbnail_url)

    def test_anonymous_users_cannot_act_on_it(self):
        response = self.client.post(f"/api/v1/media/{self.media.friendly_token}/actions", {"type": "like"}, content_type="application/json")
        self.assertEqual(response.status_code, 400)

    def test_everything_opens_once_it_is_approved(self):
        auth = {"HTTP_X_ORIGINAL_URI": self.media.media_file.url}
        self.assertEqual(self.status("/api/v1/media-auth", **auth), 403)
        with self.captureOnCommitCallbacks(execute=True):
            self.approve(self.media)
        self.assertEqual(self.status("/api/v1/media-auth", **auth), 204)
        self.assertEqual(self.status(f"/api/v1/media/{self.media.friendly_token}"), 200)
        self.media.refresh_from_db()
        self.assertTrue(self.media.listable)


class WaysAroundReviewTest(ReviewTestCase):
    """投稿者が、自分で確認を済ませたことにはできない。"""

    def test_the_owner_cannot_mark_it_reviewed(self):
        media = self.post()
        self.client.force_login(self.hanako)
        self.client.post(f"/api/v1/media/{media.friendly_token}", {"type": "review", "result": True}, content_type="application/json")
        self.client.post(f"/publish?m={media.friendly_token}", {"state": "public", "is_reviewed": "on"})
        self.client.post("/api/v1/media/user/bulk_actions", {"media_ids": [media.friendly_token], "action": "set_state", "state": "public"}, content_type="application/json")
        media.refresh_from_db()
        self.assertFalse(media.is_reviewed)
        self.assertFalse(media.listable)

    def test_a_copy_of_a_pending_video_is_pending_too(self):
        media = self.post(filename=SMALL_VIDEO)
        self.assertFalse(copy_video(media, copy_encodings=False).is_reviewed)

    def change_poster(self, user):
        media = self.post(filename=SMALL_VIDEO)
        Media.objects.filter(pk=media.pk).update(is_reviewed=True)
        media = Media.objects.get(pk=media.pk)
        with open(fixture_path(IMAGE_JPG), "rb") as f:
            files = {"uploaded_poster": SimpleUploadedFile("p.jpg", f.read(), content_type="image/jpeg")}
        form = MediaMetadataForm(user, {"title": media.title, "add_date": "2026-08-15T10:00:00", "thumbnail_time": media.thumbnail_time}, files, instance=media)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        media.refresh_from_db()
        return media.is_reviewed

    def test_a_new_poster_picture_needs_another_review(self):
        self.assertFalse(self.change_poster(self.hanako))

    def test_a_poster_picture_set_by_an_editor_does_not(self):
        self.assertTrue(self.change_poster(self.editor))

    def test_editors_posts_are_public_at_once(self):
        self.assertTrue(self.post(user=self.editor).is_reviewed)

    @override_settings(MEDIA_IS_REVIEWED=True)
    def test_posts_are_public_at_once_when_review_is_off(self):
        self.assertTrue(self.post().is_reviewed)


class ReviewPageTest(ReviewTestCase):
    """/review：確認待ちの一覧。まとめて公開・見送りができる。"""

    def test_only_editors_can_open_it(self):
        self.assertEqual(self.client.get("/review").status_code, 302)
        self.client.force_login(self.hanako)
        self.assertEqual(self.client.get("/review").status_code, 403)
        media = self.post()
        self.assertEqual(self.client.post("/review", {"action": "approve", "media": [media.friendly_token]}).status_code, 403)
        media.refresh_from_db()
        self.assertFalse(media.is_reviewed)

    def test_it_lists_posts_waiting_for_review(self):
        self.post("待っている")
        self.post("運営の投稿", user=self.editor)
        Media.objects.filter(pk=self.post("本人だけ").pk).update(state="private")
        self.client.force_login(self.editor)
        response = self.client.get("/review")
        self.assertEqual([m.title for m in response.context["page"]], ["待っている"])

    def test_only_the_chosen_posts_are_approved(self):
        chosen, other = self.post("公開する"), self.post("まだ")
        response = self.approve(chosen)
        self.assertRedirects(response, "/review", fetch_redirect_response=False)
        chosen.refresh_from_db()
        other.refresh_from_db()
        self.assertTrue(chosen.is_reviewed and chosen.listable)
        self.assertFalse(other.is_reviewed)

    def test_declining_keeps_the_post_for_its_owner_only(self):
        media = self.post()
        self.client.force_login(self.editor)
        self.client.post("/review", {"action": "decline", "media": [media.friendly_token]})
        media.refresh_from_db()
        self.assertEqual((media.state, media.is_reviewed), ("private", False))
        self.assertEqual(list(self.client.get("/review").context["page"]), [])

    def test_a_post_made_private_is_not_published_by_an_old_page(self):
        media = self.post()
        Media.objects.filter(pk=media.pk).update(state="private")
        self.approve(media)
        media.refresh_from_db()
        self.assertFalse(media.is_reviewed)

    def test_an_unknown_action_changes_nothing(self):
        media = self.post()
        self.client.force_login(self.editor)
        self.assertEqual(self.client.post("/review", {"action": "x", "media": [media.friendly_token]}).status_code, 400)

    def test_the_owner_is_told_the_post_is_waiting(self):
        media = self.post()
        self.client.force_login(self.hanako)
        self.assertContains(self.client.get(media.get_absolute_url()), "確認待ち")
        self.approve(media)
        self.client.force_login(self.hanako)
        self.assertNotContains(self.client.get(media.get_absolute_url()), "omoide-pending")


class ReviewMailTest(ReviewTestCase):
    def to_admin(self):
        return [m for m in mail.outbox if m.to == ["unei@example.jp"]]

    def test_the_admin_gets_a_link_to_the_review_page(self):
        self.post()
        self.assertEqual(len(self.to_admin()), 1)
        self.assertIn("/review", self.to_admin()[0].body)
        self.assertIn("確認待ち", self.to_admin()[0].subject)

    def test_posting_many_at_once_sends_one_mail(self):
        for i in range(3):
            self.post(f"写真{i}")
        self.assertEqual(len(self.to_admin()), 1)

    def test_each_poster_is_reported(self):
        self.post()
        self.post(user=self.taro)
        self.assertEqual(len(self.to_admin()), 2)
