from rest_framework import generics, permissions
from .serializers import UserMeSerializer

class UserMeView(generics.RetrieveUpdateAPIView):
    """Просмотр (GET) и редактирование (PATCH/PUT) профиля текущего пользователя."""
    serializer_class = UserMeSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        # Возвращаем самого себя из текущего запроса (без передачи ID в URL)
        return self.request.user
