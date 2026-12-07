# ==============================================================================
# Dockerfile for ConsInt Tender Intelligence Platform & Scraper Service
# ==============================================================================
FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HEADLESS=true \
    DATABASE_PATH=/app/data/consint_tenders.db \
    DOWNLOADS_DIR=/app/downloads \
    EXPORTS_DIR=/app/exports \
    LOGS_DIR=/app/logs

WORKDIR /app

# Install system dependencies for Playwright and Chromium
RUN apt-get update && apt-get install -y --no-install-recommends \
    wget \
    curl \
    gnupg \
    libnss3 \
    libatk-bridge2.0-0 \
    libdrm2 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libasound2 \
    fonts-liberation \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Install python dependencies & Playwright Chromium
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright install chromium \
    && playwright install-deps chromium

# Copy application source code & bundled master catalogs
COPY . .
RUN mkdir -p /app/data /app/downloads /app/exports /app/logs

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
  CMD python healthcheck.py || exit 1

CMD ["streamlit", "run", "consint_app.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]
