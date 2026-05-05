"""Single source of truth for the LangGraph pipeline.

`build_graph()` produces the plain compiled graph (for CLIs).
`build_traced_graph(emit)` wraps each node in a tracer that emits
`node_start` / `node_complete` events via the supplied callback.
The tracer output shape matches what [components/live-job-detail.tsx]
expects from `applyEvent`, so the frontend DAG updates in real time.
"""

from __future__ import annotations

import time
from typing import Callable

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import RetryPolicy

from .nodes import (
    classify_node,
    discover_contact_node,
    gmail_node,
    research_node,
    resume_node,
    verify_node,
    write_node,
)
from .state import OutreachState

NodeName = str
Emit = Callable[[dict], None]

NODE_SEQUENCE: list[NodeName] = [
    "research",
    "classify",
    "discover_contacts",
    "verify",
    "resume",
    "write",
    "gmail",
]

NODE_NOTES: dict[NodeName, str] = {
    "research": "Tavily \u00b7 company research",
    "classify": "Ollama \u00b7 keyword gate",
    "discover_contacts": "Hunter \u2192 Serper \u2192 Tavily",
    "verify": "MyEmailVerifier",
    "resume": "Matching resume evidence",
    "write": "OpenRouter \u00b7 drafting",
    "gmail": "Creating Gmail draft",
}

_API_RETRY = RetryPolicy(
    initial_interval=1.0, backoff_factor=2.0, max_interval=60.0, max_attempts=3
)

_NODE_REGISTRY: dict[NodeName, Callable] = {
    "research": research_node,
    "classify": classify_node,
    "discover_contacts": discover_contact_node,
    "verify": verify_node,
    "resume": resume_node,
    "write": write_node,
    "gmail": gmail_node,
}

_RETRIED = {"research", "discover_contacts"}


def _contact_router(state: OutreachState) -> str:
    return END if state.get("status") == "no_lead_found" else "verify"


def _verify_router(state: OutreachState) -> str:
    return END if state.get("status") == "bounced" else "resume"


def _build(node_fns: dict[NodeName, Callable]):
    builder = StateGraph(OutreachState)

    for name, fn in node_fns.items():
        if name in _RETRIED:
            builder.add_node(name, fn, retry_policy=_API_RETRY)
        else:
            builder.add_node(name, fn)

    builder.add_edge(START, "research")
    builder.add_edge("research", "classify")
    builder.add_edge("classify", "discover_contacts")
    builder.add_conditional_edges(
        "discover_contacts", _contact_router, {"verify": "verify", END: END}
    )
    builder.add_conditional_edges(
        "verify", _verify_router, {"resume": "resume", END: END}
    )
    builder.add_edge("resume", "write")
    builder.add_edge("write", "gmail")
    builder.add_edge("gmail", END)

    return builder.compile()


def _reveal_for_node(name: NodeName, out: dict) -> dict:
    """Map node output fields to the frontend-facing reveal shape."""
    if not isinstance(out, dict):
        return {}
    reveal: dict = {}
    if name == "research":
        if out.get("company_context"):
            reveal["company_context"] = out["company_context"]
    elif name == "classify":
        if out.get("company_industry"):
            reveal["company_industry"] = out["company_industry"]
    elif name == "discover_contacts":
        lead = out.get("lead")
        if lead:
            reveal["lead"] = lead
    elif name == "verify":
        if out.get("email_verification"):
            reveal["email_verification"] = out["email_verification"]
    elif name == "resume":
        if out.get("selected_internship"):
            reveal["selected_internship"] = out["selected_internship"]
    elif name == "write":
        if out.get("email_subject"):
            reveal["email_subject"] = out["email_subject"]
        if out.get("email_draft"):
            reveal["email_body"] = out["email_draft"]
    elif name == "gmail":
        if out.get("gmail_draft_id"):
            reveal["gmail_draft_id"] = out["gmail_draft_id"]
    return reveal


def _infer_status(name: NodeName, out: dict, state: OutreachState) -> str:
    """Return the node_result.status value for a completed node."""
    if name == "verify":
        lead = state.get("lead") or {}
        if (out or {}).get("email_verification") == "hunter_verified" or lead.get("source") == "hunter":
            return "skipped"
    return "success"


def _note_for_complete(name: NodeName, out: dict, state: OutreachState, status: str) -> str | None:
    """Short per-node note shown in the DAG after completion."""
    if status == "skipped" and name == "verify":
        return "Hunter verified"
    if name == "discover_contacts":
        lead = (out or {}).get("lead") or {}
        source = lead.get("source")
        if source:
            return f"via {source}"
        if (out or {}).get("status") == "no_lead_found":
            return "no lead"
    if name == "verify":
        verification = (out or {}).get("email_verification")
        if verification and verification != "hunter_verified":
            return verification
    return None


def _trace(name: NodeName, fn: Callable, emit: Emit) -> Callable:
    """Wrap a node function with start/complete event emission."""

    def wrapper(state: OutreachState) -> dict:
        emit({
            "type": "node_start",
            "node": name,
            "note": NODE_NOTES.get(name, ""),
        })
        started = time.perf_counter()
        try:
            out = fn(state) or {}
        except Exception as e:  # pragma: no cover - propagated to the runner
            duration_ms = int((time.perf_counter() - started) * 1000)
            emit({
                "type": "node_complete",
                "node": name,
                "status": "error",
                "duration_ms": duration_ms,
                "note": str(e)[:140],
                "reveal": {},
            })
            raise

        duration_ms = int((time.perf_counter() - started) * 1000)
        status = _infer_status(name, out, state)
        event: dict = {
            "type": "node_complete",
            "node": name,
            "status": status,
            "duration_ms": duration_ms,
            "reveal": _reveal_for_node(name, out),
        }
        note = _note_for_complete(name, out, state, status)
        if note:
            event["note"] = note
        emit(event)
        return out

    wrapper.__name__ = f"traced_{name}"
    return wrapper


def build_graph():
    """Plain compiled graph. No tracing."""
    return _build(dict(_NODE_REGISTRY))


def build_traced_graph(emit: Emit):
    """Compiled graph with each node wrapped to emit start/complete events."""
    traced = {name: _trace(name, fn, emit) for name, fn in _NODE_REGISTRY.items()}
    return _build(traced)


graph = build_graph()
