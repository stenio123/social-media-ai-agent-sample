"""
telemetry.py — Lightweight run telemetry for the brand agent.

Tracks token usage, estimated cost, and source/gate performance per run.
Appends one JSON line per run to run_log.jsonl for offline analysis.

Call order each run:
    telemetry.start_run()
    # ... agent runs, internal calls are wired automatically ...
    telemetry.flush()
"""

import json
from datetime import datetime, timezone
from pathlib import Path

LOG_FILE = Path("run_log.jsonl")

# Approximate cost per 1M tokens via OpenRouter (update if pricing changes)
_COST_PER_1M = {
    "anthropic/claude-haiku-4-5":  {"input": 0.25,  "output": 1.25},
    "anthropic/claude-sonnet-4-6": {"input": 3.00,  "output": 15.00},
}

_run: dict = {}


def start_run():
    global _run
    _run = {
        "ts":        datetime.now(timezone.utc).isoformat(),
        "llm_calls": [],
        "sources":   {},
        "gate":      {},
    }


def record_llm_call(model: str, usage: dict):
    """Called automatically from call_openrouter() and score_item()."""
    if not _run:
        return
    prompt_tokens     = usage.get("prompt_tokens", 0)
    completion_tokens = usage.get("completion_tokens", 0)
    rates = _COST_PER_1M.get(model, {"input": 0.0, "output": 0.0})
    cost  = (prompt_tokens * rates["input"] + completion_tokens * rates["output"]) / 1_000_000
    _run["llm_calls"].append({
        "model":             model,
        "prompt_tokens":     prompt_tokens,
        "completion_tokens": completion_tokens,
        "cost_usd":          round(cost, 6),
    })


def record_sources(items: list[dict]):
    """Record how many items were fetched from each source type."""
    if not _run:
        return
    counts: dict[str, int] = {}
    for item in items:
        src = item.get("source", "unknown").split(":")[0]  # "rss:Feed Name" → "rss"
        counts[src] = counts.get(src, 0) + 1
    _run["sources"]["fetched"] = counts


def record_gate(scored: list[dict], passed: list[dict]):
    """Record gate pass rate and which sources made it through."""
    if not _run:
        return
    passed_by_source: dict[str, int] = {}
    for item in passed:
        src = item.get("source", "unknown").split(":")[0]
        passed_by_source[src] = passed_by_source.get(src, 0) + 1
    _run["gate"] = {
        "scored":           len(scored),
        "passed":           len(passed),
        "pass_rate":        round(len(passed) / len(scored), 2) if scored else 0,
        "passed_by_source": passed_by_source,
    }


def flush() -> dict:
    """Compute totals, append to run_log.jsonl, print summary. Returns run dict."""
    if not _run:
        return {}
    total_tokens = sum(c["prompt_tokens"] + c["completion_tokens"] for c in _run["llm_calls"])
    total_cost   = sum(c["cost_usd"] for c in _run["llm_calls"])
    _run["totals"] = {
        "llm_calls":      len(_run["llm_calls"]),
        "total_tokens":   total_tokens,
        "total_cost_usd": round(total_cost, 6),
    }
    with open(LOG_FILE, "a") as f:
        f.write(json.dumps(_run) + "\n")
    _print_summary(_run)
    return _run


def _print_summary(run: dict):
    totals  = run.get("totals", {})
    gate    = run.get("gate", {})
    fetched = run.get("sources", {}).get("fetched", {})

    print("\n── Telemetry ─────────────────────────────────────────")
    print(f"  LLM calls : {totals.get('llm_calls', 0)}")
    print(f"  Tokens    : {totals.get('total_tokens', 0):,}")
    print(f"  Cost est. : ${totals.get('total_cost_usd', 0):.4f}")
    if fetched:
        print(f"  Fetched   : " + "  ".join(f"{k}={v}" for k, v in fetched.items()))
    if gate:
        passed_str = "  ".join(f"{k}={v}" for k, v in gate.get("passed_by_source", {}).items())
        print(f"  Gate      : {gate['passed']}/{gate['scored']} passed "
              f"({gate['pass_rate']*100:.0f}%)  →  {passed_str or 'none'}")
    print("──────────────────────────────────────────────────────\n")
