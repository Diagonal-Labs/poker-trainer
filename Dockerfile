FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[cloud]"
COPY data ./data
COPY frontend ./frontend

ENV POKERSIM_REPORT_STORE=file
EXPOSE 8000
# Cloud Run sets PORT; local docker keeps 8000.
CMD ["sh", "-c", "exec uvicorn pokersim.request_handler.app:app --host 0.0.0.0 --port ${PORT:-8000}"]
