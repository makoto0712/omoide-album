from django.contrib import admin

from .models import MediaLocation


@admin.register(MediaLocation)
class MediaLocationAdmin(admin.ModelAdmin):
    list_display = ("media", "captured_at", "latitude", "longitude", "source", "updated_at")
    list_filter = ("source",)
    search_fields = ("media__title", "media__friendly_token")
    raw_id_fields = ("media",)
    date_hierarchy = "captured_at"

    def save_model(self, request, obj, form, change):
        # 管理画面で直したものは、元ファイルからの再取得で上書きされないようにする
        if form.changed_data and set(form.changed_data) - {"source"}:
            obj.source = "manual"
        super().save_model(request, obj, form, change)
