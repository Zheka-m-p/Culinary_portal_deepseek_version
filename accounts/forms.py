from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm, PasswordResetForm
from django.db.models import Q
from django.template.loader import render_to_string

from .models import User
from .tasks import send_email_task


class RegistrationForm(UserCreationForm):
    """Форма регистрации."""

    email = forms.EmailField(
        label="Email",
        required=True,
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
        help_text="На этот адрес можно будет восстановить пароль.",
    )

    class Meta:
        model = User
        fields = ("username", "email", "password1", "password2")
        labels = {
            "username": "Логин",
        }
        help_texts = {
            "username": "Только латиница, цифры и @/./+/-/_. Например: chef_ivan.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs.update({"class": "form-control"})
            if name in ("password1", "password2"):
                field.widget.attrs.update({"autocomplete": "new-password"})

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Пользователь с таким email уже зарегистрирован.")
        return email

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Это имя пользователя уже занято.")
        return username


class LoginForm(AuthenticationForm):
    """Форма входа."""

    username = forms.CharField(
        label="Email или логин",
        widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"}),
    )
    password = forms.CharField(
        label="Пароль",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({"class": "form-control"})

    def clean(self):
        """Ловим неактивированных и забаненных юзеров до того, как Django выдаст "invalid_login".

        Стандартный authenticate() возвращает None, если user.is_active=False,
        и форма показывает "неверный логин/пароль", что сбивает юзера с толку.
        Мы проверяем вручную: если юзер есть, пароль верный, но не активирован —
        выдаём понятное сообщение или же показываем причину бана, если забанен.
        """
        username = self.cleaned_data.get("username")
        password = self.cleaned_data.get("password")

        if username and password:
            user = User.objects.filter(
                Q(email__iexact=username) | Q(username__iexact=username)
            ).first()

            # Если юзер найден, пароль верный, но is_active = False
            if user and not user.is_active and user.check_password(password):
                if user.ban_reason:
                    # Юзер забанен, показываем причину
                    raise forms.ValidationError(
                        f"Ваш аккаунт заблокирован. Причина: {user.ban_reason}",
                        code="banned",
                    )
                else:
                    # Юзер просто не активировал email
                    raise forms.ValidationError(
                        "Ваш аккаунт ещё не активирован. Проверьте почту. "
                        "Если письмо не пришло — запросите новое внизу страницы.",
                        code="inactive",
                    )

        return super().clean()


class ProfileUpdateForm(forms.ModelForm):
    """Форма редактирования профиля."""

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "avatar", "bio")
        labels = {
            "username": "Логин",
            "first_name": "Имя",
            "last_name": "Фамилия",
            "avatar": "Аватар",
            "bio": "О себе",
        }
        widgets = {
            "first_name": forms.TextInput(attrs={"placeholder": "Например: Иван"}),
            "last_name": forms.TextInput(attrs={"placeholder": "Например: Иванов"}),
            "bio": forms.Textarea(attrs={"rows": 3, "placeholder": "Люблю готовить пасту и печь хлеб..."}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({"class": "form-control"})

    """ Поле email отсюда убрано намеренно.
    Смена почты требует подтверждения (письмо на новый адрес), иначе это уязвимость для захвата аккаунта.
    """

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Это имя пользователя уже занято.")
        return username

class AsyncPasswordResetForm(PasswordResetForm):
    def send_mail(
        self,
        subject_template_name,
        email_template_name,
        context,
        from_email,
        to_email,
        html_email_template_name=None,
    ):
        subject = render_to_string(subject_template_name, context).strip()
        text_body = render_to_string(email_template_name, context)
        html_body = (
            render_to_string(html_email_template_name, context)
            if html_email_template_name
            else None
        )
        send_email_task.delay(subject, to_email, text_body, html_body)
