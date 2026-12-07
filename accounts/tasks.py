from celery import shared_task
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse

from .tokens import generate_token


@shared_task(
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3},
    retry_backoff=True,
    retry_backoff_max=60,
)
def send_email_task(subject, to_email, text_body, html_body=None):
    """Универсальная фоновая отправка письма (принимает только строки)."""
    msg = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[to_email],
    )
    if html_body:
        msg.attach_alternative(html_body, "text/html")

    msg.send()
    return f"Email '{subject}' sent to {to_email}"


@shared_task(
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3},
    retry_backoff=True,
    retry_backoff_max=60,
)
def send_activation_email_task(user_id, domain, protocol="http"):
    """Фоновая отправка письма активации."""
    User = get_user_model()
    try:
        user = User.objects.get(pk=user_id)
    except User.DoesNotExist:
        return f"User {user_id} not found"

    token = generate_token(user)
    activation_url = f"{protocol}://{domain}{reverse('accounts:activate', kwargs={'token': token})}"
    context = {"user": user, "activation_url": activation_url}

    subject = "Подтвердите email на Кулинарном портале"
    text_body = render_to_string("emails/activation_email.txt", context)
    html_body = render_to_string("emails/activation_email.html", context)

    return send_email_task(subject, user.email, text_body, html_body)