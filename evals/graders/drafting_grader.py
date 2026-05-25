"""
drafting_grader.py — Rich LLM-as-judge for the drafting eval.

Mirrors the notebook pattern from 001_prompt_evals_fns.ipynb:
  grade_by_model() returns {strengths, weaknesses, reasoning, score}
  instead of a plain pass/fail.

This gives you actionable feedback when a prompt version fails:
  "weakness: hook opens with a statistic instead of a claim"
is far more useful than "FAIL: voice check did not pass."

Used in drafting_eval.yaml as:
  - type: python
    value: file://evals/graders/drafting_grader.py

promptfoo calls get_assert(output, context) and expects:
  {"pass": bool, "score": float 0-1, "reason": str}

We embed the full structured response in "reason" so it surfaces
in the promptfoo HTML report and --output JSON.

Requirements:
  pip install anthropic
  OPENROUTER_API_KEY must be set (same key the evals use)
"""

import json
import os

import requests

GRADER_MODEL = "anthropic/claude-haiku-4-5"
OPENROUTER_BASE = "https://openrouter.ai/api/v1"

GRADER_SYSTEM = """\
You are reviewing drafts for Stenio, a Manhattan-based principal solutions
architect (Google, Amazon, HashiCorp, Temporal background, now in enterprise
AI/ML). His editorial taste:

  - Clear analytical decomposition over performative insight. He breaks a
    story into its parts ("X is the headline; Y is the strategy") rather
    than positioning himself as the one who sees what others miss.
  - Plainspoken and opinionated. Calm tone, no snark, no condescension.
  - Substance over personality. The post should explain the story, not the
    author's superior insight.

Phrases that are red flags (they signal insecurity and performative cleverness,
not expertise): "what actually matters", "the real story is", "what most
people miss", "what nobody is writing about", "more than most people realize".

Evaluate the draft against the task context and grading criteria provided.

Output ONLY a JSON object with these fields, in this order:
  "strengths"  — array of 1-3 specific things the post does well
  "weaknesses" — array of 1-3 specific areas for improvement (or empty array if none)
  "reasoning"  — one concise sentence summarising your overall judgment
  "score"      — integer 1-10 (10 = publish-ready, 1 = needs complete rewrite)
  "pass"       — boolean: true if score >= 7 and no critical weaknesses

No preamble, no markdown fences.
"""


def _call_grader(prompt: str) -> dict:
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY not set")

    resp = requests.post(
        f"{OPENROUTER_BASE}/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": GRADER_MODEL,
            "messages": [
                {"role": "system", "content": GRADER_SYSTEM},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": 400,
            "temperature": 0.1,   # Low temp — we want consistent grading
        },
        timeout=20,
    )
    resp.raise_for_status()
    raw = resp.json()["choices"][0]["message"]["content"].strip()
    raw = raw.replace("```json", "").replace("```", "").strip()
    return json.loads(raw)


def get_assert(output: str, context) -> dict:
    """
    promptfoo entry point. Called once per (prompt version × test case).

    context.vars contains the test variables (title, url, gate_reason, etc.)
    context.test contains the test definition (description, assert list, etc.)
    """
    vars_ = getattr(context, "vars", {}) or {}

    title      = vars_.get("title", "(unknown story)")
    gate_reason = vars_.get("gate_reason", "")

    eval_prompt = f"""
Story title: {title}
Why it was selected: {gate_reason}

Draft to evaluate:
<draft>
{output}
</draft>

Evaluate this draft on:
1. Voice — plainspoken, calm, opinionated without being performative. NOT snarky,
   NOT positioning the author as having insight others lack.
2. Hook — does the LinkedIn opening line make a specific claim about THIS story,
   not a vague observation about AI in general?
3. Decomposition — does the post break the story into its parts (headline vs
   substance, what changed vs what's signal)? Clean analysis beats hot takes.
4. Second-order substance — does the post explain what changes downstream as a
   consequence, not just what happened?
5. Tweet — is it a clean take on THIS story, not a press-release summary?
6. Format — LinkedIn 150-250 words, tweet ≤280 chars total, no banned phrases.

Treat snarky framings like "the real story is...", "what most people miss",
"more than most people realize" as critical weaknesses — they signal
insecurity, not expertise.

Be specific. If a weakness exists, quote the offending phrase.
"""

    try:
        result = _call_grader(eval_prompt)

        score_raw = result.get("score", 5)
        score_norm = max(0.0, min(1.0, score_raw / 10.0))
        passed = result.get("pass", score_raw >= 7)

        # Build a human-readable reason that surfaces in the promptfoo report
        strengths  = result.get("strengths", [])
        weaknesses = result.get("weaknesses", [])
        reasoning  = result.get("reasoning", "")

        reason_parts = [f"Score: {score_raw}/10 — {reasoning}"]
        if strengths:
            reason_parts.append("✓ " + " | ".join(strengths))
        if weaknesses:
            reason_parts.append("✗ " + " | ".join(weaknesses))

        return {
            "pass":   passed,
            "score":  score_norm,
            "reason": "\n".join(reason_parts),
        }

    except Exception as e:
        # Fail the assertion but don't crash the entire eval run
        return {
            "pass":   False,
            "score":  0.0,
            "reason": f"Grader error: {e}",
        }
