# Mizan with the local web app. The model runs in the separate Ollama container (see compose.yaml).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" GRADIO_ANALYTICS_ENABLED=False \
    MIZAN_DATA__CACHE_DIR=/data/cache

WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --locked --no-install-project --extra ui
COPY src ./src
RUN uv sync --locked --extra ui \
    && useradd --create-home --uid 10001 mizan \
    && mkdir -p /data && chown mizan /data

USER mizan
VOLUME ["/data"]
EXPOSE 7860
CMD ["mizan-ui", "--host", "0.0.0.0", "--port", "7860", "--outputs", "/data/outputs"]
