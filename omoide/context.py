from django.conf import settings

DEFAULT_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
DEFAULT_TILE_ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'


def map_settings():
    return {
        "tile_url": getattr(settings, "OMOIDE_MAP_TILE_URL", DEFAULT_TILE_URL),
        "tile_attribution": getattr(settings, "OMOIDE_MAP_TILE_ATTRIBUTION", DEFAULT_TILE_ATTRIBUTION),
        # 日時はサイトの時間帯で表示する（見る人のブラウザの時間帯に左右されない）
        "time_zone": settings.TIME_ZONE,
        # 投稿が無いときの初期表示位置 [緯度, 経度, ズーム]
        "default_center": getattr(settings, "OMOIDE_MAP_DEFAULT_CENTER", [35.681, 139.767, 11]),
    }


def processor(request):
    """テンプレート共通の値（settings の TEMPLATES に登録）。"""
    return {
        "omoide_map": map_settings(),
        "omoide_review_required": not settings.MEDIA_IS_REVIEWED,
        # 利用規約に出す運営者の名前。空なら名前を出さない
        "omoide_operator_name": getattr(settings, "OMOIDE_OPERATOR_NAME", ""),
    }
