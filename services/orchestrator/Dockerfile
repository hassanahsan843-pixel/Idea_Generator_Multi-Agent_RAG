# M3 Orchestrator - build from the REPO ROOT (needs libs/common and config/):
#   docker build -f services/orchestrator/Dockerfile -t orchestrator:$TAG .
FROM python:3.12.8-slim AS build
WORKDIR /build
COPY libs/common ./common
COPY services/orchestrator/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install ./common -r requirements.txt

FROM python:3.12.8-slim
# Security: pull fixed OS packages (Trivy CRITICAL gate); the base image tag stays pinned
RUN apt-get update && apt-get -y upgrade && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
COPY config/ /etc/idea-validator/
ENV CONFIG_DIR=/etc/idea-validator
COPY services/orchestrator/src ./src
USER 10001
EXPOSE 8000
CMD ["uvicorn", "--factory", "src.main:build", "--host", "0.0.0.0", "--port", "8000"]
