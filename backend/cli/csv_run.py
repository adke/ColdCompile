"""CSV-driven cold outreach (one-shot run over a list of target companies).

Usage:
    python -m backend.cli.csv_run [csv_path]

Defaults to backend/data/targets.csv when no path is supplied.
"""

from __future__ import annotations

import csv
import json
import logging
import os
import sys
import time
from datetime import date

from dotenv import load_dotenv
from pypdf import PdfReader
from tqdm import tqdm

from backend.core.cache import run_stats
from backend.core.graph import graph
from backend.core.paths import CONTACTED_PATH, ENV_PATH, RESUME_PATH, TARGETS_CSV_PATH, ensure_dirs
from backend.core.state import OutreachState

load_dotenv(ENV_PATH)

LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)-5s %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)


def load_contacted() -> dict:
    if CONTACTED_PATH.exists():
        with open(CONTACTED_PATH) as f:
            return json.load(f)
    return {}


def save_contacted(contacted: dict) -> None:
    CONTACTED_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(CONTACTED_PATH, "w") as f:
        json.dump(contacted, f, indent=2)


def main() -> None:
    ensure_dirs()

    resume_path = os.environ.get("RESUME_PATH") or str(RESUME_PATH)
    if not os.path.exists(resume_path):
        print(f"Error: Resume not found at '{resume_path}'. Set RESUME_PATH in .env.")
        sys.exit(1)

    reader = PdfReader(resume_path)
    resume_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    resume_text = resume_text[:8000]
    print(f"Loaded resume ({len(resume_text)} chars)")

    csv_path = sys.argv[1] if len(sys.argv) > 1 else str(TARGETS_CSV_PATH)
    if not os.path.exists(csv_path):
        print(f"Error: Targets CSV not found at '{csv_path}'.")
        sys.exit(1)

    with open(csv_path) as f:
        rows = list(csv.DictReader(f))

    contacted = load_contacted()
    print(f"Processing {len(rows)} companies...\n")

    for i, row in enumerate(tqdm(rows, desc="Companies", unit="company", position=0, leave=True)):
        company = row["company_name"]
        role = row.get("target_role", "Engineering Manager")
        domain = (row.get("domain") or "").strip()

        prev_emails = [c["email"] for c in contacted.get(company, [])]

        initial_state: OutreachState = {
            "company_name": company,
            "target_role": role,
            "company_context": "",
            "company_industry": "",
            "company_domain": domain,
            "lead": {"name": "", "email": "", "position": "", "source": ""},
            "status": "pending",
            "resume_text": resume_text,
            "selected_internship": "",
            "email_subject": "",
            "email_draft": "",
            "contacted_emails": prev_emails,
        }

        result: dict | None = None
        with tqdm(total=7, desc=company, unit="node", position=1, leave=False,
                  bar_format="{desc}: {bar}| {n_fmt}/{total_fmt} [{postfix}]") as pbar:
            for chunk in graph.stream(initial_state, stream_mode=["updates", "values"], version="v2"):
                if chunk["type"] == "updates":
                    for node_name in chunk["data"].keys():
                        pbar.set_postfix_str(node_name)
                        pbar.update(1)
                elif chunk["type"] == "values":
                    result = chunk["data"]
                    pbar.set_postfix_str("done")
        result = result or {}

        lead = result.get("lead") or {}
        lead_name = lead.get("name", "")
        lead_email = lead.get("email", "")

        if result.get("status") == "drafted":
            source = lead.get("source", "unknown")
            tqdm.write(f"  -> Draft created for {lead_name} ({lead_email}) [source: {source}]")
            contacted.setdefault(company, []).append({
                "name": lead_name,
                "email": lead_email,
                "position": lead.get("position", ""),
                "source": source,
                "date": str(date.today()),
            })
            save_contacted(contacted)
        elif result.get("status") == "no_lead_found":
            tqdm.write(f"  -> Skipped: No new contact found for {company}")
        elif result.get("status") == "bounced":
            tqdm.write(f"  -> Skipped: Email bounced ({lead_email})")
            if lead_email:
                contacted.setdefault(company, []).append({
                    "name": lead_name,
                    "email": lead_email,
                    "position": lead.get("position", ""),
                    "source": lead.get("source", "unknown"),
                    "date": str(date.today()),
                    "status": "bounced",
                })
                save_contacted(contacted)
        else:
            tqdm.write(f"  -> Ended with status: {result.get('status')}")

        if i < len(rows) - 1:
            tqdm.write("  Waiting 1s...")
            time.sleep(1)

    print("\n" + "=" * 50)
    print("RUN SUMMARY")
    print("=" * 50)
    print(f"  Companies processed        : {len(rows)}")
    print(f"  Tavily API calls           : {run_stats['tavily_api_calls']}")
    print(f"  Hunter API calls           : {run_stats['hunter_api_calls']}")
    print(f"  Serper API calls           : {run_stats['serper_api_calls']}")
    print(f"  MyEmailVerifier API calls  : {run_stats['myemailverifier_api_calls']}")
    print(f"  Cache hits                 : {run_stats['cache_hits']}")
    print(f"  Cache misses               : {run_stats['cache_misses']}")
    print("=" * 50)
    print("Done!")


if __name__ == "__main__":
    main()
