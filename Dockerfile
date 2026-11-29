FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir fastapi==0.115.5 "uvicorn[standard]==0.32.1"
EXPOSE 8000
CMD ["sh", "-c", "uvicorn ws_server:app --host 0.0.0.0 --port ${PORT:-8000}"]
