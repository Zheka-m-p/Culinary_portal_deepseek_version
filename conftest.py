from datetime import timedelta
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from recipes.models import Category, Recipe
from subscriptions.models import Plan, Subscription, SubscriptionTier

@pytest.fixture
def api_client():
    """Клиент для отправки HTTP-запросов в REST API."""
    return APIClient()

@pytest.fixture
def free_user(db):
    """Обычный активный пользователь с тарифом FREE."""
    return User.objects.create_user(
        email="free@example.com",
        username="chef_free",
        password="StrongPassword123!",
        is_active=True,
    )

@pytest.fixture
def pro_user(db):
    """Пользователь с активной подпиской PRO на 30 дней."""
    user = User.objects.create_user(
        email="pro@example.com",
        username="chef_pro",
        password="StrongPassword123!",
        is_active=True,
    )
    Subscription.objects.create(
        user=user,
        tier=SubscriptionTier.PRO,
        status=Subscription.Status.ACTIVE,
        expires_at=timezone.now() + timedelta(days=30),
    )
    return user

@pytest.fixture
def vip_user(db):
    """Пользователь с активной подпиской VIP на 30 дней."""
    user = User.objects.create_user(
        email="vip@example.com",
        username="chef_vip",
        password="StrongPassword123!",
        is_active=True,
    )
    Subscription.objects.create(
        user=user,
        tier=SubscriptionTier.VIP,
        status=Subscription.Status.ACTIVE,
        expires_at=timezone.now() + timedelta(days=30),
    )
    return user

@pytest.fixture
def category(db):
    """Тестовая категория рецептов."""
    return Category.objects.create(name="Десерты", slug="deserts")

@pytest.fixture
def published_recipe(db, free_user, category):
    """Опубликованный рецепт от free_user."""
    return Recipe.objects.create(
        title="Шарлотка с яблоками",
        author=free_user,
        category=category,
        ingredients="Яблоки, мука, яйца, сахар",
        steps="Смешать и запечь 35 минут",
        cooking_time=45,
        servings=4,
        status=Recipe.Status.PUBLISHED,
        published_at=timezone.now(),
    )

@pytest.fixture
def pro_plan(db):
    """Платный тарифный план PRO в каталоге."""
    return Plan.objects.create(
        name="PRO на 1 месяц",
        slug="pro-month",
        tier=SubscriptionTier.PRO,
        price="199.00",
        duration_days=30,
        is_active=True,
    )
