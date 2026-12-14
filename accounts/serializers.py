from rest_framework import serializers
from .models import User

class UserMeSerializer(serializers.ModelSerializer):
    """Сериализатор профиля текущего авторизованного пользователя."""
    tier = serializers.ReadOnlyField()  # вычисляемый тариф (free / pro / vip)
    is_vip = serializers.ReadOnlyField()
    max_published_per_day = serializers.ReadOnlyField()
    max_pending = serializers.ReadOnlyField()
    max_attempts_per_day = serializers.ReadOnlyField()

    subscription_expires_at = serializers.DateTimeField(
        source="active_subscription.expires_at",
        read_only=True,
        default=None,
    )
    auto_renew = serializers.BooleanField(
        source="active_subscription.auto_renew",
        read_only=True,
        default=False,
    )

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "avatar",
            "bio",
            "tier",
            "is_vip",
            "max_published_per_day",
            "max_pending",
            "max_attempts_per_day",
            "subscription_expires_at",
            "auto_renew",
            "date_joined",
        )
        # Эти поля нельзя изменить напрямую через PATCH /api/v1/auth/me/
        read_only_fields = (
            "id",
            "email",
            "tier",
            "is_vip",
            "max_published_per_day",
            "max_pending",
            "max_attempts_per_day",
            "subscription_expires_at",
            "auto_renew",
            "date_joined",
        )
