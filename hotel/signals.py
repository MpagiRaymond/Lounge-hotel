from django.db.models.signals import post_save
from django.dispatch import receiver

from . import ai_services
from .models import GuestComment


@receiver(post_save, sender=GuestComment)
def classify_guest_comment(sender, instance: GuestComment, created, **kwargs):
    if not created:
        return
    if instance.ai_sentiment:
        return
    verdict = ai_services.analyze_guest_feedback(instance.body)
    sentiment = verdict.get("sentiment") or "neutral"
    topics = verdict.get("topics") or []
    GuestComment.objects.filter(pk=instance.pk).update(
        ai_sentiment=sentiment,
        ai_topics=topics,
    )
