# Стандартная библиотека Python
import base64
from io import BytesIO

# Сторонние библиотеки (Django и пакеты)
import pyotp
import qrcode
from allauth.account.models import EmailAddress
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import (
    LoginView as DjangoLoginView,
    LogoutView as DjangoLogoutView,
    PasswordChangeDoneView as DjangoPasswordChangeDoneView,
    PasswordChangeView as DjangoPasswordChangeView,
    PasswordResetCompleteView as DjangoPasswordResetCompleteView,
    PasswordResetConfirmView as DjangoPasswordResetConfirmView,
    PasswordResetDoneView as DjangoPasswordResetDoneView,
    PasswordResetView as DjangoPasswordResetView,
)
from django.db.models import Avg, Count
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views import View
from django.views.generic import CreateView, ListView, UpdateView

# Локальные приложения проекта
from recipes.models import ModerationAttempt, Recipe
from .forms import LoginForm, ProfileUpdateForm, RegistrationForm, AsyncPasswordResetForm
from .models import User
from .tasks import send_email_task, send_activation_email_task
from .tokens import generate_token, verify_token

# Закомментированные / для двухфакторной аутентификации
# from .utils import send_activation_email


from allauth.account.models import EmailAddress


class RegisterView(CreateView):
    """Регистрация с подтверждением email."""
    form_class = RegistrationForm
    template_name = "accounts/register.html"
    success_url = reverse_lazy("accounts:activation_sent")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            messages.info(request, "Вы уже авторизованы.")
            return redirect("recipes:recipe_list")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        self.object = form.save(commit=False)
        self.object.is_active = False
        self.object.save()
        send_activation_email_task.delay(
            self.object.pk,
            self.request.get_host(),
            "https" if self.request.is_secure() else "http"
        )
        messages.success(
            self.request,
            f"Аккаунт создан! Мы отправили письмо на {self.object.email}. "
            f"Перейдите по ссылке из письма, чтобы активировать его.",
        )
        return redirect(self.get_success_url())


class ActivateView(View):
    """Приём токена из письма, активация юзера."""

    def get(self, request, token):
        pk = verify_token(token)
        if pk is None:
            return render(request, "accounts/activation_invalid.html")

        user = get_object_or_404(User, pk=pk)
        if user.is_active:
            messages.info(request, "Аккаунт уже активирован. Можете войти.")
        else:
            user.is_active = True
            user.save()
            # Синхронизируем статус подтверждённой почты с таблицей django-allauth
            EmailAddress.objects.update_or_create(
                user=user,
                email=user.email,
                defaults={"verified": True, "primary": True},
            )
            messages.success(request, "Аккаунт успешно активирован! Теперь вы можете войти.")
        return redirect("accounts:login")


class ResendActivationView(View):
    """Повторная отправка письма активации. POST-only."""

    def post(self, request):
        email = request.POST.get("email", "").strip()
        user = User.objects.filter(email__iexact=email).first()
        if user and not user.is_active:
            send_activation_email_task.delay(user.pk, request.get_host(), "https" if request.is_secure() else "http")
        messages.success(
            request,
            "Если аккаунт с таким email существует и не активирован — "
            "мы отправили письмо повторно.",
        )
        return redirect("accounts:login")


class LoginView(DjangoLoginView):
    """Вход."""
    authentication_form = LoginForm
    template_name = "accounts/login.html"
    redirect_authenticated_user = True


    def form_valid(self, form):
        """Вызывается, когда юзер ввел ПРАВИЛЬНЫЙ логин и пароль."""
        user = form.get_user()

        # Если у юзера включена 2FA (есть секретный ключ)
        if user.otp_secret:
            # МЫ НЕ ЛОГИНИМ ЕГО СЕЙЧАС! Сохраняем его ID в сессии (временный пропуск)
            self.request.session["pre_2fa_user_id"] = user.pk
            return redirect("accounts:verify_2fa") # Отправляем на страницу ввода кода

        # Если 2FA нет — логиним как обычно
        response = super().form_valid(form)
        messages.success(self.request, f"С возвращением, {self.request.user.username}!")
        return response

    def form_invalid(self, form):
        return super().form_invalid(form)


