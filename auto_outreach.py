"""Scheduler-driven job scraping + cold email outreach.

Usage:
    python auto_outreach.py              # loop every N minutes (from config)
    python auto_outreach.py --once       # single run, then exit
    python auto_outreach.py --dry-run    # scrape + filter only, no pipeline
"""

import argparse
import json
import logging
import os
import signal
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timezone

from dotenv import load_dotenv

load_dotenv()

from pypdf import PdfReader
from tqdm import tqdm
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import RetryPolicy

from state import OutreachState
from cache import run_stats
from nodes import (
    research_node,
    classify_node,
    discover_contact_node,
    verify_node,
    resume_node,
    write_node,
    gmail_node,
)
from job_scraper import scrape_new_grad_jobs
from job_store import add_jobs, update_status, get_summary
from scraper_config import SCRAPER_CONFIG

LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)-5s %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

CONTACTED_PATH = "contacted.json"

# ---------------------------------------------------------------------------
# Build the same LangGraph used by main.py
# ---------------------------------------------------------------------------
api_retry = RetryPolicy(
    initial_interval=1.0, backoff_factor=2.0, max_interval=60.0, max_attempts=3
)

builder = StateGraph(OutreachState)

builder.add_node("research", research_node, retry_policy=api_retry)
builder.add_node("classify", classify_node)
builder.add_node("discover_contacts", discover_contact_node, retry_policy=api_retry)
builder.add_node("verify", verify_node)
builder.add_node("resume", resume_node)
builder.add_node("write", write_node)
builder.add_node("gmail", gmail_node)

builder.add_edge(START, "research")
builder.add_edge("research", "classify")
builder.add_edge("classify", "discover_contacts")


def contact_router(state: OutreachState) -> str:
    if state["status"] == "no_lead_found":
        return END
    return "verify"


builder.add_conditional_edges(
    "discover_contacts", contact_router, {"verify": "verify", END: END}
)


def verify_router(state: OutreachState) -> str:
    if state["status"] == "bounced":
        return END
    return "resume"


builder.add_conditional_edges("verify", verify_router, {"resume": "resume", END: END})

builder.add_edge("resume", "write")
builder.add_edge("write", "gmail")
builder.add_edge("gmail", END)

graph = builder.compile()


# ---------------------------------------------------------------------------
# Contact history helpers (shared with main.py)
# ---------------------------------------------------------------------------
def load_contacted() -> dict:
    if os.path.exists(CONTACTED_PATH):
        with open(CONTACTED_PATH) as f:
            return json.load(f)
    return {}


def save_contacted(contacted: dict) -> None:
    with open(CONTACTED_PATH, "w") as f:
        json.dump(contacted, f, indent=2)


# ---------------------------------------------------------------------------
# Terminal display helpers
# ---------------------------------------------------------------------------
def _print_cycle_header(cycle: int, timestamp: str) -> None:
    print(f"\n{'=' * 60}")
    print(f"  SCRAPE CYCLE #{cycle}  |  {timestamp}")
    print(f"{'=' * 60}")


def _print_job_table(jobs: list[dict], label: str = "New Jobs") -> None:
    if not jobs:
        print(f"\n  {label}: none found this cycle.\n")
        return
    print(f"\n  {label} ({len(jobs)}):")
    print(f"  {'Company':<25} {'Title':<35} {'Source':<10}")
    print(f"  {'-' * 25} {'-' * 35} {'-' * 10}")
    for j in jobs:
        company = (j.get("company") or "")[:24]
        title = (j.get("title") or "")[:34]
        source = (j.get("source") or "")[:9]
        print(f"  {company:<25} {title:<35} {source:<10}")
    print()


def _print_cycle_summary(cycle_stats: dict, store_summary: dict) -> None:
    print(f"\n{'-' * 60}")
    print("  CYCLE RESULTS")
    print(f"{'-' * 60}")
    print(f"  Scraped (raw)       : {cycle_stats.get('scraped', 0)}")
    print(f"  New (after dedup)   : {cycle_stats.get('new', 0)}")
    print(f"  Drafted             : {cycle_stats.get('drafted', 0)}")
    print(f"  No contact found    : {cycle_stats.get('no_lead', 0)}")
    print(f"  Bounced             : {cycle_stats.get('bounced', 0)}")
    print(f"  Failed              : {cycle_stats.get('failed', 0)}")
    print(f"\n  Store totals -> {store_summary}")
    print(f"  Tavily API calls           : {run_stats['tavily_api_calls']}")
    print(f"  Hunter API calls           : {run_stats['hunter_api_calls']}")
    print(f"  Serper API calls           : {run_stats['serper_api_calls']}")
    print(f"  MyEmailVerifier API calls  : {run_stats['myemailverifier_api_calls']}")
    print(f"  Cache hits                 : {run_stats['cache_hits']}")
    print(f"  Cache misses               : {run_stats['cache_misses']}")
    print(f"{'=' * 60}\n")


