"""
quality_gate.py — Relevance scoring and filtering for the brand agent.

This module is the only place where "what's worth Stenio's attention"
is decided. Tune SCORE_THRESHOLD and the scoring prompt here without
touching agent.py or sources.py.

Flow:
  raw items (from sources.py)
    → score_items()         — Haiku scores each item 1-10
    → filter_by_score()     — drops anything below threshold
    → group_by_topic()      — clusters survivors into post-worthy topics
    → returns scored items ready for drafting
"""

import os
import json
import requests

# ── Tuning knobs ──────────────────────────────────────────────────────────────

SCORE_THRESHOLD = 6        # 1-10. Items below this are dropped. Raise to reduce noise.
MAX_ITEMS_TO_SCORE = 60    # Cap before scoring to control Haiku token spend
MAX_ITEMS_TO_DRAFT = 5     # Only draft posts for top N items after scoring

MODEL_GATE = "anthropic/claude-haiku-4-5"
GATE_MAX_TOKENS = 150      # Per scoring call — intentionally tiny

# ── Scoring prompt ────────────────────────────────────────────────────────────
# This is the main thing to tune. Change the criteria here as your brand evolves.

SCORING_SYSTEM_PROMPT = """You are a strict editorial filter for a thought leader's
social media presence.

The thought leader is Stenio: principal solutions architect, 20+ years infrastructure
and security, formerly Google/Amazon/HashiCorp. Now focused on enterprise AI/ML.
Manhattan-based. Practitioner, not pundit. Direct voice, no hype.

His audience: enterprise architects, CTOs, AI/ML engineers, startup founders.

Score each story on a scale of 1-10 based on:
- Relevance to AI/ML, infrastructure, enterprise tech, agentic systems, LLMs
- Whether a practitioner would have a genuine, non-obvious take on it
- Timeliness — breaking news scores higher than evergreen content
- Whether it's surprising, contrarian, or underreported

Score LOW (1-4) if:
- Generic AI hype with no substance
- Consumer tech unrelated to enterprise/infrastructure
- Politics, sports, entertainment
- Already saturated topic with nothing new to say
- Press releases disguised as news

Score HIGH (7-10) if:
- New model releases, API changes, pricing shifts from major AI labs
- Agentic AI patterns, failures, or real-world deployment lessons
- Infrastructure cost/performance data with real numbers
- Tool releases that change how practitioners work
- Contrarian takes backed by evidence
- Announcements from key figures (Andrej Karpathy, Boris Cherny, Sam Altman, etc.)

Respond ONLY with a JSON object. No explanation, no preamble.
Format: {"score": <int>, "reason": "<10 words max>"}"""


# ── Core functions ─────────────────────────────────────────────────────────────

def score_item(item: dict, openrouter_api_key: str) -> dict:
    """
    Score a single item using Haiku. Returns item with score and reason added.
    On any error, returns item with score=0 so it gets filtered out.
    """
    prompt = f"""Title: {item.get('title', '')}
Source: {item.get('source', '')}
Snippet: {item.get('snippet', '')[:300]}

Score this for Stenio's brand."""

    try:
        resp = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {openrouter_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": MODEL_GATE,
                "messages": [
                    {"role": "system", "content": SCORING_SYSTEM_PROMPT},
                    {"role": "user",   "content": prompt},
                ],
                "max_tokens": GATE_MAX_TOKENS,
                "temperature": 0.1,  # Low temp — we want consistent scoring
            },
            timeout=15,
        )
        resp.raise_for_status()
        raw = resp.json()["choices"][0]["message"]["content"].strip()

        # Strip markdown fences if model wraps in ```json
        raw = raw.replace("```json", "").replace("```", "").strip()
        parsed = json.loads(raw)

        return {
            **item,
            "gate_score":  int(parsed.get("score", 0)),
            "gate_reason": parsed.get("reason", ""),
        }

    except Exception as e:
        return {**item, "gate_score": 0, "gate_reason": f"error: {e}"}


def score_items(
    items: list[dict],
    openrouter_api_key: str,
    max_to_score: int = MAX_ITEMS_TO_SCORE,
) -> list[dict]:
    """
    Score up to max_to_score items. Pre-sorts by native HN score so we
    prioritize already-popular stories when we have to truncate.
    """
    # Sort: HN score descending (RSS/Tavily items have score=0, go last)
    sorted_items = sorted(items, key=lambda x: x.get("score", 0), reverse=True)
    candidates   = sorted_items[:max_to_score]

    print(f"  [gate] Scoring {len(candidates)} items (of {len(items)} total)...")

    scored = []
    for item in candidates:
        result = score_item(item, openrouter_api_key)
        scored.append(result)

    return scored


def filter_by_score(
    scored_items: list[dict],
    threshold: int = SCORE_THRESHOLD,
    max_results: int = MAX_ITEMS_TO_DRAFT,
) -> list[dict]:
    """
    Drop items below threshold. Return top max_results by gate_score.
    """
    passing = [i for i in scored_items if i.get("gate_score", 0) >= threshold]
    passing.sort(key=lambda x: x.get("gate_score", 0), reverse=True)
    top = passing[:max_results]

    print(f"  [gate] {len(passing)} passed threshold (≥{threshold}), "
          f"taking top {len(top)} for drafting\n")

    return top


def run_gate(
    items: list[dict],
    openrouter_api_key: str,
    threshold: int = SCORE_THRESHOLD,
    max_results: int = MAX_ITEMS_TO_DRAFT,
) -> list[dict]:
    """
    Main entry point. Call this from agent.py.
    Returns filtered, scored items ready for post drafting.
    """
    scored   = score_items(items, openrouter_api_key)
    filtered = filter_by_score(scored, threshold=threshold, max_results=max_results)
    return filtered


def explain_gate_decisions(scored_items: list[dict]) -> str:
    """
    Optional: returns a human-readable summary of what the gate kept/dropped.
    Useful for debugging or including in the email digest footer.
    """
    lines = []
    for item in sorted(scored_items, key=lambda x: x.get("gate_score", 0), reverse=True):
        score  = item.get("gate_score", 0)
        reason = item.get("gate_reason", "")
        title  = item.get("title", "")[:60]
        status = "✓" if score >= SCORE_THRESHOLD else "✗"
        lines.append(f"  {status} [{score}/10] {title} — {reason}")
    return "\n".join(lines)