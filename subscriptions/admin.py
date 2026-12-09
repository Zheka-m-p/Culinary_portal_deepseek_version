from django.contrib import admin
from .models import Plan, Subscription, Payment


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "tier", "price", "duration_days", "is_active")
    list_filter = ("tier", "is_active")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("user", "tier", "plan", "status", "starts_at", "expires_at")
    list_filter = ("tier", "status")
    search_fields = ("user__email", "user__username")
    autocomplete_fields = ("user",)


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("yookassa_payment_id", "user", "plan", "amount", "status", "created_at", "paid_at")
    list_filter = ("status", "plan")
    search_fields = ("yookassa_payment_id", "user__email", "user__username")
    readonly_fields = ("yookassa_payment_id", "created_at", "paid_at")
