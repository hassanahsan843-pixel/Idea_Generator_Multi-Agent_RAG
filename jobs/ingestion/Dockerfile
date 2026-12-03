# M6i Ingestion — build from the REPO ROOT (needs libs/kbcore and the card snapshot):
#   docker build -f jobs/ingestion/Dockerfile -t ingestion:$TAG .
FROM python:3.12.8-slim AS build
WORKDIR /build
COPY libs/kbcore ./kbcore
COPY jobs/ingestion/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install ./kbcore -r requirements.txt

# Download the embedding models at build time: pods have no internet egress (only M5 does).
FROM python:3.12.8-slim AS models
COPY --from=build /install /usr/local
ENV FASTEMBED_CACHE_PATH=/models
RUN python -c "from kbcore.embed import warm_up; warm_up(with_reranker=False)"

FROM python:3.12.8-slim
# Security: pull fixed OS packages (Trivy CRITICAL gate); the base image tag stays pinned
RUN apt-get update && apt-get -y upgrade && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
COPY --from=models --chown=10001:10001 /models /models
ENV FASTEMBED_CACHE_PATH=/models HF_HUB_OFFLINE=1
COPY jobs/ingestion/alembic.ini ./
COPY jobs/ingestion/migrations ./migrations
COPY jobs/ingestion/src ./src
COPY data/snapshots/cards.jsonl.gz ./data/snapshots/cards.jsonl.gz
USER 10001
EXPOSE 8000
CMD ["uvicorn", "src.api:app", "--host", "0.0.0.0", "--port", "8000"]
