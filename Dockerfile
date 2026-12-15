# Берём лёгкий официальный образ Python 3.12 на базе Debian Linux
FROM python:3.14-slim

# Запрещаем Python создавать .pyc файлы и включаем мгновенный вывод логов в консоль Docker
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Рабочая папка внутри контейнера
WORKDIR /app

# Устанавливаем системные библиотеки, нужные для PostgreSQL (psycopg) и картинок (Pillow)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    libjpeg-dev \
    zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*

# Сначала копируем только requirements.txt — так Docker закэширует слой с библиотеками
# и при изменении твоего кода не будет заново качать Django за 2 минуты
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements.txt

# Копируем весь код проекта в контейнер
COPY . .

# Собираем статику (CSS/JS админки и Swagger) в папку staticfiles
RUN python manage.py collectstatic --noinput || true

# Открываем порт 8000, на котором будет слушать Gunicorn
EXPOSE 8000

# Команда запуска по умолчанию: применяем миграции и стартуем боевой сервер Gunicorn (3 воркера)
CMD ["sh", "-c", "python manage.py migrate && gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3"]