class LogoutView(DjangoLogoutView):
    """Выход."""
    next_page = reverse_lazy("recipes:recipe_list")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            messages.info(request, "Вы вышли из аккаунта.")
        return super().dispatch(request, *args, **kwargs)


class ProfileView(ListView):
    """Профиль пользователя."""
    template_name = "accounts/profile.html"
    context_object_name = "recipes"
    paginate_by = 12

    def dispatch(self, request, *args, **kwargs):
        if not kwargs.get("username") and not request.user.is_authenticated:
            return redirect(f"{settings.LOGIN_URL}?next={request.path}")
        return super().dispatch(request, *args, **kwargs)

    def get_target_user(self):
        username = self.kwargs.get("username")
        if username:
            return get_object_or_404(User, username__iexact=username)
        return self.request.user

    def get_queryset(self):
        target_user = self.get_target_user()
        is_own = target_user == self.request.user
        qs = (
            Recipe.objects
            .filter(author=target_user)
            .annotate(
                avg_rating=Avg("ratings__value"),
                count_ratings=Count("ratings")
            )
            .select_related("category")
        )

        # Для чужого профиля показываем только опубликованное
        if not is_own:
            return qs.filter(status=Recipe.Status.PUBLISHED).order_by("-created_at")

        # Свой профиль: обрабатываем 5 вкладок
        tab = self.request.GET.get("tab", "all")
        if tab == "draft":
            qs = qs.filter(status=Recipe.Status.DRAFT)
        elif tab == "pending":
            qs = qs.filter(status=Recipe.Status.PENDING)
        elif tab == "published":
            qs = qs.filter(status=Recipe.Status.PUBLISHED)
        elif tab == "rejected":
            qs = qs.filter(status=Recipe.Status.REJECTED)
        # для "all" — без фильтра

        return qs.order_by("-created_at")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        target_user = self.get_target_user()
        is_own = target_user == self.request.user
        all_recipes = Recipe.objects.filter(author=target_user)

        context["profile_user"] = target_user
        context["is_own_profile"] = is_own

        if is_own:
            context["total_count"] = all_recipes.count()
            context["draft_count"] = all_recipes.filter(status=Recipe.Status.DRAFT).count()
            context["pending_count"] = all_recipes.filter(status=Recipe.Status.PENDING).count()
            context["published_count"] = all_recipes.filter(status=Recipe.Status.PUBLISHED).count()
            context["rejected_count"] = all_recipes.filter(status=Recipe.Status.REJECTED).count()
            context["current_tab"] = self.request.GET.get("tab", "all")

            today = timezone.localdate()
            context["published_today"] = Recipe.objects.filter(
                author=self.request.user,
                published_at__date=today,
            ).count()
            context["attempts_today"] = ModerationAttempt.objects.filter(
                user=self.request.user,
                created_at__date=today,
            ).count()
            context["active_pending"] = all_recipes.filter(status=Recipe.Status.PENDING).count()

            # --- СОЦСЕТИ (только для своего профиля) ---
            context["github_account"] = self.request.user.socialaccount_set.filter(provider="github").first()
            context["google_account"] = self.request.user.socialaccount_set.filter(provider="google").first()
        else:
            published_count = all_recipes.filter(status=Recipe.Status.PUBLISHED).count()
            context["total_count"] = published_count
            context["draft_count"] = 0
            context["pending_count"] = 0
            context["published_count"] = published_count
            context["rejected_count"] = 0
            context["current_tab"] = "published"

            context["github_account"] = None
            context["google_account"] = None

        return context


