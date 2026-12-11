FROM python:3.12-slim AS api

WORKDIR /service

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

EXPOSE 8005

CMD sh -c "uvicorn app.main:app --host 0.0.0.0 --port ${SHARED_SKILL_KNOWLEDGE_PORT:-8005}"

FROM api AS worker

COPY requirements-worker.txt .
RUN pip install --no-cache-dir -r requirements-worker.txt

CMD ["python", "-m", "app.workers.embedding_worker"]
