import pytest
from django.urls import reverse
from rest_framework import status

from recipes.models import Comment, Recipe


@pytest.mark.django_db
def test_api_recipe_list_shows_only_published(api_client, published_recipe, pro_user, category):
    """В публичном списке API видны только опубликованные рецепты, черновики скрыты."""
    Recipe.objects.create(
        title="Секретный черновик",
        author=pro_user,
        category=category,
        ingredients="Вода",
        steps="Вскипятить",
        cooking_time=5,
        status=Recipe.Status.DRAFT,
    )

    url = reverse("api-recipes-list")
    response = api_client.get(url)

    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 1
    assert response.data["results"][0]["slug"] == published_recipe.slug


@pytest.mark.django_db
def test_api_create_recipe_vip_publishes_immediately(api_client, vip_user, free_user, category):
    """VIP-автор публикует рецепт сразу без модерации, а FREE — отправляет на модерацию."""
    url = reverse("api-recipes-list")
    payload = {
        "title": "Фирменный стейк",
        "category": category.id,
        "ingredients": "Говядина, соль, перец",
        "steps": "Обжарить по 3 минуты",
        "cooking_time": 15,
        "servings": 2,
    }

    # 1. Создаёт VIP -> сразу PUBLISHED
    api_client.force_authenticate(user=vip_user)
    resp_vip = api_client.post(url, payload, format="json")
    assert resp_vip.status_code == status.HTTP_201_CREATED
    assert resp_vip.data["status"] == Recipe.Status.PUBLISHED

    # 2. Создаёт FREE -> статус PENDING (на модерации)
    payload["title"] = "Простая яичница"
    api_client.force_authenticate(user=free_user)
    resp_free = api_client.post(url, payload, format="json")
    assert resp_free.status_code == status.HTTP_201_CREATED
    assert resp_free.data["status"] == Recipe.Status.PENDING


@pytest.mark.django_db
def test_api_forbid_editing_foreign_recipe(api_client, published_recipe, pro_user):
    """Чужой пользователь не может редактировать чужой рецепт (получает 403 Forbidden)."""
    api_client.force_authenticate(user=pro_user)
    url = reverse("api-recipes-detail", kwargs={"slug": published_recipe.slug})

    response = api_client.patch(url, {"title": "Взломанный заголовок"}, format="json")
    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_api_recipe_author_can_delete_foreign_comment(api_client, published_recipe, free_user, pro_user):
    """Автор рецепта может удалить чужой комментарий под своим постом."""
    comment = Comment.objects.create(
        recipe=published_recipe,
        author=pro_user,
        text="Комментарий от другого пользователя",
    )

    # Логинимся как free_user (автор published_recipe) и удаляем коммент pro_user
    api_client.force_authenticate(user=free_user)
    url = reverse("api-comments-detail", kwargs={"pk": comment.id})
    response = api_client.delete(url)

    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert Comment.objects.filter(id=comment.id).exists() is False


@pytest.mark.django_db
def test_api_rate_recipe_and_forbid_self_rating(api_client, published_recipe, free_user, pro_user):
    """Автор не может оценить свой рецепт (400), а другой юзер — ставит оценку (200)."""
    url = reverse("api-recipes-rate", kwargs={"slug": published_recipe.slug})

    # Автор пытается оценить свой рецепт
    api_client.force_authenticate(user=free_user)
    resp_self = api_client.post(url, {"value": 5}, format="json")
    assert resp_self.status_code == status.HTTP_400_BAD_REQUEST

    # Другой юзер ставит 5 звёзд
    api_client.force_authenticate(user=pro_user)
    resp_other = api_client.post(url, {"value": 5}, format="json")
    assert resp_other.status_code == status.HTTP_200_OK
    assert resp_other.data["avg_rating"] == 5.0


@pytest.mark.django_db
def test_api_jwt_login_and_me_endpoint(api_client, pro_user):
    """Проверка получения JWT-токена и запроса профиля /api/v1/auth/me/."""
    login_url = reverse("token_obtain_pair")
    resp_login = api_client.post(
        login_url,
        {"email": pro_user.email, "password": "StrongPassword123!"},
        format="json",
    )
    assert resp_login.status_code == status.HTTP_200_OK
    access_token = resp_login.data["access"]

    # Передаём полученный JWT в заголовке Authorization
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
    me_url = reverse("api_user_me")
    resp_me = api_client.get(me_url)

    assert resp_me.status_code == status.HTTP_200_OK
    assert resp_me.data["username"] == pro_user.username
    assert resp_me.data["tier"] == "pro"