class ProfileUpdateView(LoginRequiredMixin, UpdateView):
    """Редактирование своего профиля."""
    model = User
    form_class = ProfileUpdateForm
    template_name = "accounts/profile_form.html"
    success_url = reverse_lazy("accounts:profile")

    def get_object(self, queryset=None):
        return self.request.user

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Профиль успешно обновлён.")
        return response


class PasswordChangeView(DjangoPasswordChangeView):
    """Смена пароля для залогиненного юзера."""
    template_name = "accounts/password/change_form.html"
    success_url = reverse_lazy("accounts:password_change_done")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Пароль успешно изменён.")
        return response


class PasswordChangeDoneView(DjangoPasswordChangeDoneView):
    """Страница «Пароль изменён» после успешной смены."""
    template_name = "accounts/password/change_done.html"


# ============================================================
# Восстановление пароля (forgot password)
# ============================================================

class PasswordResetView(DjangoPasswordResetView):
    """Шаг 1: аноним вводит email → Django шлёт письмо со ссылкой.

    Что делает Django за нас:
    - Ищет юзера по email (только активных!)
    - Генерирует одноразовый токен (на основе pk + password hash + timestamp + SECRET_KEY)
    - Рендерит письмо из указанных шаблонов
    - Шлёт через EMAIL_BACKEND (наш Яндекс SMTP)
    - Редиректит на password_reset_done ВСЕГДА — даже если email не найден.
      Это защита от user enumeration: нельзя понять, существует ли аккаунт.
    """
    template_name = "accounts/password/reset_form.html"
    email_template_name = "emails/password_reset_email.txt"
    html_email_template_name = "emails/password_reset_email.html"
    subject_template_name = "emails/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")
    from_email = settings.DEFAULT_FROM_EMAIL
    form_class = AsyncPasswordResetForm


class PasswordResetDoneView(DjangoPasswordResetDoneView):
    """Шаг 2: «проверьте почту» — нейтральное сообщение."""
    template_name = "accounts/password/reset_done.html"


class PasswordResetConfirmView(DjangoPasswordResetConfirmView):
    """Шаг 3: юзер кликнул по ссылке из письма → форма нового пароля.

    Django сам проверит токен. Если он невалиден/истёк — покажет форму
    с ошибкой «ссылка недействительна», а не 500.
    """
    template_name = "accounts/password/reset_confirm.html"
    success_url = reverse_lazy("accounts:password_reset_complete")


class PasswordResetCompleteView(DjangoPasswordResetCompleteView):
    """Шаг 4: «пароль изменён, войдите с новым»."""
    template_name = "accounts/password/reset_complete.html"


