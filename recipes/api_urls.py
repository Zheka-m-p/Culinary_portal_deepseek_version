from rest_framework.routers import DefaultRouter
from .api_views import CategoryViewSet, RecipeViewSet, CommentViewSet

router = DefaultRouter()
router.register(r"categories", CategoryViewSet, basename="api-categories")
router.register(r"recipes", RecipeViewSet, basename="api-recipes")
router.register(r"comments", CommentViewSet, basename="api-comments")

urlpatterns = router.urls

