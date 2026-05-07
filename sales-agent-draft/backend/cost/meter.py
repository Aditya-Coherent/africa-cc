"""Per-call cost tracking. Every external API or LLM call should write one row.

Usage:
    from backend.cost.meter import record
    record(run_id="abc123", company_name="Tata Motors",
           source="openai", operation="extraction",
           cost_inr=0.42, tokens_in=1500, tokens_out=400)

Reads (per run):
    from backend.cost.meter import summarize_run
    summary = summarize_run("abc123")
    # {"total_inr": 12.34, "by_source": {...}, "by_company": {...}, "rows": 87}

Designed to be cheap and silent — failures never break the calling pipeline.
The DB is the source of truth; no in-memory aggregation, no buffering.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Optional

logger = logging.getLogger(__name__)


# ── Ambient context (run_id, company_name) ─────────────────────────────────
# Cost-producing helpers (Tavily, OpenAI, Apollo, ...) live deep in cache.py
# and pipeline modules — passing run_id through every signature would be
# invasive. Instead, the pipeline step opens a `cost_context(run_id, company)`
# at the top of each company iteration, and any record() call inside the
# block automatically inherits both fields.
_run_id: ContextVar[str] = ContextVar("cost_run_id", default="")
_company_name: ContextVar[str] = ContextVar("cost_company_name", default="")
_company_id: ContextVar[str] = ContextVar("cost_company_id", default="")


@contextmanager
def cost_context(run_id: str = "", company_name: str = "", company_id: str = ""):
    """Set ambient (run_id, company) for any record() calls inside this block.

    Pass empty strings to leave a field unchanged. Restores previous values
    on exit. Re-entrant.
    """
    tok_run = _run_id.set(run_id) if run_id else None
    tok_co = _company_name.set(company_name) if company_name else None
    tok_cid = _company_id.set(company_id) if company_id else None
    try:
        yield
    finally:
        if tok_run is not None: _run_id.reset(tok_run)
        if tok_co is not None: _company_name.reset(tok_co)
        if tok_cid is not None: _company_id.reset(tok_cid)


def current_run_id() -> str:
    return _run_id.get()


def current_company_name() -> str:
    return _company_name.get()

# ── Per-1k-token costs (USD) → converted to INR at ~83 rupees/USD ──────────
# Update these when models change. Source: Anthropic + OpenAI public pricing.
USD_TO_INR = 83.0

LLM_COSTS_USD_PER_1K = {
    # OpenAI
    "gpt-4o":              {"in": 0.0025, "out": 0.010},
    "gpt-4o-mini":         {"in": 0.00015, "out": 0.0006},
    "text-embedding-3-small": {"in": 0.00002, "out": 0.0},
    "text-embedding-3-large": {"in": 0.00013, "out": 0.0},
    # Anthropic
    "claude-haiku-4-5":    {"in": 0.001, "out": 0.005},
    "claude-sonnet-4-6":   {"in": 0.003, "out": 0.015},
}

# Per-call flat costs (USD)
FLAT_COSTS_USD = {
    "tavily_search":   0.005,   # ~$5/1k searches on basic plan
    "apollo_people":   0.0,     # free tier
    "apollo_email":    0.05,    # ~₹4 per credit
    "scrapegraph":     0.02,    # rough — varies by page count
    "ddg":             0.0,     # free
    "google_news":     0.0,     # free RSS
}


def estimate_llm_cost_inr(model: str, tokens_in: int = 0, tokens_out: int = 0) -> float:
    """Estimate INR cost of one LLM call from token counts."""
    rates = LLM_COSTS_USD_PER_1K.get(model)
    if not rates:
        return 0.0
    usd = (tokens_in / 1000) * rates["in"] + (tokens_out / 1000) * rates["out"]
    return round(usd * USD_TO_INR, 4)


def estimate_flat_cost_inr(operation: str) -> float:
    """Estimate INR cost of one flat-rate external API call."""
    usd = FLAT_COSTS_USD.get(operation, 0.0)
    return round(usd * USD_TO_INR, 4)


def record(
    source: str,
    operation: str,
    cost_inr: float,
    run_id: str = "",
    company_name: str = "",
    company_id: str = "",
    tokens_in: int = 0,
    tokens_out: int = 0,
) -> None:
    """Write one cost row. Failures are logged and swallowed — never raise.

    Call this immediately after any paid API or LLM call. The `cost_inr` should
    be calculated at the call site (use estimate_llm_cost_inr / estimate_flat_cost_inr).

    `run_id` / `company_name` / `company_id` default to whatever is set by the
    surrounding `cost_context(...)` block. If no run_id is in scope, the row is
    silently dropped (so on-demand modal calls don't pollute the table).
    """
    if not run_id:
        run_id = _run_id.get()
    if not company_name:
        company_name = _company_name.get()
    if not company_id:
        company_id = _company_id.get()
    if not run_id:
        return
    try:
        from backend.database import get_session, CostLog
        sess = get_session()
        try:
            sess.add(CostLog(
                run_id=run_id,
                company_id=company_id,
                company_name=company_name,
                source=source,
                operation=operation,
                cost_inr=float(cost_inr or 0.0),
                tokens_in=int(tokens_in or 0),
                tokens_out=int(tokens_out or 0),
            ))
            sess.commit()
        finally:
            sess.close()
    except Exception as e:
        logger.warning("cost_meter.record failed (%s/%s): %s", source, operation, e)


def summarize_run(run_id: str) -> dict:
    """Aggregate spend for a single pipeline run.

    Returns:
        {
            "run_id": "...",
            "rows": int,
            "total_inr": float,
            "by_source": {"openai": 4.20, "tavily": 1.10, ...},
            "by_company": {"Tata Motors": 1.85, "Wakefit": 0.92, ...},
            "by_operation": {"extraction": 3.50, "search": 0.80, ...},
        }
    """
    try:
        from backend.database import get_session, CostLog
        sess = get_session()
        try:
            rows = sess.query(CostLog).filter(CostLog.run_id == run_id).all()
            by_source: dict[str, float] = {}
            by_company: dict[str, float] = {}
            by_operation: dict[str, float] = {}
            total = 0.0
            for r in rows:
                cost = float(r.cost_inr or 0.0)
                total += cost
                by_source[r.source] = by_source.get(r.source, 0.0) + cost
                key = r.company_name or r.company_id or "(unknown)"
                by_company[key] = by_company.get(key, 0.0) + cost
                by_operation[r.operation] = by_operation.get(r.operation, 0.0) + cost
            return {
                "run_id": run_id,
                "rows": len(rows),
                "total_inr": round(total, 2),
                "by_source": {k: round(v, 2) for k, v in by_source.items()},
                "by_company": {k: round(v, 2) for k, v in by_company.items()},
                "by_operation": {k: round(v, 2) for k, v in by_operation.items()},
            }
        finally:
            sess.close()
    except Exception as e:
        logger.warning("cost_meter.summarize_run failed: %s", e)
        return {"run_id": run_id, "rows": 0, "total_inr": 0.0,
                "by_source": {}, "by_company": {}, "by_operation": {},
                "error": str(e)}
