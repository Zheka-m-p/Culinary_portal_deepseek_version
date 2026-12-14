from rest_framework import permissions, viewsets
from .models import Plan
from .serializers import PlanSerializer

class PlanViewSet(viewsets.ReadOnlyModelViewSet):
    """Только чтение активных тарифных планов (GET /api/v1/plans/)."""
    queryset = Plan.objects.filter(is_active=True)
    serializer_class = PlanSerializer
    permission_classes = [permissions.AllowAny]
