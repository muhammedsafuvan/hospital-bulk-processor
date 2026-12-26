# Hospital Bulk Processing Service

A FastAPI service that accepts a CSV of hospitals, creates each one through the
[Hospital Directory API](https://hospital-directory.onrender.com/docs), and activates the
batch only after every record has been created.

**Live URL:** `<add your Render URL here>`

## Contents

- [Features](#features)
- [Architecture](#architecture)
- [Run locally](#run-locally)
- [Run with Docker](#run-with-docker)
- [Configuration](#configuration)
- [CSV format](#csv-format)
- [API reference](#api-reference)
- [Testing](#testing)
- [Deploy to Render](#deploy-to-render)
- [Performance](#performance)
- [Limitations and next steps](#limitations-and-next-steps)
- [Troubleshooting](#troubleshooting)

## Features

- Bulk creation from CSV with concurrent upstream calls
- CSV validation endpoint that creates nothing
- Progress polling for background uploads
- Resume or roll back failed batches
- Idempotent uploads and double submit protection
- Structured JSON logs
- Retries with exponential backoff, checking the batch first to avoid duplicates

## Architecture

```
Client -> API routes -> BulkService -> DirectoryGateway (httpx) -> Hospital Directory API
                             |
                             +-------> BatchRepository (in memory)
```

```
app/
  api/            routes and response schemas
  core/           settings
  domain/         models, errors and interfaces (ports)
  services/       CSV parsing and the bulk workflow
  clients/        upstream HTTP gateway
  repositories/   batch state storage
  main.py         application wiring
tests/
  unit/           parser and service tests
  integration/    API test with a fake gateway
```

### Processing workflow

1. Validate the whole CSV. Any error rejects the file before an upstream call is made.
2. Generate a batch UUID.
3. Create the hospitals concurrently (20 in flight by default).
4. Reconcile with the upstream batch, then retry only the missing rows.
5. When all rows exist and the record count matches, activate the batch.
6. Return the results. If any row is still missing, the batch is left inactive.

## Run locally

### Prerequisites

- Git
- [uv](https://docs.astral.sh/uv/) (it downloads Python 3.12 if you don't have it)

```bash
# macOS or Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows PowerShell
irm https://astral.sh/uv/install.ps1 | iex
```

### Steps

1. Get the code and enter the project folder.

   ```bash
   git clone <your-repository-url>
   cd hospital-bulk-service
   ```

2. Create the virtual environment and install dependencies.

   ```bash
   uv venv --python 3.12
   uv sync
   ```

   If `.venv` already exists, skip `uv venv`.

3. Activate it.

   ```bash
   source .venv/bin/activate          # macOS or Linux
   .venv\Scripts\Activate.ps1         # Windows PowerShell
   ```

4. Start the server.

   ```bash
   uvicorn app.main:app --reload
   ```

5. Open the Swagger UI at http://127.0.0.1:8000/docs.

## Run with Docker

Docker is the only requirement. From the project folder:

```bash
docker build -t hospital-bulk .
docker run --rm -p 8000:8000 hospital-bulk
```

Then open http://127.0.0.1:8000/docs. To override a setting:

```bash
docker run --rm -p 8000:8000 -e BULK_MAX_CONCURRENCY=10 hospital-bulk
```

### Docker Compose

```bash
docker compose up --build -d     # build and start
docker compose ps                # status should become healthy
docker compose logs -f           # follow logs
docker compose down              # stop and remove
```

To override a setting: `BULK_MAX_CONCURRENCY=10 docker compose up -d`.

## Configuration

Set these as environment variables, or in a `.env` file for local runs.

| Variable | Default | Meaning |
|---|---|---|
| `BULK_DIRECTORY_API_BASE_URL` | `https://hospital-directory.onrender.com` | Upstream API |
| `BULK_REQUEST_TIMEOUT_SECONDS` | `60` | Timeout for upstream requests |
| `BULK_MAX_CONCURRENCY` | `20` | Parallel create requests per process |
| `BULK_MAX_RETRIES` | `3` | Retry attempts after the first try |
| `BULK_MAX_CSV_ROWS` | `20` | Maximum hospitals per file |
| `BULK_MAX_CSV_BYTES` | `65536` | Maximum file size |

## CSV format

```csv
name,address,phone
General Hospital,"12 MG Road, Kochi",555-0101
City Care,45 Park Street,
```

- UTF-8 encoded, with a header row
- `name` and `address` are required, `phone` is optional
- Quote any value that contains a comma
- Blank lines are ignored
- Row numbers in responses count data rows, starting at 1

## API reference

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Health check |
| POST | `/hospitals/bulk/validate` | Check a CSV without creating anything |
| POST | `/hospitals/bulk` | Create and activate hospitals |
| GET | `/hospitals/bulk/{batch_id}` | Progress and results |
| POST | `/hospitals/bulk/{batch_id}/resume` | Retry a failed batch |
| DELETE | `/hospitals/bulk/{batch_id}` | Roll back a failed batch |

The examples below use:

```bash
BASE=http://127.0.0.1:8000
```

### GET /health

```bash
curl $BASE/health
```

```json
{"status": "ok"}
```

### POST /hospitals/bulk/validate

Multipart form field `file`. Returns `200` for both valid and invalid CSV content.

```bash
curl -F "file=@hospitals.csv" $BASE/hospitals/bulk/validate
```

```json
{"valid": false, "total_hospitals": 0, "errors": ["Row 1: Missing required value: name"]}
```

### POST /hospitals/bulk

| Input | Type | Default | Meaning |
|---|---|---|---|
| `file` | multipart form | required | The CSV file |
| `wait` | query boolean | `true` | `false` returns at once and processes in the background |

```bash
curl -F "file=@hospitals.csv" "$BASE/hospitals/bulk"
curl -F "file=@hospitals.csv" "$BASE/hospitals/bulk?wait=false"
```

Status `200` when waiting, `202` in the background, `422` for an invalid file.

A `200` means processing finished, not that it succeeded. Check `status` and
`batch_activated`.

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "completed",
  "total_hospitals": 1,
  "processed_hospitals": 1,
  "failed_hospitals": 0,
  "processing_time_seconds": 1.42,
  "batch_activated": true,
  "error": null,
  "hospitals": [
    {
      "row": 1,
      "hospital_id": 101,
      "name": "General Hospital",
      "status": "created_and_activated",
      "error": null
    }
  ]
}
```

| Batch status | Meaning |
|---|---|
| `processing` | Work is in progress |
| `completed` | All rows created and activated |
| `failed` | Not activated, see `error` and each row |

| Row status | Meaning |
|---|---|
| `pending` | Not attempted yet |
| `created` | Created but not activated |
| `created_and_activated` | Done |
| `failed` | Creation failed |

A CSV rejected with `422` looks like this:

```json
{"detail": [{"row": 1, "message": "Missing required value: name"}]}
```

### GET /hospitals/bulk/{batch_id}

Same response shape as above. Poll it after using `wait=false`.

```bash
curl $BASE/hospitals/bulk/<batch_id>
```

Returns `404` for an unknown batch and `422` for a malformed UUID.

### POST /hospitals/bulk/{batch_id}/resume

Retries the missing rows of a failed batch, then activates it. Waits for the result.

```bash
curl -X POST $BASE/hospitals/bulk/<batch_id>/resume
```

Returns `200` with the batch, `404` if unknown, or `409` if it is still processing.
Resuming a completed batch changes nothing.

### DELETE /hospitals/bulk/{batch_id}

Deletes the upstream records of a failed batch and marks it `rolled_back`.

```bash
curl -X DELETE $BASE/hospitals/bulk/<batch_id>
```

Returns `200`, `404` if unknown, `409` if processing or completed, or `502` if the
upstream delete fails.

### Idempotency

`POST /hospitals/bulk` accepts an optional `Idempotency-Key` header (up to 128 characters).

- Same key and same rows within 24 hours returns the original batch.
- Same key with different rows returns `409`.
- Without a key, identical rows within 60 seconds return the original batch.
- Replays carry the header `Idempotent-Replayed: true`, and `202` if still processing.
- A replayed failed batch is not retried. Use resume. A rolled back batch can be uploaded again.

Settings: `BULK_IDEMPOTENCY_KEY_TTL_SECONDS` and `BULK_DUPLICATE_WINDOW_SECONDS`.

## Logging

The service writes JSON lines with the batch ID, row number, upstream status and
duration where relevant. Hospital names, addresses and phones are not logged.

## Testing

### Automated

No calls are made to the real upstream API.

```bash
pytest -v
pytest --cov=app --cov-report=term-missing
ruff check . && ruff format --check .
mypy app
```

### Manual

These calls **write to the real Hospital Directory API**.

1. Start the server and open http://127.0.0.1:8000/docs.
2. Save the sample under [CSV format](#csv-format) as `hospitals.csv`.
3. Run `POST /hospitals/bulk/validate`. Expect `valid: true`.
4. Run `POST /hospitals/bulk`. Expect `batch_activated: true`.
5. Run `GET /hospitals/bulk/{batch_id}` with the returned ID.
6. Upload again with `wait=false`, then poll until `completed`.
7. Upload a file with a blank name. Expect `422`.
8. Clean up each test batch:

```bash
curl -X DELETE https://hospital-directory.onrender.com/hospitals/batch/<batch_id>
```

## Deploy to Render

1. Push the repository to GitHub, including `Dockerfile`, `render.yaml` and `uv.lock`.
2. In Render, choose **New**, then **Blueprint**, and select the repository.
3. Wait for the build, then open `https://<your-service>.onrender.com/docs`.
4. Add the URL at the top of this file.

## Performance

- Bounded concurrency with `asyncio` and a semaphore
- One shared HTTP client for connection pooling
- Full validation before any network call
- Permanent errors are not retried

When repeating a benchmark, send a new `Idempotency-Key` each time.

Measured with a 20 row CSV against the deployed Hospital Directory API:

| Concurrency | Processing time |
|---|---|
| 1 | 101.18 s|
| 5 | 20.52 s |
| 10 | 10.6 s |
| 20 (default) | 5.72 s |

Going from 5 to 20 is roughly 4 times faster. A single upstream create took about
5.4 s, so upstream latency is the main cost. Sequential processing would take about
108 s (an estimate, not measured). These are individual runs and will vary with
upstream load.

## Limitations and next steps

- Batch state is in memory. A restart loses it, so run a single worker.
- Background tasks run inside the web process and do not survive a restart.
- Idempotency state is in memory and not shared between instances.
- Reconciliation matches on name, address and phone because the upstream API has
  no idempotency key.
- There is no authentication.
- The task limits files to 20 hospitals, although its sample response shows 25.

Next steps: Redis or PostgreSQL storage, a task queue, resume locking and authentication.

## Troubleshooting

| Problem | Fix |
|---|---|
| `ModuleNotFoundError: app...` | Run from the project root and check the file exists |
| First request is slow | The upstream service may be waking up |
| Port 8000 is in use | Add `--port 8001`, or use `-p 8001:8000` with Docker |
| `404` for a batch after restart | Expected, because state is in memory |