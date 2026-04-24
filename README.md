# ColdCompile

A personal cold-outreach pipeline: LangGraph orchestrates company research →
contact discovery → email verification → resume-matched drafting → Gmail draft,
driven either by an auto scheduler that scrapes new-grad postings or by a CSV
of target companies. The UI is a Next.js + Tailwind app that talks to a thin
FastAPI layer over the existing Python pipeline.

## Layout

```
backend/        FastAPI app, LangGraph pipeline, CLI entry points, data
frontend/       Next.js 16 / React 19 / Tailwind 4 app (the UI)
scripts/        dev.sh + setup.sh helpers
```

See [backend/README.md](backend/README.md) for the REST + SSE API surface.

## First-time setup

```bash
./scripts/setup.sh          # creates ./venv, installs backend + frontend deps
```

Requires Python 3.11+, Node 20+, and `npm`.

Seed values for API keys already live in `backend/.env` for local dev. The
Settings page writes user-edited values to `backend/data/settings.json`;
`.env` is only consulted on first boot.

## Running

```bash
./scripts/dev.sh
```

That starts two servers:

- **Backend** `uvicorn backend.app.main:app --reload --port 8000`
- **Frontend** `npm run dev` on port 3000, proxying `/api/*` to the backend

Open [http://localhost:3000](http://localhost:3000). The scheduler is paused
by default; start it from the Scheduler page or run one cycle via
**Run scrape cycle now** on the dashboard.

### Running the two servers manually

If you prefer two terminals instead of `dev.sh`:

```bash
# terminal 1 - backend
./venv/bin/python -m uvicorn backend.app.main:app --reload --port 8000

# terminal 2 - frontend
cd frontend && npm run dev
```

macOS users: if pages 404 on first load because of `EMFILE: too many open
files`, run `ulimit -n 8192` before `npm run dev`. `./scripts/dev.sh`
already does this for you.

## Live pipeline events

Each pipeline run emits Server-Sent Events on `/api/events/runs/{run_id}`:

```
{"type":"pipeline_start","run_id":"r_ab12","job_id":"e3f9...","trigger":"manual"}
{"type":"node_start","node":"research","note":"Tavily · company research"}
{"type":"node_complete","node":"research","status":"success","duration_ms":1820,"reveal":{"company_context":"..."}}
...
{"type":"pipeline_complete","run_id":"r_ab12","status":"drafted","finished_at":"..."}
```

The job detail page (`/jobs/:id`) subscribes to the stream as soon as the run
starts and animates the 7-node DAG live.

## CLIs (still available)

The pre-existing scripts live in `backend/cli/` and work from the repo root:

```bash
./venv/bin/python -m backend.cli.csv_run            # one-shot CSV outreach
./venv/bin/python -m backend.cli.auto_outreach      # scheduler loop
./venv/bin/python -m backend.cli.auto_outreach --once
```

## Notes

- **Local-first**. File-backed state (`backend/data/*.json`, `.cache/`) assumes
  one long-running process — fine for a laptop or a VM, not a serverless host.
- **One pipeline run at a time**. Gmail OAuth and the shared `run_stats` dict
  aren't thread-safe, so the pipeline service serializes runs behind an
  `asyncio.Lock`. The Re-run button is disabled while a run is live.
- **Gmail OAuth**. First-time auth uses the local-server flow from the
  Python side. After uploading `credentials.json` via Settings, kick off one
  run from the host (e.g. via the dashboard or the CLI) to complete the
  handshake; the token is cached in `backend/token.json`.
