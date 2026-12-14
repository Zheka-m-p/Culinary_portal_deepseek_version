from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from accounts.api_views import UserMeView, UserRegisterView
from subscriptions.api_views import PlanViewSet

urlpatterns = [
    path("admin/", admin.site.urls),
    path("auth/", include("allauth.urls")), # для вхда через аккаунты
    path("accounts/", include("accounts.urls")),
    path("recipes/", include("recipes.urls")),
    path("subscriptions/", include("subscriptions.urls")),

    # --- API v1: Аутентификация (JWT) ---
    path("api/v1/auth/login/", TokenObtainPairView.as_view(), name="token_obtain_pair"),     # получить access + refresh токены
    path("api/v1/auth/register/", UserRegisterView.as_view(), name="api_user_register"),
    path("api/v1/auth/refresh/", TokenRefreshView.as_view(), name="token_refresh"),  # обновить access по refresh-токену
    path("api/v1/", include("recipes.api_urls")),

    # --- API v1: Документация Swagger / OpenAPI ---
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),  # сырой YAML/JSON файл схемы
    path("api/v1/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"), # красивый интерфейс в браузере

    path("api/v1/auth/me/", UserMeView.as_view(), name="api_user_me"), # GET — получить свой профиль, тариф и лимиты; PATCH — обновить имя/аватар/bio
    path("api/v1/plans/",PlanViewSet.as_view({"get": "list"}),name="api_plan_list",),
    path("api/v1/plans/<int:pk>/buy/",PlanViewSet.as_view({"post": "buy"}),name="api_plan_buy"),


    # Редирект с корня на список рецептов, чтобы "/" не давал 404.
    # permanent=False — временный (302), а не постоянный (301),
    # чтобы браузеры не кэшировали редирект. На проде можно поменять на True.
    path("", RedirectView.as_view(pattern_name="recipes:recipe_list", permanent=False)),
]

# В DEBUG=True Django сам отдаёт файлы из MEDIA_ROOT по URL-префиксу MEDIA_URL.
# На продакшене это делает Nginx/S3, поэтому блок обёрнут в if DEBUG.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)