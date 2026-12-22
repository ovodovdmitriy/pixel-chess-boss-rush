FROM python:3.11-slim

# Установка Stockfish
RUN apt-get update && \
    apt-get install -y stockfish && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 1. Сначала копируем и устанавливаем зависимости
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2. Затем копируем код
COPY engine_service.py observability.py .

ENV STOCKFISH_PATH=/usr/games/stockfish

CMD ["uvicorn", "engine_service:app", "--host", "0.0.0.0", "--port", "8001"]
RUN useradd -u 10001 -m engine
USER 10001
