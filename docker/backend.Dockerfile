
# ==========================================
# FASTAPI BACKEND - VERCEL CONTAINER
# ==========================================

FROM python:3.11-slim-bookworm

WORKDIR /app

# Runtime library required by numerical / ranking dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Install backend dependencies
COPY requirements-backend.txt .

RUN pip install --no-cache-dir --prefer-binary \
    -r requirements-backend.txt

# Copy backend application
COPY app/ ./app/

# Runtime configuration
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV PORT=80

EXPOSE 80

# Start FastAPI
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-80}"]
