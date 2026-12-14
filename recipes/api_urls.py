from rest_framework.routers import DefaultRouter
from .api_views import CategoryViewSet, RecipeViewSet

router = DefaultRouter()
router.register(r"categories", CategoryViewSet, basename="api-categories")
router.register(r"recipes", RecipeViewSet, basename="api-recipes")

urlpatterns = router.urls
