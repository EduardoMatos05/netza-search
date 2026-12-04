FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /netza

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY crawler ./crawler
COPY scripts ./scripts
COPY data ./data

EXPOSE 8000

# 1) Carga el corpus si el índice está vacío  2) Inicia el buscador
CMD ["sh", "-c", "python scripts/cargar_datos.py && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
