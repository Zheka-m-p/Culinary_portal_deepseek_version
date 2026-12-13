from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class SubscriptionTier(models.TextChoices):
    FREE = "free", _("FREE")
    PRO = "pro", _("PRO")
    VIP = "vip", _("VIP")


class Plan(models.Model):
    """Тарифный план (например: PRO на 30 дней, VIP на 30 дней)."""

    name = models.CharField(_("название"), max_length=100)
    slug = models.SlugField(_("код тарифа"), unique=True)  # например: pro-month, vip-month
    tier = models.CharField(
        _("уровень доступа"),
        max_length=10,
        choices=SubscriptionTier.choices,
        default=SubscriptionTier.FREE,
    )
    price = models.DecimalField(_("цена (руб.)"), max_digits=10, decimal_places=2)
    duration_days = models.PositiveIntegerField(_("длительность (дней)"), default=30)
    is_active = models.BooleanField(_("доступен для покупки"), default=True)

    class Meta:
        verbose_name = _("тарифный план")
        verbose_name_plural = _("тарифные планы")
        ordering = ["price"]

    def __str__(self):
        return f"{self.name} — {self.price} ₽ ({self.duration_days} дн.)"


class Subscription(models.Model):
    """Факт выданной/оплаченной подписки пользователя."""

    class Status(models.TextChoices):
        ACTIVE = "active", _("Активна")
        EXPIRED = "expired", _("Истекла")
        CANCELED = "canceled", _("Отменена")

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="subscriptions",
        verbose_name=_("пользователь"),
    )
    plan = models.ForeignKey(
        Plan,
        on_delete=models.PROTECT,
        related_name="subscriptions",
        verbose_name=_("тариф"),
        null=True,
        blank=True,  # можно выдать подписку вручную из админки без привязки к плану
    )
    tier = models.CharField(
        _("уровень доступа"),
        max_length=10,
        choices=SubscriptionTier.choices,
        default=SubscriptionTier.FREE,
    )
    status = models.CharField(
        _("статус"),
        max_length=15,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    starts_at = models.DateTimeField(_("дата начала"), default=timezone.now)
    expires_at = models.DateTimeField(_("действует до"), db_index=True)

    auto_renew = models.BooleanField(_("автопродление"), default=True)
    yookassa_payment_method_id = models.CharField(
        _("ID способа оплаты ЮKassa"),
        max_length=64,
        blank=True,
        help_text=_("Токен привязанной карты для рекуррентных списаний."),
    )


    class Meta:
        verbose_name = _("подписка")
        verbose_name_plural = _("подписки")
        ordering = ["-expires_at"]

    def __str__(self):
        return f"{self.user} — {self.get_tier_display()} до {self.expires_at:%d.%m.%Y}"

    @property
    def is_valid(self) -> bool:
        return self.status == self.Status.ACTIVE and self.expires_at > timezone.now()


class Payment(models.Model):
    """Платёж через ЮKassa (попытка оплаты и её результат)."""

    class Status(models.TextChoices):
        PENDING = "pending", _("Ожидает оплаты")
        SUCCEEDED = "succeeded", _("Оплачен")
        CANCELED = "canceled", _("Отменён")

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="payments",
        verbose_name=_("пользователь"),
    )
    plan = models.ForeignKey(
        Plan,
        on_delete=models.PROTECT,
        related_name="payments",
        verbose_name=_("тариф"),
    )
    subscription = models.OneToOneField(
        Subscription,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payment",
        verbose_name=_("созданная подписка"),
    )
    yookassa_payment_id = models.CharField(
        _("ID платежа в ЮKassa"),
        max_length=64,
        unique=True,
        db_index=True,
    )
    amount = models.DecimalField(_("сумма"), max_digits=10, decimal_places=2)
    status = models.CharField(
        _("статус"),
        max_length=15,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    created_at = models.DateTimeField(_("создан"), auto_now_add=True)
    paid_at = models.DateTimeField(_("оплачен"), null=True, blank=True)

    class Meta:
        verbose_name = _("платёж")
        verbose_name_plural = _("платежи")
        ordering = ["-created_at"]

    def __str__(self):
        return f"Платёж {self.yookassa_payment_id} ({self.get_status_display()})"
