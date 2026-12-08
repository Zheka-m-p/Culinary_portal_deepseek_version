# Culinary Portal

Веб-приложение для публикации рецептов: премодерация, тарифные лимиты,
комментарии и рейтинги без перезагрузки страницы.

## Стек
Python · Django 5.2 · PostgreSQL · Redis · Celery · Bootstrap 5 · pytest

## Реализовано
- Кастомный User (AbstractUser), вход по email или username
- Подтверждение email и сброс пароля на токенах TimestampSigner
- 2FA (TOTP, pyotp) и SSO через GitHub / Google (django-allauth)
- Жизненный цикл рецепта: draft → pending → published / rejected, модерация в админке
- Тарифы Free / Pro / VIP: суточные лимиты публикаций и отправок на модерацию
- Rate limiting на Redis, счётчик просмотров через атомарный F()
- Фоновая отправка писем: Celery + Redis, ретраи с экспоненциальным backoff
- AJAX-комментарии и рейтинги с POST-fallback без JavaScript

## Архитектурные решения
- Кастомная модель User заведена до первой миграции
- Права проверяются на бэкенде, а не только в шаблоне
- В Celery-задачи передаются примитивы, а не объекты моделей
- select_related / annotate против N+1 на списках

## Запуск
(инструкция)

## Тесты
pytest: регистрация, права на CRUD, суточные лимиты, модерация.

## В работе
REST API на DRF, подписки, деплой.