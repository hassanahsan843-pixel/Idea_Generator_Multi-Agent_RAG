# M6 Knowledge Base — build from the REPO ROOT (needs libs/kbcore):
#   docker build -f services/kb/Dockerfile -t kb:$TAG .
FROM python:3.12.8-slim AS build
WORKDIR /build
COPY libs/kbcore ./kbcore
COPY services/kb/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install ./kbcore -r requirements.txt

# Bake dense, sparse and reranker models into the image (no internet egress at runtime).
FROM python:3.12.8-slim AS models
COPY --from=build /install /usr/local
ENV FASTEMBED_CACHE_PATH=/models
RUN python -c "from kbcore.embed import warm_up; warm_up(with_reranker=True)"

FROM python:3.12.8-slim
# Security: pull fixed OS packages (Trivy CRITICAL gate); the base image tag stays pinned
RUN apt-get update && apt-get -y upgrade && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
COPY --from=models --chown=10001:10001 /models /models
ENV FASTEMBED_CACHE_PATH=/models HF_HUB_OFFLINE=1
COPY services/kb/src ./src
USER 10001
EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
