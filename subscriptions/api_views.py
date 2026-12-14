from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Plan
from .serializers import PlanSerializer
from .services import create_yookassa_payment

class PlanViewSet(viewsets.ReadOnlyModelViewSet):
    """Список тарифов (GET /api/v1/plans/) и покупка (POST /api/v1/plans/{id}/buy/)."""
    queryset = Plan.objects.filter(is_active=True)
    serializer_class = PlanSerializer
    permission_classes = [permissions.AllowAny]

    @extend_schema(request=None, responses={200: dict})
    @action(detail=True, methods=["post"], permission_classes=[permissions.IsAuthenticated])
    def buy(self, request, pk=None):
        """Создать платёж в ЮKassa для выбранного тарифа и вернуть ссылку на оплату."""
        plan = self.get_object()
        try:
            confirmation_url = create_yookassa_payment(request.user, plan, request)
            return Response({"confirmation_url": confirmation_url}, status=status.HTTP_200_OK)
        except Exception as e:
            return Response(
                {"detail": f"Не удалось создать платёж: {e}"},
                status=status.HTTP_502_BAD_GATEWAY,
            )
