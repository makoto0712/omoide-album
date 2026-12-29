"""承認制（管理者が確認してから公開する）。

MediaCMS の is_reviewed を使う。設定 MEDIA_IS_REVIEWED = False で、新しい投稿が確認待ち（is_reviewed = False）になる。
確認待ちの投稿は、投稿者と管理者・編集者だけが見られる（Media.access_state）。
"""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

# 同じ人が続けて投稿したとき、この時間は知らせを1通にまとめる
NOTIFY_INTERVAL = timedelta(hours=1)


def skips_review(user):
    """この人の投稿は確認を省いてよいか。承認制でないときと、管理者・編集者のときは省く"""
    from files.methods import is_mediacms_editor

    return settings.MEDIA_IS_REVIEWED or is_mediacms_editor(user)


def pending_media():
    """確認待ちの投稿。投稿者が非公開にしたものは、公開を望んでいないので含めない"""
    from files.models import Media

    return Media.objects.filter(is_reviewed=False).exclude(state="private")


def should_notify(media):
    if media.is_reviewed:
        return True
    since = timezone.now() - NOTIFY_INTERVAL
    return not pending_media().filter(user=media.user, add_date__gte=since).exclude(pk=media.pk).exists()


def mails(media, media_url):
    """確認待ちの投稿があったときに送るメール（管理者あてと投稿者あて）"""
    items = []
    if settings.ADMINS_NOTIFICATIONS.get("MEDIA_ADDED", False):
        items.append(
            {
                "title": f"[{settings.PORTAL_NAME}] 確認待ちの投稿があります",
                "msg": f"{media.user} さんの投稿が確認待ちです。続けて投稿されたときは、最初の1件だけお知らせします。\n\n"
                f"確認待ちの一覧：{settings.SSL_FRONTEND_HOST}/review\nこの投稿：{media_url}\n",
                "to": settings.ADMIN_EMAIL_LIST,
            }
        )
    if settings.USERS_NOTIFICATIONS.get("MEDIA_ADDED", False):
        items.append(
            {
                "title": f"[{settings.PORTAL_NAME}] 投稿を受け付けました",
                "msg": f"投稿ありがとうございます。運営者が確認してから公開します。それまでは、ご本人と運営者だけが見られます。\n\n{media_url}\n",
                "to": [media.user.email],
            }
        )
    return items
