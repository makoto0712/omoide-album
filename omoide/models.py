from django.db import models


class MediaLocation(models.Model):
    """投稿の撮影場所と撮影日時。

    元ファイルからは位置情報を消すため、消す前に読み取った値をここに保存する。
    管理画面から修正・削除できる。
    """

    SOURCE_CHOICES = (
        ("exif", "写真のEXIF"),
        ("video", "動画のメタデータ"),
        ("manual", "手入力"),
    )

    media = models.OneToOneField("files.Media", on_delete=models.CASCADE, related_name="omoide_location")
    latitude = models.FloatField("緯度", null=True, blank=True)
    longitude = models.FloatField("経度", null=True, blank=True)
    altitude = models.FloatField("高度(m)", null=True, blank=True)
    captured_at = models.DateTimeField("撮影日時", null=True, blank=True, db_index=True)
    source = models.CharField("取得元", max_length=20, choices=SOURCE_CHOICES, default="exif")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "撮影場所・日時"
        verbose_name_plural = "撮影場所・日時"
        indexes = [models.Index(fields=["latitude", "longitude"])]

    def __str__(self):
        return f"{self.media.title} ({self.latitude}, {self.longitude})"

    @property
    def has_position(self):
        return self.latitude is not None and self.longitude is not None
