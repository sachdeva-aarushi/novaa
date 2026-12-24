# ── NOVA Backend ─────────────────────────────────────────────────
FROM python:3.11-slim AS backend

WORKDIR /app

# Install system deps for numpy/torch/whisper
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libffi-dev && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend/
COPY data/ ./data/

# Create writable dir for SQLite
RUN mkdir -p /app/data/runtime

ENV PYTHONUNBUFFERED=1
ENV SQLITE_DB_PATH=/app/data/runtime/vigil.db

EXPOSE 8000

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
