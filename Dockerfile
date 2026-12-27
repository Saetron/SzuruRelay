# Use an official lightweight Python runtime
FROM python:3.15-slim

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=9000 \
    WORKERS=2

WORKDIR /app

# Copy runtime dependency list first to leverage Docker layer caching
COPY requirements.txt .

# Install Python runtime dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application files
COPY . .

# Create and switch to a non-root user
RUN useradd --no-create-home --shell /usr/sbin/nologin appuser \
    && chown -R appuser:appuser /app
USER appuser

# Expose default port
EXPOSE 9000

# Container healthcheck (uses stdlib urllib, honors PORT env var)
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"9000\")}/health', timeout=4)" || exit 1

# Run with Uvicorn production ASGI server (honors PORT and WORKERS env vars)
CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-9000} --workers ${WORKERS:-2}"]
