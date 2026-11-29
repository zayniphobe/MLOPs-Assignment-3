FROM python:3.12-slim AS build

WORKDIR /build
COPY app/requirements.txt .
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:3.12-slim AS runtime

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN groupadd --gid 10001 forecast \
    && useradd --uid 10001 --gid forecast --no-create-home forecast
WORKDIR /srv/forecast
COPY --from=build /opt/venv /opt/venv
COPY app/ app/
COPY src/ src/

USER 10001:10001
EXPOSE 5000
HEALTHCHECK --interval=15s --timeout=3s --start-period=5s \
    CMD ["python", "-c", "import os; from urllib.request import urlopen; urlopen(f\"http://127.0.0.1:{os.environ.get('PORT', '5000')}/health\", timeout=2).close()"]
CMD ["gunicorn", "--config", "app/gunicorn.conf.py", "app.app:app"]
