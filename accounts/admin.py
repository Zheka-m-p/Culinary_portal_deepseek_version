from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    """Admin for custom User: email + username, email as login field."""

    fieldsets = (
        (None, {"fields": ("email", "username", "password")}),
        (
            _("Personal info"),
            {"fields": ("first_name", "last_name", "avatar", "avatar_preview", "bio")},
        ),
        (
            _("Permissions"),
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                    "ban_reason", # <--- ДОБАВИЛИ СЮДА
                ),
            },
        ),
        (_("Important dates"), {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "password1", "password2"),
            },
        ),
    )
    # Добавили is_active и ban_reason в список, чтобы видеть статус сразу
    list_display = ("avatar_thumbnail", "email", "username", "is_staff", "is_active", "tier", "ban_reason")
    list_display_links = ("avatar_thumbnail", "username") # кликабельные переходы
    list_editable = ("is_active", "ban_reason",) # менять значения не переходя "во внутрь"
    list_filter = ("is_active", "is_staff", "is_superuser")
    search_fields = ("email", "username", "first_name", "last_name")
    ordering = ("email",)
    readonly_fields = ("avatar_preview", 'otp_secret', )

    # --- Превью аватара в списке юзеров (столбец слева) ---
    @admin.display(description=_("аватар"))
    def avatar_thumbnail(self, obj):
        if obj.avatar:
            return format_html(
                '<img src="{}" style="width:40px;height:40px;border-radius:50%;object-fit:cover;" />',
                obj.avatar.url,
            )
        return "—"

    # --- Превью аватара на странице редактирования юзера (под полем avatar) ---
    @admin.display(description=_("текущий аватар"))
    def avatar_preview(self, obj):
        if obj and obj.avatar:
            return format_html(
                '<img src="{}" style="max-height:200px;border-radius:8px;" />',
                obj.avatar.url,
            )
        return "—"

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        """Делаем причину бана окошком поменьше"""
        field = super().formfield_for_dbfield(db_field, request, **kwargs)
        if db_field.name == "ban_reason":
            field.widget.attrs["rows"] = 1
            field.widget.attrs["style"] = "width: 200px; resize: vertical;"
        return field

    @admin.display(description=_("тариф"))
    def current_tier(self, obj):
        '''Для красивого отображения столбца тарифа'''
        return obj.tier.upper()

    # --- КАСТОМНЫЕ ДЕЙСТВИЯ В АДМИНКЕ ---

    @admin.action(description="Разбанить выбранных пользователей")
    def unban_users(self, request, queryset):
        """Очищает причину бана и активирует аккаунт.
        Теперь не нужно стирать причину бана для разбана"""
        # Обновляем разом всех выбранных в списке
        queryset.update(ban_reason="", is_active=True)
        self.message_user(request, f"Успешно разбанено пользователей: {queryset.count()}")

    actions = ["unban_users"]