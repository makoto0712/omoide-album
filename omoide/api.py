"""外部サービス（マイクロサービス）向けの読み取り専用 API。

MediaCMS 標準の API は相対 URL を返し、内部向けの項目も多いため、
外部から写真・動画を「貼る」用途に絞った、安定した形の API を別に用意する。

- 認証不要。公開されている投稿（一覧に出る投稿）だけを返す。
- 限定公開（unlisted）の投稿は、ID を知っていれば詳細と oEmbed だけ取得できる。
- 非公開・パスワード付き・権限制カテゴリの投稿は返さない。
- URL はすべて絶対 URL（settings.FRONTEND_HOST 基準）。
"""

from datetime import datetime, time
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.db.models import F, Q
from django.utils import timezone
from django.utils.html import escape
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from files.models import Category, Media

from .imaging import display_url

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
CACHE_SECONDS = 60


class PublicThrottle(AnonRateThrottle):
    rate = getattr(settings, "OMOIDE_PUBLIC_API_RATE", "120/min")


def base_url():
    return settings.FRONTEND_HOST.rstrip("/")


def absolute(url):
    if not url:
        return None
    if url.startswith("http://") or url.startswith("https://"):
        return url
    return f"{base_url()}{url}"


def visible_media():
    """外部に出してよい投稿（公開または限定公開）。"""
    return (
        Media.objects.filter(state__in=["public", "unlisted"], encoding_status="success", is_reviewed=True)
        .filter(Q(password="") | Q(password__isnull=True))
        .exclude(category__is_rbac_category=True)
        .select_related("user", "omoide_location")
        .distinct()
    )


def listable_media():
    return visible_media().filter(listable=True, state="public")


def author(media):
    return media.author_name or media.user.username


def image_size(media):
    """表示用画像（ポスター）の実サイズ。取れなければ None。"""
    from PIL import Image

    field = media.uploaded_poster or media.poster
    try:
        with Image.open(field.path) as im:
            return im.size
    except Exception:
        return None


def embed_url(media):
    return f"{base_url()}/embed?m={media.friendly_token}"


def embed_html(media, width=640, height=360):
    title = escape(media.title)
    if media.media_type == "image":
        src = absolute(media.poster_url or media.original_media_url)
        return f'<img src="{src}" alt="{title}" loading="lazy">'
    return (
        f'<iframe src="{embed_url(media)}" width="{width}" height="{height}" title="{title}" '
        'frameborder="0" allow="fullscreen; picture-in-picture" allowfullscreen></iframe>'
    )


def video_sources(media):
    mp4 = {}
    for resolution, codecs in media.encodings_info.items():
        h264 = codecs.get("h264") if isinstance(codecs, dict) else None
        if h264 and h264.get("status") == "success" and h264.get("url"):
            mp4[str(resolution)] = absolute(h264["url"])
    hls = media.hls_info.get("master_file") if media.hls_info else None
    return {
        "hls": absolute(hls),
        "mp4": mp4,
        "duration": media.duration,
        "height": media.video_height,
    }


def location_of(media):
    try:
        return media.omoide_location
    except Exception:
        return None


def location_fields(media):
    loc = location_of(media)
    captured = loc.captured_at if loc else None
    position = None
    if loc and loc.has_position:
        position = {"lat": round(loc.latitude, 7), "lng": round(loc.longitude, 7), "alt": loc.altitude}
    return {
        "captured_at": timezone.localtime(captured).isoformat() if captured else None,
        "location": position,
    }


