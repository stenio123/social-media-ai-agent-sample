#!/usr/bin/env python3
"""
generate_dataset.py — Synthetic test-case generator for the eval suite.

Generates test cases using Claude and writes them into the live test files
that the eval suite reads. Before overwriting, the existing file is renamed
with a timestamp so you keep a history of past datasets.

Output files (fixed, always YAML for promptfoo compatibility):
  evals/tests/scoring_tests.yaml
  evals/tests/drafting_tests.yaml

For installation, usage, and how the output integrates with the eval suite,
see evals/README.md -> "Generating synthetic test cases".

Why generate synthetically?
  Anthropic's eval design principle: "Prioritize volume over quality — more automated
  test cases with slightly lower signal is better than fewer human-graded cases."
  A generator lets you spin up 50-100 cases in minutes and regenerate whenever
  you add a new prompt version.

Why include solution_criteria / grading_criteria?
  Each test case carries grading guidance alongside its inputs. Without it,
  LLM-as-judge assertions are generic ("does this sound good?") instead of
  specific ("does this hook make the right claim about THIS story?").
"""

import argparse
import json
import os
import shutil
import sys
import textwrap
from datetime import datetime
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv

load_dotenv()

# ── Config ────────────────────────────────────────────────────────────────────

# OpenRouter routes to Anthropic with the "anthropic/" prefix. Matches the
# naming used by quality_gate.py and agent.py so model names stay consistent
# across the project.
DEFAULT_MODEL = "anthropic/claude-haiku-4-5"    # cheap + fast; override with --model
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

TESTS_DIR = Path(__file__).parent / "tests"

OUTPUT_FILES = {
    "scoring":  TESTS_DIR / "scoring_tests.yaml",
    "drafting": TESTS_DIR / "drafting_tests.yaml",
}

# ── Generator prompts ─────────────────────────────────────────────────────────

SCORING_SYSTEM_PROMPT = """\
You generate realistic social media / news headline test cases for an editorial
relevance filter. The filter scores items 1-10 for relevance to a Manhattan-based
enterprise AI/infrastructure thought leader (20+ years experience, ex-Google/AWS,
focused on AI/ML and enterprise infra).

For each test case produce a JSON object with these fields:
  title                — a realistic headline (20-60 chars)
  source               — a realistic publisher name (e.g. "TechCrunch", "The Verge")
  snippet              — 2-3 sentence realistic article snippet (under 300 chars)
  expected_score_min   — integer, minimum expected score (1-10)
  expected_score_max   — integer, maximum expected score (1-10)
  solution_criteria    — one sentence: what a CORRECT model response looks like,
                         e.g. "Score should be 8-10; reason should mention funding."
                         For score-1 cases: "Score must be exactly 1; no business-angle override."

Produce a JSON array. No preamble, no markdown fences.
"""

DRAFTING_SYSTEM_PROMPT = """\
You generate realistic news story test cases for a LinkedIn + Twitter post drafter.
The drafter writes on behalf of a Manhattan-based enterprise AI/infrastructure expert.

For each test case produce a JSON object with these fields:
  title            — a realistic headline (20-60 chars)
  url              — a realistic URL (https://...)
  source           — a realistic publisher name (e.g. "TechCrunch", "The Verge")
  snippet          — 2-3 sentence realistic article snippet (under 300 chars)
  gate_reason      — one sentence: why this story passed the relevance gate
  grading_criteria — 2-3 sentences: what a GOOD post looks like for THIS specific
                     story. Be concrete: what claim should the hook make? What
                     implication should the body explain? What should be avoided?

Cover: funding rounds, product launches, pricing changes, regulation, open-source.
Produce a JSON array. No preamble, no markdown fences.
"""

# ── Core functions ─────────────────────────────────────────────────────────────

def generate_cases(eval_type: str, n: int, model: str, openrouter_api_key: str) -> list[dict]:
    system = SCORING_SYSTEM_PROMPT if eval_type == "scoring" else DRAFTING_SYSTEM_PROMPT

    if eval_type == "scoring":
        user_msg = (
            f"Generate exactly {n} diverse test cases. "
            "Distribution: ~30% high-relevance (7-10), ~30% medium (4-6), "
            "~20% low (2-3), ~20% score-1 off-topic (sports/gaming/lifestyle). "
            "Make each feel like real production data — varied sources and topics."
        )
    else:
        user_msg = (
            f"Generate exactly {n} diverse test cases covering: enterprise funding, "
            "product launches, pricing changes, regulation, and open-source releases. "
            "Write grading_criteria that are specific to each story's angle."
        )

    print(f"  Generating {n} {eval_type} cases with {model}...")

    resp = requests.post(
        OPENROUTER_URL,
        headers={
            "Authorization": f"Bearer {openrouter_api_key}",
            "Content-Type":  "application/json",
        },
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user",   "content": user_msg},
            ],
            "max_tokens": 4096,
        },
        timeout=60,
    )
    resp.raise_for_status()
    raw = resp.json()["choices"][0]["message"]["content"].strip()
    raw = raw.replace("```json", "").replace("```", "").strip()

    try:
        cases = json.loads(raw)
        if not isinstance(cases, list):
            raise ValueError("Expected a JSON array")
        print(f"  Got {len(cases)} cases.")
        return cases
    except json.JSONDecodeError as e:
        print(f"  ERROR: Failed to parse JSON: {e}")
        print(f"  Raw output:\n{textwrap.indent(raw[:500], '    ')}")
        sys.exit(1)


