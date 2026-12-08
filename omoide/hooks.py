"""MediaCMS の media_init() から呼ばれる処理。"""

from .geo import save_location
from .privacy import strip_media_metadata


def prepare_original(media):
    """撮影場所・日時を保存してから、元ファイルのメタデータを削除する。

    メタデータを削除できたら True。消せなかった場合は False を返し、呼び出し側で非公開にする。
    """
    save_location(media)
    return strip_media_metadata(media)
