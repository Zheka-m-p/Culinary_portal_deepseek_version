import os
from celery import Celery

# Указываем Celery, где лежат настройки Django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

# Создаем экземпляр Celery. "config" — имя нашего проекта.
app = Celery("config")

# Говорим Celery читать настройки из settings.py (те, что начинаются на CELERY_)
app.config_from_object("django.conf:settings", namespace="CELERY")

# Автоматически искать файлы tasks.py во всех приложениях (accounts, recipes)
app.autodiscover_tasks()