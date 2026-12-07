from celery import shared_task
from django.contrib.auth import get_user_model
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse
from django.conf import settings

from .tokens import generate_token

@shared_task
def send_activation_email_task(user_id, domain, protocol="http"):
    """Фоновая задача для отправки письма активации."""
    User = get_user_model()
    try:
        user = User.objects.get(pk=user_id)
    except User.DoesNotExist:
        return f"User {user_id} not found"

    token = generate_token(user)
    # Собираем URL (request тут нет, поэтому передаем домен и протокол из вьюхи)
    activation_url = f"{protocol}://{domain}{reverse('accounts:activate', kwargs={'token': token})}"

    context = {
        "user": user,
        "activation_url": activation_url,
    }

    subject = "Подтвердите email на Кулинарном портале"
    text_body = render_to_string("emails/activation_email.txt", context)
    html_body = render_to_string("emails/activation_email.html", context)

    msg = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[user.email],
    )
    msg.attach_alternative(html_body, "text/html")
    msg.send()

    return f"Activation email sent to {user.email}"