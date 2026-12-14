import pytest
from accounts.models import User

@pytest.mark.django_db
def test_user_creation_generates_username():
    """При регистрации без username он генерируется автоматически из email."""
    user = User.objects.create_user(email="ivan.petrov@example.com", password="StrongPassword123!")
    assert user.username == "ivan.petrov"
    assert user.check_password("StrongPassword123!") is True

@pytest.mark.django_db
def test_ban_reason_deactivates_user():
    """Защита от 'зомби-состояния': если указана причина бана, is_active принудительно становится False."""
    user = User.objects.create_user(
        email="spammer@example.com",
        username="spammer",
        password="StrongPassword123!",
        is_active=True,
        ban_reason="Спам ссылками в комментариях",
    )
    assert user.is_active is False

