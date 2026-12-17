FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd -g 10001 svinka && useradd -u 10001 -g 10001 -M -s /usr/sbin/nologin svinka \
    && mkdir /data && chown 10001:10001 /data
COPY backend/ /app/backend/
COPY companion/ /app/companion/
COPY studio/ /app/studio/
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "backend.production:create_production_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*", "--no-access-log", "--limit-concurrency", "32", "--timeout-keep-alive", "5", "--timeout-graceful-shutdown", "20"]
