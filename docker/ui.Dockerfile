
# ==========================================
# STREAMLIT CHAT UI - VERCEL CONTAINER
# ==========================================

FROM python:3.11-slim-bookworm

WORKDIR /app

# Install UI dependencies
COPY requirements-ui.txt .

RUN pip install --no-cache-dir --prefer-binary \
    -r requirements-ui.txt

# Copy only the chat UI
COPY ui/ ./ui/

# Runtime configuration
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV PORT=80

EXPOSE 80

# Start Streamlit on the container port
CMD ["sh", "-c", "streamlit run ui/app.py --server.address=0.0.0.0 --server.port=${PORT:-80} --server.headless=true"]
