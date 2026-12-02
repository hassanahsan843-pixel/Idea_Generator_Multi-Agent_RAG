# M12 Critic & Guardrails — multi-stage, non-root, pinned. Context: services/critic
FROM python:3.12.8-slim AS build
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# Bake the cross-encoder and dense model into the image (no internet egress at runtime).
FROM python:3.12.8-slim AS models
COPY --from=build /install /usr/local
ENV FASTEMBED_CACHE_PATH=/models
RUN python -c "from fastembed import TextEmbedding; from fastembed.rerank.cross_encoder import TextCrossEncoder; \
list(TextEmbedding('BAAI/bge-small-en-v1.5').embed(['x'])); list(TextCrossEncoder('Xenova/ms-marco-MiniLM-L-6-v2').rerank('x', ['y']))"

FROM python:3.12.8-slim
# Security: pull fixed OS packages (Trivy CRITICAL gate); the base image tag stays pinned
RUN apt-get update && apt-get -y upgrade && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
COPY --from=models --chown=10001:10001 /models /models
ENV FASTEMBED_CACHE_PATH=/models HF_HUB_OFFLINE=1
COPY src/ ./src/
USER 10001
EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
