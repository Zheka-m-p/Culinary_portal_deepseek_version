from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.contrib.auth.validators import ASCIIUsernameValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from django.utils import timezone
from django.utils.functional import cached_property
from subscriptions.models import SubscriptionTier


class UserManager(BaseUserManager):
    """Manager with email as identifier and auto-generated username."""

    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("Email is required")
        email = self.normalize_email(email)

        # Auto-generate username from email local-part if not provided
        if not extra_fields.get("username"):
            base = (email.split("@")[0] or "user")[:30]
            username = base
            counter = 1
            while self.model.objects.filter(username=username).exists():
                suffix = str(counter)
                username = f"{base[:30 - len(suffix)]}{suffix}"
                counter += 1
            extra_fields["username"] = username

        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    """Custom user: login by email OR username; registration by email."""

    # Переопределяем username из AbstractUser: только латиница, цифры, @/./+/-/_
    # Стандартный UnicodeUsernameValidator пропускает кириллицу — нам это не нужно,
    # иначе будут ники вида "ИванПовар" и URL профиля придётся энкодить.
    username = models.CharField(
        _("username"),
        max_length=150,
        unique=True,
        help_text=_("Только латиница, цифры и @/./+/-/_. Например: chef_ivan."),
        validators=[ASCIIUsernameValidator()],
        error_messages={"unique": _("Пользователь с таким именем уже существует.")},
    )

    email = models.EmailField(_("email address"), unique=True)

    # Аватар. upload_to="avatars/%Y/%m/" — раскладка по папкам, как у рецептов.
    # blank=True — необязательное. null=True НЕ ставим: пустая строка "" — это норма для ImageField.
    avatar = models.ImageField(
        _("avatar"),
        upload_to="avatars/%Y/%m/",
        blank=True,
        help_text=_("Необязательно. JPG/PNG, до 5 МБ."),
    )

    # "О себе" — пара предложений.
    bio = models.TextField(
        _("bio"),
        max_length=500,
        blank=True,
        help_text=_("Необязательно. Расскажите о своих кулинарных предпочтениях."),
    )

    # --- НОВОЕ ПОЛЕ ДЛЯ БАНА ---
    ban_reason = models.TextField(
        _("причина блокировки"),
        blank=True,
        help_text=_("Заполните, если хотите забанить пользователя. Оставьте пустым для разбана."),
    )

    # --- 2FA (Двухфакторная аутентификация по QR-кодам и гугл-аунтефикатору) ---
    otp_secret = models.CharField(
        _("секрет 2FA"),
        max_length=32,
        blank=True,
        help_text=_("Секретный ключ для Google Authenticator. Не редактируйте вручную."),
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []  # username is auto-generated

    objects = UserManager()

    # --- ТАРИФ ПОЛЬЗОВАТЕЛЯ ---
    Tier = SubscriptionTier  # оставляем алиас, чтобы старый код User.Tier.FREE / PRO / VIP не сломался

    @cached_property
    def tier(self) -> str:
        """Актуальный тариф на основе действующей подписки."""
        active_tiers = set(
            self.subscriptions.filter(
                status="active",
                expires_at__gt=timezone.now(),
            ).values_list("tier", flat=True)
        )
        if self.Tier.VIP in active_tiers:
            return self.Tier.VIP
        if self.Tier.PRO in active_tiers:
            return self.Tier.PRO
        return self.Tier.FREE

    @cached_property
    def active_subscription(self):
        """Возвращает объект текущей активной подписки (или None)."""
        return (
            self.subscriptions.filter(
                status="active",
                expires_at__gt=timezone.now(),
            )
            .order_by("-expires_at")
            .first()
        )


    # --- ЛИМИТЫ ПО ТАРИФАМ ---
    @property
    def max_published_per_day(self) -> int:
        """Сколько рецептов можно опубликовать за календарные сутки."""
        return {
            self.Tier.FREE: 2,
            self.Tier.PRO: 5,
            self.Tier.VIP: 10,
        }.get(self.tier, 2)

    @property
    def max_pending(self) -> int:
        """Сколько рецептов может одновременно висеть на модерации."""
        return {
            self.Tier.FREE: 2,
            self.Tier.PRO: 5,
            self.Tier.VIP: 10,
        }.get(self.tier, 2)

    @property
    def max_attempts_per_day(self) -> int:
        """Сколько раз за сутки можно нажать «На модерацию» (включая доработки)."""
        return {
            self.Tier.FREE: 5,
            self.Tier.PRO: 12,
            self.Tier.VIP: 20,
        }.get(self.tier, 5)

    @property
    def is_vip(self) -> bool:
        """VIP-юзеры публикуются сразу, без премодерации."""
        return self.tier == self.Tier.VIP

    def __str__(self):
        return self.username

    def get_absolute_url(self):
        from django.urls import reverse
        # Возвращает URL публичного профиля (например: /accounts/profile/username/)
        return reverse("accounts:profile_detail", kwargs={"username": self.username})

    def save(self, *args, **kwargs):
        """Защита от 'зомби-состояния'.

        Если в поле ban_reason есть текст, мы принудительно выключаем is_active.
        Таким образом, даже если админ в админке случайно поставит галочку is_active,
        система при сохранении снова её снимет.
        """
        if self.ban_reason:
            self.is_active = False

        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """При удалении юзера — удалить его аватар с диска.

        Иначе файлы в media/avatars/ будут копиться мёртвым грузом.
        super().delete() вызываем В КОНЦЕ, чтобы если удаление из БД упадёт,
        файл не пропал зря.
        """
        avatar = self.avatar
        result = super().delete(*args, **kwargs)
        if avatar:
            avatar.delete(save=False)
        return result

    def set_unusable_password(self):
        """Не даём django-allauth затирать пароль у уже активного пользователя
        при входе/связывании через соцсеть (Google/GitHub)."""
        if self.pk and self.is_active and self.has_usable_password():
            return
        super().set_unusable_password()