def _print_apply_links(jobs_with_results: list[dict]) -> None:
    """Print job URLs so the user can manually apply."""
    drafted = [j for j in jobs_with_results if j.get("_status") == "drafted"]
    if not drafted:
        return
    print("  APPLY LINKS (drafts created):")
    for j in drafted:
        company = j.get("company", "?")
        title = j.get("title", "?")
        url = j.get("job_url", "")
        print(f"    [{company}] {title}")
        if url:
            print(f"      -> {url}")
    print()


# ---------------------------------------------------------------------------
# Single cycle
# ---------------------------------------------------------------------------
def run_cycle(resume_text: str, contacted: dict, dry_run: bool = False) -> dict:
    """Run one scrape-and-outreach cycle. Returns cycle stats."""
    stats: dict[str, int] = defaultdict(int)

    raw_jobs = scrape_new_grad_jobs()
    stats["scraped"] = len(raw_jobs)

    new_jobs = add_jobs(raw_jobs)
    stats["new"] = len(new_jobs)

    _print_job_table(new_jobs)

    if dry_run:
        print("  [DRY RUN] Skipping pipeline execution.\n")
        return dict(stats)

    if not new_jobs:
        return dict(stats)

    target_role = SCRAPER_CONFIG.get("target_role", "University Recruiter")
    jobs_to_process = new_jobs
    jobs_with_results: list[dict] = []

    for i, job in enumerate(tqdm(jobs_to_process, desc="Processing jobs", unit="job", position=0, leave=True)):
        company = job["company"]
        job_id = job["id"]

        update_status(job_id, "processing")

        prev_emails = [c["email"] for c in contacted.get(company, [])]

        initial_state: OutreachState = {
            "company_name": company,
            "target_role": target_role,
            "company_context": "",
            "company_industry": "",
            "company_domain": job.get("company_domain", ""),
            "lead": {"name": "", "email": "", "position": "", "source": ""},
            "status": "pending",
            "resume_text": resume_text,
            "selected_internship": "",
            "email_subject": "",
            "email_draft": "",
            "contacted_emails": prev_emails,
            "job_title": job.get("title", ""),
            "job_url": job.get("job_url", ""),
            "job_description": job.get("description", ""),
        }

        result = None
        with tqdm(total=7, desc=company[:30], unit="node", position=1, leave=False,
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
        final_status = result.get("status", "failed")

        job_result = {**job, "_status": final_status}

        if final_status == "drafted":
            stats["drafted"] += 1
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
            update_status(job_id, "drafted", lead=lead, email_subject=result.get("email_subject", ""))
        elif final_status == "no_lead_found":
            stats["no_lead"] += 1
            tqdm.write(f"  -> Skipped: No contact found for {company}")
            update_status(job_id, "skipped")
        elif final_status == "bounced":
            stats["bounced"] += 1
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
            update_status(job_id, "skipped")
        else:
            stats["failed"] += 1
            tqdm.write(f"  -> Ended with status: {final_status}")
            update_status(job_id, "failed")

        jobs_with_results.append(job_result)

        if i < len(jobs_to_process) - 1:
            time.sleep(1)

    _print_apply_links(jobs_with_results)
    return dict(stats)


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="Auto job scraping + cold email outreach")
    parser.add_argument("--once", action="store_true", help="Run a single cycle then exit")
    parser.add_argument("--dry-run", action="store_true", help="Scrape and filter only, skip pipeline")
    parser.add_argument("--interval", type=int, default=None, help="Override interval in minutes")
    args = parser.parse_args()

    resume_path = os.environ.get("RESUME_PATH", "2026 SWE Resume 2.0 - D1.pdf")
    if not os.path.exists(resume_path):
        print(f"Error: Resume not found at '{resume_path}'. Set RESUME_PATH in .env.")
        sys.exit(1)

    reader = PdfReader(resume_path)
    resume_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    resume_text = resume_text[:8000]
    print(f"Loaded resume ({len(resume_text)} chars)")

    contacted = load_contacted()
    interval = args.interval or SCRAPER_CONFIG.get("interval_minutes", 30)

    shutdown = False

    def _handle_signal(sig, frame):
        nonlocal shutdown
        print("\n\nShutting down gracefully after current cycle...")
        shutdown = True

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    cycle = 0
    while True:
        cycle += 1
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        _print_cycle_header(cycle, timestamp)

        contacted = load_contacted()
        cycle_stats = run_cycle(resume_text, contacted, dry_run=args.dry_run)

        store_summary = get_summary()
        _print_cycle_summary(cycle_stats, store_summary)

        if args.once or shutdown:
            print("Done.")
            break

        print(f"  Next cycle in {interval} minutes. Press Ctrl+C to stop.\n")
        for _ in range(interval * 60):
            if shutdown:
                break
            time.sleep(1)
        if shutdown:
            print("Done.")
            break


if __name__ == "__main__":
    main()
