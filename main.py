import csv
import json
import logging
import os
import sys
import time
from datetime import date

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

LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)-5s %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)

CONTACTED_PATH = "contacted.json"

# ---------------------------------------------------------------------------
# Build the LangGraph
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

# Linear start: research -> classify -> discover_contacts
builder.add_edge(START, "research")
builder.add_edge("research", "classify")
builder.add_edge("classify", "discover_contacts")


# After discover_contacts — end if no lead found
def contact_router(state: OutreachState) -> str:
    if state["status"] == "no_lead_found":
        return END
    return "verify"


builder.add_conditional_edges(
    "discover_contacts", contact_router, {"verify": "verify", END: END}
)


# After Verify — end if bounced
def verify_router(state: OutreachState) -> str:
    if state["status"] == "bounced":
        return END
    return "resume"


builder.add_conditional_edges("verify", verify_router, {"resume": "resume", END: END})

# Linear tail: resume -> write -> gmail -> END
builder.add_edge("resume", "write")
builder.add_edge("write", "gmail")
builder.add_edge("gmail", END)

graph = builder.compile()

# ---------------------------------------------------------------------------
# Contact history helpers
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
# Execution loop
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    # Load resume PDF once
    resume_path = os.environ.get(
        "RESUME_PATH", "2026 SWE Resume 2.0 - D1.pdf"
    )
    if not os.path.exists(resume_path):
        print(f"Error: Resume not found at '{resume_path}'. Set RESUME_PATH in .env.")
        sys.exit(1)

    reader = PdfReader(resume_path)
    resume_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    resume_text = resume_text[:8000]
    print(f"Loaded resume ({len(resume_text)} chars)")

    # Read target companies from CSV
    csv_path = sys.argv[1] if len(sys.argv) > 1 else "targets.csv"
    if not os.path.exists(csv_path):
        print(f"Error: Targets CSV not found at '{csv_path}'.")
        sys.exit(1)

    with open(csv_path) as f:
        rows = list(csv.DictReader(f))

    # Load contact history
    contacted = load_contacted()

    print(f"Processing {len(rows)} companies...\n")

    for i, row in enumerate(tqdm(rows, desc="Companies", unit="company", position=0, leave=True)):
        company = row["company_name"]
        role = row.get("target_role", "Engineering Manager")
        domain = (row.get("domain") or "").strip()

        # Get previously contacted emails for this company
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

        result = None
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

        if result["status"] == "drafted":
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
        elif result["status"] == "no_lead_found":
            tqdm.write(f"  -> Skipped: No new contact found for {company}")
        elif result["status"] == "bounced":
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
            tqdm.write(f"  -> Ended with status: {result['status']}")

        # Brief pause between companies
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
