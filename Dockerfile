# Backend (FastAPI) pro nasazení na VPS. Frontend jede zvlášť na Vercelu.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    S2D_RUNS_DIR=/data/runs

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY story2data ./story2data
COPY contracts ./contracts
COPY data ./data
COPY scripts ./scripts
COPY deploy/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
