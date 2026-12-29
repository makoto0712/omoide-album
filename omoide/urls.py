from django.urls import path

from . import api, views

urlpatterns = [
    path("map", views.map_view, name="omoide_map"),
    path("timeline", views.timeline_view, name="omoide_timeline"),
    path("review", views.review_view, name="omoide_review"),
    path("rules", views.rules_view, name="omoide_rules"),
    path("api/v1/public/media", api.MediaList.as_view(), name="omoide_media_list"),
    path("api/v1/public/media/<str:friendly_token>", api.MediaDetail.as_view(), name="omoide_media_detail"),
    path("api/v1/public/categories", api.CategoryList.as_view(), name="omoide_categories"),
    path("api/v1/public/geojson", api.GeoJSON.as_view(), name="omoide_geojson"),
    path("api/v1/public/oembed", api.OEmbed.as_view(), name="omoide_oembed"),
]
