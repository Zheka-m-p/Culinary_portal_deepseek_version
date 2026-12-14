from django.db.models import Avg, Count, Q, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status, viewsets, mixins
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Category, Comment, Rating, Recipe
from .permissions import IsAuthorOrReadOnly, IsCommentAuthorOrRecipeAuthor
from .serializers import (
    CategorySerializer,
    CommentSerializer,
    RatingInputSerializer,
    RecipeDetailSerializer,
    RecipeListSerializer,
)

class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    """Только чтение категорий (список и детально по slug)."""
    serializer_class = CategorySerializer
    permission_classes = [permissions.AllowAny]
    lookup_field = "slug"

    def get_queryset(self):
        # Считаем количество только опубликованных рецептов в каждой категории
        return Category.objects.annotate(
            recipes_count=Count("recipes", filter=Q(recipes__status=Recipe.Status.PUBLISHED))
        )

class RecipeViewSet(viewsets.ModelViewSet):
    """CRUD для рецептов + фильтрация, поиск, оценки и комментарии."""
    permission_classes = [permissions.IsAuthenticatedOrReadOnly, IsAuthorOrReadOnly]
    lookup_field = "slug"

    # Настройка фильтрации, поиска (?search=...) и сортировки (?ordering=...)
    filterset_fields = {
        "category__slug": ["exact"],
        "author__username": ["exact"],
        "cooking_time": ["lte", "gte"],
    }
    search_fields = ["title", "description", "ingredients"]
    ordering_fields = ["published_at", "created_at", "views_count", "cooking_time", "avg_rating"]
    ordering = ["-published_at", "-created_at"]

    def get_queryset(self):
        # Базовый оптимизированный запрос: подтягиваем автора и категорию, считаем средний рейтинг за 1 SQL-запрос
        qs = (
            Recipe.objects.select_related("author", "category")
            .prefetch_related("comments__author")
            .annotate(
                avg_rating=Coalesce(Avg("ratings__value"), Value(0.0)),
                count_ratings=Count("ratings", distinct=True),
            )
        )

        # Гости видят только опубликованные рецепты; авторизованные — опубликованные + свои черновики/на модерации
        if self.request.user.is_authenticated:
            return qs.filter(Q(status=Recipe.Status.PUBLISHED) | Q(author=self.request.user)).distinct()
        return qs.filter(status=Recipe.Status.PUBLISHED)

    def get_serializer_class(self):
        # Для списка отдаём облегчённый JSON, для просмотра одного рецепта и создания — полный
        if self.action == "list":
            return RecipeListSerializer
        return RecipeDetailSerializer

    def perform_create(self, serializer):
        # При создании через API: VIP публикуется сразу, остальные уходят на модерацию
        user = self.request.user
        if user.is_vip:
            serializer.save(author=user, status=Recipe.Status.PUBLISHED, published_at=timezone.now())
        else:
            serializer.save(author=user, status=Recipe.Status.PENDING)

    @extend_schema(request=RatingInputSerializer, responses={200: dict})
    @action(detail=True, methods=["post"], permission_classes=[permissions.IsAuthenticated])
    def rate(self, request, slug=None):
        """Поставить или обновить оценку рецепту (POST /api/v1/recipes/{slug}/rate/)."""
        recipe = self.get_object()
        if recipe.author == request.user:
            return Response(
                {"detail": "Нельзя оценивать собственный рецепт."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = RatingInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        Rating.objects.update_or_create(
            recipe=recipe,
            user=request.user,
            defaults={"value": serializer.validated_data["value"]},
        )
        return Response(
            {
                "detail": "Оценка сохранена.",
                "avg_rating": recipe.rating_avg,
                "count_ratings": recipe.rating_count,
            }
        )

    @extend_schema(request=CommentSerializer, responses={201: CommentSerializer})
    @action(detail=True, methods=["post"], permission_classes=[permissions.IsAuthenticated])
    def add_comment(self, request, slug=None):
        """Добавить комментарий к рецепту (POST /api/v1/recipes/{slug}/add_comment/)."""
        recipe = self.get_object()
        serializer = CommentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(recipe=recipe, author=request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class CommentViewSet(
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Редактирование (PATCH/PUT) и удаление (DELETE) комментариев (/api/v1/comments/{id}/)."""
    queryset = Comment.objects.select_related("author", "recipe__author")
    serializer_class = CommentSerializer
    permission_classes = [permissions.IsAuthenticated, IsCommentAuthorOrRecipeAuthor]
