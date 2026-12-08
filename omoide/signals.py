from django.db.models.signals import post_delete
from django.dispatch import receiver

from files.models import Media

from . import imaging


@receiver(post_delete, sender=Media)
def remove_display_jpeg(sender, instance, **kwargs):
    if instance.media_file:
        imaging.remove_display(instance.media_file.path)
