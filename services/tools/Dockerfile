# M5 Tool Layer — multi-stage, non-root, pinned (Guide §4.4)
FROM python:3.12.8-slim AS build
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12.8-slim
RUN useradd -m -u 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
COPY config/ ./config/
COPY src/ ./src/
USER 10001
EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