def serialize(media):
    data = {
        "id": media.friendly_token,
        "type": media.media_type,
        "title": media.title,
        "description": media.description,
        "author": author(media),
        "created_at": media.add_date.isoformat() if media.add_date else None,
        "visibility": media.state,
        "categories": [c.title for c in media.category.all()],
        "tags": [t.title for t in media.tags.all()],
        "page_url": absolute(media.get_absolute_url()),
        "embed_url": embed_url(media),
        "embed_html": embed_html(media),
        "thumbnail_url": absolute(media.thumbnail_url),
        "poster_url": absolute(media.poster_url),
        "original_url": absolute(media.original_media_url),
        "display_url": absolute(display_url(media)),
        **location_fields(media),
    }
    if media.media_type == "video":
        data["video"] = video_sources(media)
    return data


def page_params(request):
    try:
        page = max(int(request.GET.get("page", 1)), 1)
    except ValueError:
        page = 1
    try:
        size = int(request.GET.get("page_size", DEFAULT_PAGE_SIZE))
    except ValueError:
        size = DEFAULT_PAGE_SIZE
    return page, min(max(size, 1), MAX_PAGE_SIZE)


def page_link(request, page):
    params = request.GET.copy()
    params["page"] = page
    return f"{base_url()}{request.path}?{params.urlencode()}"


class PublicAPIView(APIView):
    permission_classes = (AllowAny,)
    authentication_classes = ()
    throttle_classes = (PublicThrottle,)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if response.status_code == 200:
            response["Cache-Control"] = f"public, max-age={CACHE_SECONDS}"
        return response


def parse_date(value, end=False):
    """YYYY-MM-DD を、その日の始まり（end=True なら終わり）の日時にする。"""
    try:
        d = datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    return timezone.make_aware(datetime.combine(d, time.max if end else time.min))


def filtered_media(request):
    """一覧・GeoJSON 共通の絞り込み。"""
    qs = listable_media()
    media_type = request.GET.get("type")
    if media_type in ("image", "video"):
        qs = qs.filter(media_type=media_type)
    if request.GET.get("category"):
        qs = qs.filter(category__title=request.GET["category"])
    if request.GET.get("tag"):
        qs = qs.filter(tags__title=request.GET["tag"])
    if request.GET.get("q"):
        qs = qs.filter(title__icontains=request.GET["q"])
    if request.GET.get("has_location") in ("1", "true"):
        qs = qs.filter(omoide_location__latitude__isnull=False, omoide_location__longitude__isnull=False)
    start, end = parse_date(request.GET.get("from")), parse_date(request.GET.get("to"), end=True)
    if start:
        qs = qs.filter(omoide_location__captured_at__gte=start)
    if end:
        qs = qs.filter(omoide_location__captured_at__lte=end)
    bbox = request.GET.get("bbox")  # 西経,南緯,東経,北緯 (minLng,minLat,maxLng,maxLat)
    if bbox:
        try:
            min_lng, min_lat, max_lng, max_lat = (float(v) for v in bbox.split(","))
            qs = qs.filter(
                omoide_location__latitude__gte=min_lat,
                omoide_location__latitude__lte=max_lat,
                omoide_location__longitude__gte=min_lng,
                omoide_location__longitude__lte=max_lng,
            )
        except ValueError:
            pass
    return qs


def sorted_media(qs, sort):
    """sort=captured（撮影が古い順）/ -captured（撮影が新しい順）/ 既定は投稿が新しい順。
    撮影日時が無いものは、投稿日時で代用する。"""
    if sort in ("captured", "-captured"):
        from django.db.models.functions import Coalesce

        qs = qs.annotate(_when=Coalesce("omoide_location__captured_at", "add_date"))
        return qs.order_by("_when", "id") if sort == "captured" else qs.order_by(F("_when").desc(), "-id")
    return qs.order_by("-add_date", "-id")


