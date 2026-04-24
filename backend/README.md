# ColdCompile backend

FastAPI + LangGraph. All state lives on disk under `backend/data/`:

- `scraped_jobs.json` — job store (`core/job_store.py`)
- `contacted.json` — outreach history
- `cycles.json` — per-cycle metrics for the dashboard chart
- `scraper_config.json` — user-edited scraper knobs
- `settings.json` — user-edited API keys + models (takes precedence over `.env`)
- `.cache/` — Tavily / Hunter / Serper / MyEmailVerifier response cache

Secrets: `backend/.env`, `backend/credentials.json`, `backend/token.json`.

## Running

```bash
# From repo root
./venv/bin/python -m uvicorn backend.app.main:app --reload --port 8000
```

`/api/health` returns status for Gmail + scheduler. Everything else lives under
the same prefix.

## REST endpoints

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/jobs` | List jobs (filter `status`, `q`) |
| GET | `/api/jobs/{id}` | Single job (includes `run_id` if one is active) |
| POST | `/api/jobs/{id}/run` | Re-run the pipeline for one job (returns `{run_id}`) |
| GET | `/api/contacts` | ContactedHistory (company → rows) |
| GET | `/api/contacts/flat` | Flat recent list |
| GET | `/api/contacts/export` | Download `contacted.json` |
| POST | `/api/csv/run` | Multipart file **or** JSON `{rows: CsvTarget[]}` |
| GET | `/api/csv/state` | Last batch summary |
| GET | `/api/scheduler/state` | `{running, secondsUntilNextRun, lastCycleAt, lastCycle}` |
| GET/PUT | `/api/scheduler/config` | Read/write scraper config |
| POST | `/api/scheduler/start` | Start the background loop |
| POST | `/api/scheduler/stop` | Stop the loop |
| POST | `/api/scheduler/trigger` | Run one cycle now (doesn't affect schedule) |
| GET | `/api/settings` | Redacted view of keys + models + gmail status |
| PUT | `/api/settings/keys` | Partial key update (writes `settings.json`) |
| PUT | `/api/settings/models` | Save model names |
| POST | `/api/settings/resume` | Multipart PDF upload |
| POST | `/api/settings/gmail/credentials` | Upload `credentials.json` |
| DELETE | `/api/settings/gmail` | Remove cached token |
| GET | `/api/dashboard/summary` | Aggregated home-page data |

## SSE

- `GET /api/events` — global stream (scheduler heartbeats every 5s, cycle
  lifecycle, job created/updated, CSV batch updates).
- `GET /api/events/runs/{run_id}` — per-pipeline-run stream (`node_start` /
  `node_complete` / `pipeline_complete`). Includes a small replay buffer so
  late subscribers catch up.

## CLIs

Still functional — they import the same compiled `graph` via `core/graph.py`.

```bash
./venv/bin/python -m backend.cli.csv_run [backend/data/targets.csv]
./venv/bin/python -m backend.cli.auto_outreach --once
./venv/bin/python -m backend.cli.auto_outreach --dry-run
```
