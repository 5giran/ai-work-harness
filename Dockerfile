FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AI_WORK_HARNESS_ROOT=/data \
    AI_WORK_HARNESS_HOST=0.0.0.0 \
    AI_WORK_HARNESS_PORT=8000

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir '.[http]' \
    && useradd --create-home --uid 10001 harness \
    && mkdir -p /data && chown harness /data

USER harness
VOLUME ["/data"]
EXPOSE 8000
CMD ["ai-work-harness-http"]
