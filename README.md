# Hospital Bulk Processing Service

## Run
    uv sync && source .venv/bin/activate
    uvicorn app.main:app --reload      # docs at /docs

## Test
    pytest --cov=app

## API
- POST /hospitals/bulk (add ?wait=false for background processing)
- POST /hospitals/bulk/validate
- GET /hospitals/bulk/{batch_id}
- POST /hospitals/bulk/{batch_id}/resume

## Design
Routes, service, ports, adapters. Rows are created with bounded concurrency,
reconciled before retries, and activated only when every row exists.

## Limits and trade offs
- 20 rows by default (BULK_MAX_CSV_ROWS). The sample response showing 25 conflicts with this.
- State is in memory: run one worker; a restart loses batch progress.
- Next: Redis or PostgreSQL repository and a task queue.
