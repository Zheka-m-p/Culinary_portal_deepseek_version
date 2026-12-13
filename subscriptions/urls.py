from django.urls import path
from . import views

app_name = "subscriptions"

urlpatterns = [
    path("", views.PlanListView.as_view(), name="plan_list"),
    path("pay/<int:plan_id>/", views.CreatePaymentView.as_view(), name="create_payment"),
    path("success/", views.PaymentSuccessView.as_view(), name="payment_success"),
    path("webhook/yookassa/", views.YooKassaWebhookView.as_view(), name="yookassa_webhook"),
    path("cancel/", views.CancelAutoRenewView.as_view(), name="cancel_auto_renew"),

]
