from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils import timezone

from files.models import Category

from .api import listable_media, location_of, parse_date, sorted_media

TIMELINE_PAGE_SIZE = 60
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
