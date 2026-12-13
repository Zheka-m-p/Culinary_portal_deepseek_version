from datetime import timedelta
from celery import shared_task
from django.utils import timezone

from .models import Subscription
from .services import charge_recurrent_payment


@shared_task
def deactivate_expired_subscriptions():
    """Переводит истекшие активные подписки в статус EXPIRED."""
    now = timezone.now()
    expired_count = Subscription.objects.filter(
        status=Subscription.Status.ACTIVE,
        expires_at__lte=now,
    ).update(status=Subscription.Status.EXPIRED)
    return f"Деактивировано истекших подписок: {expired_count}"


@shared_task
def process_expiring_subscriptions():
    """Находит подписки, истекающие в ближайшие 24 часа, и пытается продлить их."""
    now = timezone.now()
    threshold = now + timedelta(hours=24)

    expiring_subs = Subscription.objects.select_related("user", "plan").filter(
        status=Subscription.Status.ACTIVE,
        auto_renew=True,
        expires_at__gt=now,
        expires_at__lte=threshold,
    ).exclude(yookassa_payment_method_id="")

    renewed_count = 0
    for sub in expiring_subs:
        if charge_recurrent_payment(sub):
            renewed_count += 1

    return f"Продлено подписок: {renewed_count}"
