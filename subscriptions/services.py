import uuid
from django.conf import settings
from django.urls import reverse
from yookassa import Configuration, Payment as YooPayment


from datetime import timedelta
from django.db import transaction
from django.utils import timezone

from .models import Payment, Plan, Subscription

# Инициализируем SDK ЮKassa ключами из settings.py
Configuration.account_id = settings.YOOKASSA_SHOP_ID
Configuration.secret_key = settings.YOOKASSA_SECRET_KEY


def create_yookassa_payment(user, plan: Plan, request) -> str:
    """
    Создаёт платёж в ЮKassa, сохраняет запись Payment в БД
    и возвращает ссылку (confirmation_url), куда отправить пользователя для оплаты.
    """
    # Формируем полный URL, куда ЮKassa вернёт юзера после оплаты
    return_url = request.build_absolute_uri(reverse("subscriptions:payment_success"))

    # Запрос к API ЮKassa (idempotency_key защищает от случайного двойного списания)
    yoo_payment = YooPayment.create(
        {
            "amount": {
                "value": f"{plan.price:.2f}",
                "currency": "RUB",
            },
            "confirmation": {
                "type": "redirect",
                "return_url": return_url,
            },
            "capture": True,  # Сразу списываем деньги (одностадийный платёж)
            "save_payment_method": True, # Разрешаем сохранить карту для автопродления
            "description": f"Подписка «{plan.name}» для {user.email}",
            "metadata": {
                "user_id": str(user.id),
                "plan_id": str(plan.id),
            },
        },
        uuid.uuid4(),
    )

    # Сохраняем попытку оплаты в нашу БД со статусом pending
    Payment.objects.create(
        user=user,
        plan=plan,
        yookassa_payment_id=yoo_payment.id,
        amount=plan.price,
        status=Payment.Status.PENDING,
    )

    # Возвращаем ссылку на платёжную форму ЮKassa
    return yoo_payment.confirmation.confirmation_url


@transaction.atomic
def process_yookassa_webhook(yookassa_payment_id: str) -> bool:
    """
    Проверяет реальный статус платежа через API ЮKassa,
    обновляет Payment и создаёт/продлевает Subscription.
    """
    # Блокируем строку платежа в БД, чтобы два одновременных вебхука не выдали подписку дважды
    payment = (
        Payment.objects.select_for_update()
        .select_related("user", "plan")
        .filter(yookassa_payment_id=yookassa_payment_id)
        .first()
    )
    if not payment:
        return False

    # Если платёж уже был обработан ранее — просто выходим (идемпотентность!)
    if payment.status == Payment.Status.SUCCEEDED:
        return True

    # Делаем контрольный запрос в ЮKassa (защита от поддельных вебхуков)
    yoo_payment = YooPayment.find_one(yookassa_payment_id)

    if yoo_payment.status == "succeeded":
        now = timezone.now()
        payment.status = Payment.Status.SUCCEEDED
        payment.paid_at = now
        payment.save(update_fields=["status", "paid_at"])

        payment_method_id = ""  # Достаём токен сохранённой карты (если пользователь разрешил запоминание)
        if getattr(yoo_payment, "payment_method", None) and yoo_payment.payment_method.saved:
            payment_method_id = yoo_payment.payment_method.id

        # Проверяем, есть ли уже активная подписка того же уровня, чтобы продлить её
        active_sub = (
            Subscription.objects.filter(
                user=payment.user,
                tier=payment.plan.tier,
                status=Subscription.Status.ACTIVE,
                expires_at__gt=now,
            )
            .order_by("-expires_at")
            .first()
        )

        if active_sub:
            active_sub.expires_at += timedelta(days=payment.plan.duration_days)
            update_fields = ["expires_at"]
            if payment_method_id:
                active_sub.yookassa_payment_method_id = payment_method_id
                active_sub.auto_renew = True
                update_fields.extend(["yookassa_payment_method_id", "auto_renew"])
            active_sub.save(update_fields=update_fields)
            subscription = active_sub
        else:
            subscription = Subscription.objects.create(
                user=payment.user,
                plan=payment.plan,
                tier=payment.plan.tier,
                status=Subscription.Status.ACTIVE,
                starts_at=now,
                expires_at=now + timedelta(days=payment.plan.duration_days),
                auto_renew=bool(payment_method_id),
                yookassa_payment_method_id=payment_method_id,
            )

        payment.subscription = subscription
        payment.save(update_fields=["subscription"])
        return True

    elif yoo_payment.status == "canceled":
        payment.status = Payment.Status.CANCELED
        payment.save(update_fields=["status"])

    return False



def charge_recurrent_payment(subscription: Subscription) -> bool:
    """Создаёт рекуррентный (автоматический) платёж по сохранённому payment_method_id."""
    if not subscription.plan or not subscription.yookassa_payment_method_id:
        return False

    yoo_payment = YooPayment.create(
        {
            "amount": {
                "value": f"{subscription.plan.price:.2f}",
                "currency": "RUB",
            },
            "capture": True,
            "payment_method_id": subscription.yookassa_payment_method_id,
            "description": f"Автопродление подписки «{subscription.plan.name}» для {subscription.user.email}",
            "metadata": {
                "user_id": str(subscription.user.id),
                "plan_id": str(subscription.plan.id),
                "is_recurrent": "true",
            },
        },
        uuid.uuid4(),
    )

    Payment.objects.create(
        user=subscription.user,
        plan=subscription.plan,
        yookassa_payment_id=yoo_payment.id,
        amount=subscription.plan.price,
        status=Payment.Status.PENDING,
    )

    # Если ЮKassa провела автосписание мгновенно — сразу продлеваем подписку
    if yoo_payment.status == "succeeded":
        return process_yookassa_webhook(yoo_payment.id)
    return False


