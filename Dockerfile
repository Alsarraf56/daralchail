# Dar Al Chail — application image (web + worker use the same image)
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
# static files are collected at build time with a throwaway key (no secrets baked into the image)
RUN DJANGO_SECRET_KEY=build-only DAC_ENVIRONMENT=build DATABASE_URL=postgres://build@localhost/unused python manage.py collectstatic --noinput
RUN useradd --system --uid 10001 dac && mkdir -p /var/lib/daralchail/media && chown -R dac /var/lib/daralchail
USER dac
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health')"
CMD ["gunicorn", "config.wsgi", "-b", "0.0.0.0:8000", "-w", "4", "--timeout", "60", "--access-logfile", "-"]
