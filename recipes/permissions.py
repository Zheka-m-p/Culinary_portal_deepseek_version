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
