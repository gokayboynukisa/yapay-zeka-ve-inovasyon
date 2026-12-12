# Depo kökünden derlenir: docker build -f api/Dockerfile .

FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Europe/Istanbul \
    SK_ROOT=/app
RUN useradd --create-home --uid 10001 sk

WORKDIR /app
COPY api/requirements.txt api/
RUN pip install --no-cache-dir -r api/requirements.txt

# İmajın içi depoyla aynı düzendedir; dışarıda kalanlar .dockerignore dosyasındadır.
COPY --chown=sk:sk . .
COPY --chown=sk:sk --from=web /web/dist web/dist
RUN mkdir -p data/raw replays && chown sk:sk data/raw replays

WORKDIR /app/api
USER sk
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=4s --start-period=20s --retries=4 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"]

# Tek işçi: ajan koşularının olayları bellekte tutulur, ikinci bir işçi onları göremez.
# Vekil başlığına yalnızca ana makineden ve Docker'ın iç ağlarından gelirse güvenilir; "*" olsaydı
# ziyaretçi X-Forwarded-For uydurup koşu sınırını aşabilirdi.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1,172.16.0.0/12,192.168.0.0/16"]
