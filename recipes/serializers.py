from rest_framework import serializers
from .models import Category, Comment, Rating, Recipe


class CategorySerializer(serializers.ModelSerializer):
    """Сериализатор для категорий рецептов."""
    recipes_count = serializers.IntegerField(read_only=True)  # заполняется через annotate во вьюсете

    class Meta:
        model = Category
        fields = ("id", "name", "slug", "recipes_count")


class CommentSerializer(serializers.ModelSerializer):
    """Сериализатор для комментариев к рецепту."""
    author = serializers.ReadOnlyField(source="author.username")

    class Meta:
        model = Comment
        fields = ("id", "author", "text", "created_at", "updated_at")
        read_only_fields = ("id", "author", "created_at", "updated_at")


class RecipeListSerializer(serializers.ModelSerializer):
    """Короткий сериализатор для ленты (списка) рецептов."""
    author = serializers.ReadOnlyField(source="author.username")
    category_name = serializers.ReadOnlyField(source="category.name")
    category_slug = serializers.ReadOnlyField(source="category.slug")
    avg_rating = serializers.FloatField(read_only=True)  # из annotate во вьюсете (без N+1 запросов)
    count_ratings = serializers.IntegerField(read_only=True)  # из annotate во вьюсете

    class Meta:
        model = Recipe
        fields = (
            "id",
            "slug",
            "title",
            "image",
            "category",
            "category_name",
            "category_slug",
            "author",
            "cooking_time",
            "servings",
            "views_count",
            "avg_rating",
            "count_ratings",
            "published_at",
        )


class RecipeDetailSerializer(serializers.ModelSerializer):
    """Полный сериализатор для просмотра одного рецепта и создания/редактирования."""
    author = serializers.ReadOnlyField(source="author.username")
    category_name = serializers.ReadOnlyField(source="category.name")
    avg_rating = serializers.FloatField(read_only=True, default=0)
    count_ratings = serializers.IntegerField(read_only=True, default=0)
    comments = CommentSerializer(many=True, read_only=True)

    class Meta:
        model = Recipe
        fields = (
            "id",
            "slug",
            "title",
            "description",
            "ingredients",
            "steps",
            "image",
            "category",
            "category_name",
            "author",
            "cooking_time",
            "servings",
            "status",
            "views_count",
            "avg_rating",
            "count_ratings",
            "comments",
            "created_at",
            "published_at",
        )
        # Эти поля юзер не может подменить напрямую через API при создании/редактировании
        read_only_fields = ("id", "slug", "author", "status", "views_count", "created_at", "published_at")


class RatingInputSerializer(serializers.Serializer):
    """Входной сериализатор для оценки рецепта (от 1 до 5 звёзд)."""
    value = serializers.IntegerField(min_value=1, max_value=5)