class Setup2FAView(LoginRequiredMixin, View):
    """Представление для настройки и включения двухфакторной аутентификации (2FA)."""
    template_name = "accounts/auth/setup_2fa.html"

    def _get_qr_base64(self, email, secret):
        """Генерирует QR-код для приложения-аутентификатора и возвращает его в виде строки base64."""
        # Создаём объект TOTP на основе секретного ключа
        totp = pyotp.TOTP(secret)
        # Формируем стандартную URI-ссылку, которую понимают Google Authenticator, Яндекс Ключ и др.
        provisioning_uri = totp.provisioning_uri(
            name=email,
            issuer_name="Кулинарный портал"
        )
        # Создаём изображение QR-кода и сохраняем его в оперативную память (без записи файла на диск)
        img = qrcode.make(provisioning_uri)
        buffer = BytesIO()
        img.save(buffer, format="PNG")
        # Кодируем байты картинки в строку base64 для прямой вставки в тег <img> в HTML
        return base64.b64encode(buffer.getvalue()).decode("utf-8")

    def get(self, request):
        """Отображает страницу с новым QR-кодом и секретным ключом."""
        # Если у пользователя уже сохранён секретный ключ, повторно настраивать 2FA не нужно
        if request.user.otp_secret:
            messages.info(request, "Двухфакторная аутентификация уже включена.")
            return redirect("accounts:profile")

        # Генерируем случайный 32-символьный секретный ключ в формате Base32
        secret = pyotp.random_base32()
        # Сохраняем ключ в сессию (безопаснее, чем передавать и принимать его через скрытое поле формы)
        request.session["pending_otp_secret"] = secret

        return render(request, self.template_name, {
            "secret": secret,
            "qr_base64": self._get_qr_base64(request.user.email, secret),
        })

    def post(self, request):
        """Проверяет введённый пользователем 6-значный код и активирует 2FA."""
        # Достаём временный секретный ключ из текущей сессии
        secret = request.session.get("pending_otp_secret")
        if not secret:
            messages.error(request, "Сессия истекла. Попробуйте настроить 2FA заново.")
            return redirect("accounts:setup_2fa")

        # Получаем код из формы и убираем случайные пробелы (например, при копировании "123 456")
        code = request.POST.get("code", "").replace(" ", "").strip()
        totp = pyotp.TOTP(secret)

        # Проверяем код с допуском valid_window=1 (±30 сек на случай небольшой разницы во времени на телефоне и сервере)
        if code and totp.verify(code, valid_window=1):
            # Записываем подтверждённый ключ в профиль пользователя и сохраняем только это поле
            request.user.otp_secret = secret
            request.user.save(update_fields=["otp_secret"])
            # Удаляем временный ключ из сессии за ненадобностью
            del request.session["pending_otp_secret"]

            messages.success(request, "Двухфакторная аутентификация успешно включена!")
            return redirect("accounts:profile")

        # Если код не подошёл — выводим ошибку и снова показываем страницу с тем же QR-кодом
        messages.error(request, "Неверный код. Попробуйте еще раз.")
        return render(request, self.template_name, {
            "secret": secret,
            "qr_base64": self._get_qr_base64(request.user.email, secret),
        })


class Verify2FAView(View):
    """Страница ввода 6-значного кода при входе."""
    template_name = "accounts/auth/verify_2fa.html"

    def get(self, request):
        # Если нет пропуска в сессии — значит, юзер зашел сюда напрямую (без пароля)
        if "pre_2fa_user_id" not in request.session:
            return redirect("accounts:login")
        return render(request, self.template_name)

    def post(self, request):
        user_id = request.session.get("pre_2fa_user_id")
        if not user_id:
            return redirect("accounts:login")

        user = get_object_or_404(User, pk=user_id)
        code = request.POST.get("code", "").replace(" ", "").strip()
        totp = pyotp.TOTP(user.otp_secret)

        if totp.verify(code, valid_window=1):
            # Код верный! Удаляем временный пропуск и логиним
            del request.session["pre_2fa_user_id"]
            login(request, user)
            messages.success(request, f"С возвращением, {user.username}!")
            return redirect("recipes:recipe_list")

        # Код неверный
        messages.error(request, "Неверный код 2FA. Попробуйте еще раз.")
        return render(request, self.template_name)


class Disable2FAView(LoginRequiredMixin, View):
    """Отключение 2FA. Требует ввода пароля (re-authentication)."""
    template_name = "accounts/auth/disable_2fa.html"

    def get(self, request):
        if not request.user.otp_secret:
            messages.info(request, "У вас 2FA и так не включена.")
            return redirect("accounts:profile")
        return render(request, self.template_name)

    def post(self, request):
        password = request.POST.get("password", "")

        # Проверяем пароль. Если неверный — не отключаем ничего.
        if not request.user.check_password(password):
            messages.error(request, "Неверный пароль. 2FA не отключена.")
            return render(request, self.template_name)

        # Пароль верный — стираем секрет
        request.user.otp_secret = ""
        request.user.save(update_fields=["otp_secret"])
        messages.success(
            request,
            "Двухфакторная аутентификация отключена. "
            "Не забудьте удалить запись «Кулинарный портал» из Google Authenticator на телефоне."
        )
        return redirect("accounts:profile")