class MediaList(PublicAPIView):
    """GET /api/v1/public/media
    ?type=image|video&category=&tag=&q=&has_location=1&from=YYYY-MM-DD&to=YYYY-MM-DD
    &bbox=minLng,minLat,maxLng,maxLat&sort=captured|-captured&page=&page_size="""

    def get(self, request):
        qs = filtered_media(request).prefetch_related("category", "tags")
        qs = sorted_media(qs, request.GET.get("sort"))

        page, size = page_params(request)
        count = qs.count()
        items = qs[(page - 1) * size : page * size]
        return Response(
            {
                "count": count,
                "next": page_link(request, page + 1) if page * size < count else None,
                "previous": page_link(request, page - 1) if page > 1 else None,
                "results": [serialize(m) for m in items],
            }
        )


class MediaDetail(PublicAPIView):
    """GET /api/v1/public/media/<id>"""

    def get(self, request, friendly_token):
        media = visible_media().prefetch_related("category", "tags").filter(friendly_token=friendly_token).first()
        if not media:
            return Response({"detail": "not found"}, status=404)
        return Response(serialize(media))


class GeoJSON(PublicAPIView):
    """GET /api/v1/public/geojson  地図用。撮影場所のある公開投稿を GeoJSON で返す（最大 MAX_FEATURES 件）。
    絞り込みは一覧と同じパラメータが使える。"""

    MAX_FEATURES = 2000

    def get(self, request):
        qs = filtered_media(request).filter(omoide_location__latitude__isnull=False, omoide_location__longitude__isnull=False)
        qs = sorted_media(qs, request.GET.get("sort") or "-captured")[: self.MAX_FEATURES]
        features = []
        for m in qs:
            loc = m.omoide_location
            features.append(
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [round(loc.longitude, 7), round(loc.latitude, 7)]},
                    "properties": {
                        "id": m.friendly_token,
                        "type": m.media_type,
                        "title": m.title,
                        "captured_at": timezone.localtime(loc.captured_at).isoformat() if loc.captured_at else None,
                        "thumbnail_url": absolute(m.thumbnail_url),
                        "page_url": absolute(m.get_absolute_url()),
                    },
                }
            )
        return Response({"type": "FeatureCollection", "features": features})


class CategoryList(PublicAPIView):
    """GET /api/v1/public/categories"""

    def get(self, request):
        qs = Category.objects.filter(is_rbac_category=False, media_count__gt=0).order_by("title")
        return Response(
            [
                {
                    "title": c.title,
                    "description": c.description,
                    "media_count": c.media_count,
                    "thumbnail_url": absolute(c.thumbnail_url),
                    "api_url": f"{base_url()}/api/v1/public/media?category={c.title}",
                }
                for c in qs
            ]
        )


class OEmbed(PublicAPIView):
    """GET /api/v1/public/oembed?url=<ページURL>&maxwidth=&maxheight=  (oEmbed 1.0, JSON)"""

    def get(self, request):
        url = request.GET.get("url", "")
        token = (parse_qs(urlparse(url).query).get("m") or [None])[0]
        media = visible_media().filter(friendly_token=token).first() if token else None
        if not media:
            return Response({"detail": "not found"}, status=404)

        width, height = 640, 360
        try:
            if request.GET.get("maxwidth"):
                width = min(width, int(request.GET["maxwidth"]))
                height = round(width * 9 / 16)
            if request.GET.get("maxheight"):
                height = min(height, int(request.GET["maxheight"]))
        except ValueError:
            pass

        data = {
            "version": "1.0",
            "title": media.title,
            "author_name": author(media),
            "provider_name": settings.PORTAL_NAME,
            "provider_url": base_url(),
            "thumbnail_url": absolute(media.thumbnail_url),
        }
        if media.media_type == "image":
            size = image_size(media)
            if size:
                scale = min(1, width / size[0], (int(request.GET["maxheight"]) if request.GET.get("maxheight", "").isdigit() else size[1]) / size[1])
                width, height = round(size[0] * scale), round(size[1] * scale)
            data.update({"type": "photo", "url": absolute(media.poster_url or media.original_media_url), "width": width, "height": height})
        else:
            data.update({"type": "video", "html": embed_html(media, width, height), "width": width, "height": height})
        return Response(data)
