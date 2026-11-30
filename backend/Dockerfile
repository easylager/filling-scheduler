FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.3 /uv /uvx /bin/

WORKDIR /app
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app/src
ENV FILLING_SAMPLE=/examples/filling_only_20_product_assignment_input.json
ENV PATH="/app/.venv/bin:${PATH}"

COPY backend/pyproject.toml backend/uv.lock /app/
RUN uv sync --frozen --no-dev --no-install-project \
    && useradd --create-home --uid 10001 appuser \
    && chown -R appuser /app

COPY backend/src /app/src
COPY examples/filling_only_20_product_assignment_input.json /examples/filling_only_20_product_assignment_input.json

USER appuser
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=3s --retries=20 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["python", "-m", "uvicorn", "filling.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
