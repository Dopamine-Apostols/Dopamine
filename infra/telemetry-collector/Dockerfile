FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TELEMETRY_HOST=0.0.0.0 \
    TELEMETRY_PORT=8080 \
    TELEMETRY_DB=/data/telemetry.db

RUN groupadd -g 10001 telemetry \
 && useradd -u 10001 -g 10001 -M -s /sbin/nologin telemetry \
 && mkdir -p /app /data \
 && chown 10001:10001 /data

WORKDIR /app
COPY collector.py query.py /app/

USER 10001:10001
VOLUME ["/data"]
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2)"]

CMD ["python3", "/app/collector.py"]
