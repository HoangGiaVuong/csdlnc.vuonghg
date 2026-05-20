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
# precompute_similarity builds the GDS 'recGraph' projection and writes
# SIMILAR_TO / SIMILAR_TO_ITEM edges ONCE, before gunicorn forks workers,
# eliminating the 8-way race that occurred when GraphConfig.ready() ran
# the same step in every worker (HLD §6.5.4).  The command is tolerant —
# Neo4j errors are caught and logged; the lazy-rebuild safety net in
# RecommendationRepository handles any missed precompute on first request
# (HLD §10.11).
CMD ["sh", "-c", \
     "python manage.py seed_dev_user && \
      python manage.py precompute_similarity && \
      gunicorn config.wsgi:application \
        --bind 0.0.0.0:8000 \
        --workers 8 \
        --timeout 120"]
