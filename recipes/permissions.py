from rest_framework import permissions


class IsAuthorOrReadOnly(permissions.BasePermission):
    """
    Разрешает чтение (GET, HEAD, OPTIONS) всем пользователям,
    а изменение или удаление (PUT, PATCH, DELETE) — только автору объекта (или админу).
    """

    def has_object_permission(self, request, view, obj):
        # Безопасные методы (чтение) доступны всем
        if request.method in permissions.SAFE_METHODS:
            return True

        # Редактировать и удалять может только автор рецепта или суперпользователь/персонал
        return obj.author == request.user or request.user.is_staff


class IsCommentAuthorOrRecipeAuthor(permissions.BasePermission):
    """
    Права на комментарии:
    - Редактировать (PUT/PATCH) может только автор комментария (или админ).
    - Удалять (DELETE) может автор комментария, автор рецепта (под своим постом) или админ.
    """

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return True

        # Админ может всё
        if request.user.is_staff:
            return True

        # Удалять может и автор комментария, и автор рецепта
        if request.method == "DELETE":
            return obj.author == request.user or obj.recipe.author == request.user

        # Редактировать — только автор комментария
        return obj.author == request.user
