# Lint + every unit test, as an image build: if a test fails, the build (and the pipeline stage) fails.
# Used by the Jenkinsfile; works with Docker-outside-of-Docker because the context is sent to the daemon.
FROM python:3.12.8-slim
WORKDIR /repo
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 DISABLE_SQLALCHEMY_CEXT_RUNTIME=1
COPY requirements-dev.txt ./
COPY libs/kbcore ./libs/kbcore
COPY libs/common ./libs/common
COPY services/tools/requirements.txt req/tools.txt
COPY services/scouts/requirements.txt req/scouts.txt
COPY services/kb/requirements.txt req/kb.txt
COPY services/analyst/requirements.txt req/analyst.txt
COPY services/critic/requirements.txt req/critic.txt
COPY services/verdict/requirements.txt req/verdict.txt
COPY services/profile/requirements.txt req/profile.txt
COPY services/validators/requirements.txt req/validators.txt
COPY services/ideation/requirements.txt req/ideation.txt
COPY services/agentops/requirements.txt req/agentops.txt
COPY services/orchestrator/requirements.txt req/orchestrator.txt
COPY services/gateway/requirements.txt req/gateway.txt
COPY jobs/ingestion/requirements.txt req/ingestion.txt
COPY jobs/finetune/requirements.txt req/finetune.txt
COPY jobs/evaluation/requirements.txt req/evaluation.txt
RUN pip install -r requirements-dev.txt ./libs/kbcore ./libs/common $(for f in req/*.txt; do echo -r $f; done)
COPY . .
RUN ruff check . && bash scripts/test_all.sh
