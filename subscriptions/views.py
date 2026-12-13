from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.views.generic import ListView, TemplateView

from .models import Plan
from .services import create_yookassa_payment, process_yookassa_webhook

import json
from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt



class PlanListView(ListView):
    """Страница со списком тарифных планов."""
    model = Plan
    template_name = "subscriptions/plan_list.html"
    context_object_name = "plans"

    def get_queryset(self):
        return Plan.objects.filter(is_active=True)


class CreatePaymentView(LoginRequiredMixin, View):
    """Создаёт платёж и перенаправляет пользователя на страницу оплаты ЮKassa."""

    def post(self, request, plan_id):
        plan = get_object_or_404(Plan, id=plan_id, is_active=True)
        try:
            confirmation_url = create_yookassa_payment(request.user, plan, request)
            return redirect(confirmation_url)
        except Exception as e:
            messages.error(request, f"Не удалось создать платёж: {e}")
            return redirect("subscriptions:plan_list")


class PaymentSuccessView(LoginRequiredMixin, TemplateView):
    """Страница, куда ЮKassa возвращает пользователя после оплаты."""
    template_name = "subscriptions/payment_success.html"


@method_decorator(csrf_exempt, name="dispatch")
class YooKassaWebhookView(View):
    """Принимает HTTP-уведомления (вебхуки) от серверов ЮKassa."""

    def post(self, request):
        try:
            payload = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return HttpResponse(status=400)

        event = payload.get("event")
        payment_obj = payload.get("object") or {}
        payment_id = payment_obj.get("id")

        if not payment_id:
            return HttpResponse(status=400)

        if event in ("payment.succeeded", "payment.canceled"):
            process_yookassa_webhook(payment_id)

        # ЮKassa ждёт ответ 200 OK, иначе будет повторять отправку 24 часа
        return HttpResponse(status=200)


class CancelAutoRenewView(LoginRequiredMixin, View):
    """Отключает автопродление текущей активной подписки."""

    def post(self, request):
        sub = request.user.active_subscription
        if sub and sub.auto_renew:
            sub.auto_renew = False
            sub.save(update_fields=["auto_renew"])
            messages.success(
                request,
                f"Автопродление отключено. Доступ {sub.get_tier_display()} сохранится до {sub.expires_at:%d.%m.%Y}.",
            )
        else:
            messages.info(request, "У вас нет активной подписки с автопродлением.")
        return redirect("subscriptions:plan_list")
