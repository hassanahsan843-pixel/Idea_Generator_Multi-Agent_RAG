# M11 Verdict Engine - build from the REPO ROOT (needs libs/common and config/):
#   docker build -f services/verdict/Dockerfile -t verdict:$TAG .
FROM python:3.12.8-slim AS build
WORKDIR /build
COPY libs/common ./common
COPY services/verdict/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install ./common -r requirements.txt

FROM python:3.12.8-slim
# Security: pull fixed OS packages (Trivy CRITICAL gate); the base image tag stays pinned
RUN apt-get update && apt-get -y upgrade && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
# Default config baked in; Kubernetes mounts the verdict-rules ConfigMap over it (CONFIG_DIR).
COPY config/ /etc/idea-validator/
ENV CONFIG_DIR=/etc/idea-validator
COPY services/verdict/src ./src
USER 10001
EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
