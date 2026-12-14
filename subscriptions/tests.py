from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.utils import timezone

from subscriptions.models import Payment, Subscription, SubscriptionTier
from subscriptions.services import process_yookassa_webhook

def test_user_tiers_and_limits(free_user, pro_user, vip_user):
    """Проверяем расчёт тарифа и лимитов для FREE, PRO и VIP."""
    assert free_user.tier == SubscriptionTier.FREE
    assert free_user.max_published_per_day == 2
    assert free_user.is_vip is False

    assert pro_user.tier == SubscriptionTier.PRO
    assert pro_user.max_published_per_day == 5
    assert pro_user.is_vip is False

    assert vip_user.tier == SubscriptionTier.VIP
    assert vip_user.max_published_per_day == 10
    assert vip_user.is_vip is True

@pytest.mark.django_db
def test_expired_subscription_falls_back_to_free(pro_user):
    """Если срок подписки истёк вчера, user.tier должен автоматически вернуться на FREE."""
    sub = pro_user.subscriptions.first()
    sub.expires_at = timezone.now() - timedelta(days=1)
    sub.save()

    # Сбрасываем кэш cached_property у экземпляра объекта
    pro_user.__dict__.pop("tier", None)
    assert pro_user.tier == SubscriptionTier.FREE

@pytest.mark.django_db
@patch("subscriptions.services.YooPayment.find_one")
def test_webhook_succeeded_creates_subscription(mock_find_one, free_user, pro_plan):
    """Успешный вебхук от ЮKassa меняет статус платежа на SUCCEEDED и выдаёт подписку PRO."""
    payment = Payment.objects.create(
        user=free_user,
        plan=pro_plan,
        yookassa_payment_id="test_yoo_123",
        amount=pro_plan.price,
        status=Payment.Status.PENDING,
    )

    # Подменяем ответ API ЮKassa
    mock_find_one.return_value = SimpleNamespace(
        status="succeeded",
        payment_method=SimpleNamespace(saved=True, id="pm_saved_999"),
    )

    result = process_yookassa_webhook("test_yoo_123")
    payment.refresh_from_db()

    assert result is True
    assert payment.status == Payment.Status.SUCCEEDED
    assert payment.subscription is not None
    assert payment.subscription.tier == SubscriptionTier.PRO
    assert payment.subscription.yookassa_payment_method_id == "pm_saved_999"

@pytest.mark.django_db
@patch("subscriptions.services.YooPayment.find_one")
def test_webhook_canceled_does_not_grant_subscription(mock_find_one, free_user, pro_plan):
    """Отменённый платёж в ЮKassa переводит Payment в CANCELED и НЕ выдаёт подписку."""
    payment = Payment.objects.create(
        user=free_user,
        plan=pro_plan,
        yookassa_payment_id="test_yoo_cancel",
        amount=pro_plan.price,
        status=Payment.Status.PENDING,
    )
    mock_find_one.return_value = SimpleNamespace(status="canceled")

    result = process_yookassa_webhook("test_yoo_cancel")
    payment.refresh_from_db()

    assert result is False
    assert payment.status == Payment.Status.CANCELED
    assert Subscription.objects.filter(user=free_user).exists() is False
