from rest_framework import serializers
from .models import Plan

class PlanSerializer(serializers.ModelSerializer):
    """Сериализатор для списка активных тарифных планов."""

    class Meta:
        model = Plan
        fields = ("id", "name", "slug", "tier", "price", "duration_days")
