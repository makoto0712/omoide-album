from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.utils import timezone

from files.methods import is_mediacms_editor
from files.models import Category

from .api import listable_media, location_of, parse_date, sorted_media
from .review import pending_media

TIMELINE_PAGE_SIZE = 60
REVIEW_PAGE_SIZE = 40
WEEKDAYS = "月火水木金土日"


def map_view(request):
    categories = Category.objects.filter(is_rbac_category=False, media_count__gt=0).order_by("title")
    return render(request, "omoide/map.html", {"categories": categories, "selected": request.GET.get("category", "")})


def timeline_view(request):
    qs = listable_media().prefetch_related("category")
    category = request.GET.get("category", "")
    if category:
        qs = qs.filter(category__title=category)
    start, end = parse_date(request.GET.get("from")), parse_date(request.GET.get("to"), end=True)
    if start:
        qs = qs.filter(omoide_location__captured_at__gte=start)
    if end:
        qs = qs.filter(omoide_location__captured_at__lte=end)
    order = "-captured" if request.GET.get("order") == "new" else "captured"
    page = Paginator(sorted_media(qs, order), TIMELINE_PAGE_SIZE).get_page(request.GET.get("page"))

    items = []
    for m in page.object_list:
        loc = location_of(m)
        when = timezone.localtime(loc.captured_at) if loc and loc.captured_at else timezone.localtime(m.add_date)
        items.append(
            {
                "media": m,
                "when": when,
                "day": when.date(),
                "day_label": f"{when.year}年{when.month}月{when.day}日（{WEEKDAYS[when.weekday()]}）",
                "estimated": not (loc and loc.captured_at),
                "lat": loc.latitude if loc and loc.has_position else None,
                "lng": loc.longitude if loc and loc.has_position else None,
            }
        )
    categories = Category.objects.filter(is_rbac_category=False, media_count__gt=0).order_by("title")
    params = request.GET.copy()
    params.pop("page", None)
    return render(
        request,
        "omoide/timeline.html",
        {"items": items, "page": page, "categories": categories, "selected": category, "order": order, "query": params.urlencode()},
    )


def rules_view(request):
    return render(request, "omoide/rules.html")


@login_required
def review_view(request):
    """確認待ちの投稿の一覧（管理者・編集者だけ）。選んだ投稿をまとめて公開・見送りにする。"""
    if not is_mediacms_editor(request.user):
        raise PermissionDenied

    if request.method == "POST":
        action = request.POST.get("action")
        if action not in ("approve", "decline"):
            return HttpResponseBadRequest("action は approve か decline です")
        for media in pending_media().filter(friendly_token__in=request.POST.getlist("media")):
            if action == "approve":
                media.is_reviewed = True
                media.save(update_fields=["is_reviewed", "listable"])
            else:
                # 投稿者だけが見られる状態にして一覧から外す。投稿者が公開に戻すと、また確認待ちになる
                media.state = "private"
                media.save(update_fields=["state", "listable"])
        return redirect("omoide_review")

    media = pending_media().select_related("user", "omoide_location").prefetch_related("category").order_by("add_date", "pk")
    page = Paginator(media, REVIEW_PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "omoide/review.html", {"page": page})
