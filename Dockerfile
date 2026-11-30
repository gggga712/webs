FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*
COPY . .
RUN bash scripts/build_releaseluau.sh \
    && chmod 0755 engines/bin/releaseluau \
    && pip install --no-cache-dir fastapi==0.115.5 "uvicorn[standard]==0.32.1"
EXPOSE 8000
CMD ["sh", "-c", "uvicorn ws_server:app --host 0.0.0.0 --port ${PORT:-8000}"]