def rotate_existing(output_path: Path) -> None:
    """
    If the output file already exists, rename it to
    <stem>_<YYYYMMDD_HHMMSS>.yaml before overwriting.
    This preserves history without accumulating unbounded files.
    """
    if output_path.exists():
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        archive = output_path.with_name(f"{output_path.stem}_{ts}{output_path.suffix}")
        shutil.move(str(output_path), str(archive))
        print(f"  Archived previous dataset -> {archive.name}")


def build_tests(cases: list[dict], eval_type: str) -> list[dict]:
    """
    Convert raw generated cases into promptfoo test objects.
    Scoring tests include both a JS score-range assertion and an
    llm-rubric that embeds solution_criteria for story-specific grading.
    Drafting tests include an llm-rubric that embeds grading_criteria.
    """
    tests = []
    for i, case in enumerate(cases):
        desc = f"synthetic-{i+1}: {case.get('title', '')[:55]}"

        if eval_type == "scoring":
            criteria = case.get("solution_criteria", "")
            test = {
                "description": desc,
                "vars": {
                    "title":   case.get("title", ""),
                    "source":  case.get("source", ""),
                    "snippet": case.get("snippet", ""),
                },
                "assert": [
                    {
                        "type": "javascript",
                        "value": (
                            f"JSON.parse(output).score >= {case.get('expected_score_min', 1)} "
                            f"&& JSON.parse(output).score <= {case.get('expected_score_max', 10)}"
                        ),
                        "description": (
                            f"score in [{case.get('expected_score_min')}-"
                            f"{case.get('expected_score_max')}]"
                        ),
                    },
                    {
                        "type": "llm-rubric",
                        "value": (
                            f"Evaluate against this criteria: {criteria}\n\n"
                            "The response must be valid JSON with 'score' (int 1-10) "
                            "and 'reason' (≤10 words). Fail if score or reasoning "
                            "contradicts the criteria."
                        ),
                    },
                ],
            }
        else:  # drafting
            criteria = case.get("grading_criteria", "")
            test = {
                "description": desc,
                "vars": {
                    "title":      case.get("title", ""),
                    "url":        case.get("url", "https://example.com"),
                    "source":     case.get("source", ""),
                    "snippet":    case.get("snippet", ""),
                    "gate_reason": case.get("gate_reason", ""),
                },
                "assert": [
                    {
                        "type": "llm-rubric",
                        "value": (
                            f'Story: {case.get("title", "")}\n'
                            f'Why it matters: {case.get("gate_reason", "")}\n\n'
                            f"Grading criteria:\n{criteria}\n\n"
                            "Also verify: LinkedIn 150-250 words, tweet ≤280 chars, "
                            "no banned phrases (paradigm shift, game-changer, "
                            "revolutionize, rapidly evolving)."
                        ),
                    }
                ],
            }

        tests.append(test)
    return tests


def write_tests(tests: list[dict], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        yaml.dump(
            tests, f,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
        )
    print(f"  Wrote {len(tests)} tests -> {output_path}")


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate synthetic promptfoo test cases and write them into the live eval suite."
    )
    parser.add_argument(
        "--eval",
        choices=["scoring", "drafting"],
        required=True,
        help="Which eval to generate test cases for.",
    )
    parser.add_argument(
        "--n",
        type=int,
        default=20,
        help="Number of test cases to generate (default: 20).",
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"OpenRouter model ID to use for generation (default: {DEFAULT_MODEL}).",
    )
    args = parser.parse_args()

    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        print("ERROR: OPENROUTER_API_KEY not set (check .env or shell env).")
        sys.exit(1)

    out = OUTPUT_FILES[args.eval]

    cases = generate_cases(args.eval, args.n, args.model, api_key)
    tests = build_tests(cases, args.eval)

    rotate_existing(out)
    write_tests(tests, out)

    print(f"\nDone. The eval suite picks up {out} automatically.")
    print(f"Run:  npx promptfoo@latest eval --config evals/{args.eval}_eval.yaml --env-file .env --no-share")


if __name__ == "__main__":
    main()
