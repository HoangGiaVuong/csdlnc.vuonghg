# ─── Stage 1: build ───────────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /app

# Install dependencies into an isolated prefix so the runtime stage stays lean.
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt


# ─── Stage 2: runtime ─────────────────────────────────────────────────────────
FROM python:3.11-slim

WORKDIR /app

# Copy installed packages from the builder stage.
COPY --from=builder /install /usr/local

# Copy application source.
COPY . .

# Ensure Django can find the settings module.
ENV DJANGO_SETTINGS_MODULE=config.settings

# Expose the port the Compose service maps to (HLD §1.5, docker-compose.yml).
EXPOSE 8000

# No relational database — migrate is removed (HLD §6.1, §8, §10).
# seed_dev_user writes the devuser account into Neo4j idempotently on every
# startup (safe to re-run; no-op if the user already exists).
CMD ["sh", "-c", \
     "python manage.py seed_dev_user && \
      gunicorn config.wsgi:application \
        --bind 0.0.0.0:8000 \
        --workers 2 \
        --timeout 120"]
