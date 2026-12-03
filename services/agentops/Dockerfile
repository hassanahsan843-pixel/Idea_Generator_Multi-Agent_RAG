# M13 AgenticOps - build from the REPO ROOT (needs libs/common, rubrics/, prompts/, config/):
#   docker build -f services/agentops/Dockerfile -t agentops:$TAG .
FROM python:3.12.8-slim AS build
WORKDIR /build
COPY libs/common ./common
COPY services/agentops/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install ./common -r requirements.txt

FROM python:3.12.8-slim
# Security: pull fixed OS packages (Trivy CRITICAL gate); the base image tag stays pinned
RUN apt-get update && apt-get -y upgrade && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 10001 app && mkdir -p /data/traces && chown 10001:10001 /data/traces
WORKDIR /app
COPY --from=build /install /usr/local
COPY rubrics/ /etc/idea-validator/rubrics/
COPY prompts/ /etc/idea-validator/prompts/
COPY config/ /etc/idea-validator/
ENV RUBRICS_DIR=/etc/idea-validator/rubrics PROMPTS_DIR=/etc/idea-validator/prompts CONFIG_DIR=/etc/idea-validator TRACE_DIR=/data/traces
COPY services/agentops/src ./src
USER 10001
EXPOSE 8000
CMD ["uvicorn", "--factory", "src.main:build", "--host", "0.0.0.0", "--port", "8000"]
