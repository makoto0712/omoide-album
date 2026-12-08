from django.apps import AppConfig


class OmoideConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "omoide"
    verbose_name = "思い出アルバム拡張"

    def ready(self):
        from . import signals  # noqa: F401
