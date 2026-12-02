FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# System runtime dependencies for WeasyPrint PDF engine + basic curl healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpango-1.0-0 \
    libpangocairo-1.0-0 \
    libgdk-pixbuf-2.0-0 \
    libffi8 \
    shared-mime-info \
    fonts-liberation \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/backend

COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . .

# Create non-root runtime user and build static manifest safely with ephemeral build key
RUN groupadd --gid 1001 crmgroup && \
    useradd --uid 1001 --gid crmgroup --create-home crmuser && \
    mkdir -p /app/backend/staticfiles /app/backend/media /app/backend/local_storage && \
    DJANGO_SECRET_KEY="build-time-ephemeral-static-collection-key-0123456789abcdef" \
    ALLOW_SQLITE_FALLBACK="true" \
    DJANGO_SETTINGS_MODULE="config.settings.local" \
    python manage.py collectstatic --noinput && \
    chown -R crmuser:crmgroup /app/backend

USER crmuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/api/v1/health/ || exit 1

CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "120"]
