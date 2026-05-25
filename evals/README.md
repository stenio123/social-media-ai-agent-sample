# Evals

Prompt-quality tests for the two LLM calls in this agent: the quality-gate scorer and the post drafter. Catches regressions when you tweak a prompt; supports A/B comparison before promotion.

## What's tested (and what's not)

| Component | Production location | Covered here? |
|---|---|---|
| **Quality gate** — Haiku scores items 1–10 | `quality_gate.py` → `score_item()` | ✅ `scoring_eval.yaml` |
| **Drafting** — Sonnet writes LinkedIn + Twitter | `agent.py` → `draft_posts()` | ✅ `drafting_eval.yaml` |
| HN/RSS/Tavily fetch, filter, ranking | `sources.py`, `quality_gate.py` | ❌ Deterministic → `tests/*.py` |
| Email build, Cloudflare worker, Twitter post | `agent.py`, `cloudflare/`, `.github/` | ❌ Plumbing — manually verified |

The evals deliberately stop at the LLM calls. Anything deterministic belongs in `tests/` as pytest.

## Prompt versioning — single source of truth

Each prompt's system content lives in **one** plain-text file under `prompts/`. **Naming convention: the live/current prompt has no suffix; archived versions get `_v1`, `_v2`, …**

```
prompts/
  scoring.txt        # CURRENT — read by config.py + eval suite
  scoring_v1.txt     # archived prior version (rollback / A/B)
  drafting.txt       # CURRENT
  drafting_v1.txt    # archived
evals/prompts/
  scoring.yaml       # chat-message wrapper: {% include 'prompts/scoring.txt' %}
  drafting.yaml      # same pattern
```

`config.py` reads the unsuffixed `.txt` files; eval YAML wrappers `{% include %}` the same files via Nunjucks. No copy/paste, no drift.

**Default behavior:** each `*_eval.yaml` references exactly one wrapper. To A/B against an archived version, see the next section — intentionally a manual edit so we don't burn tokens on archives in CI.

**Roll a new prompt version:** `mv prompts/scoring.txt prompts/scoring_v<N>.txt`, then write the new version to `prompts/scoring.txt`. `config.py` already points there; production and eval both pick it up automatically.

> Path gotcha: `{% include %}` resolves relative to your cwd when invoking promptfoo, not relative to the YAML file. Always run from the repo root.

## A/B comparing prompt versions

Promptfoo's native pattern: list multiple prompts in `prompts:`, the HTML report shows side-by-side columns per test. To compare current `scoring.txt` against archived `scoring_v1.txt`:

1. Create `evals/prompts/scoring_v1.yaml` that includes `prompts/scoring_v1.txt` (copy `scoring.yaml` and swap the include path — nothing else).
2. Edit `evals/scoring_eval.yaml`:
   ```yaml
   prompts:
     - file://prompts/scoring.yaml      # current
     - file://prompts/scoring_v1.yaml   # archived
   ```
3. Run normally. `npx promptfoo view` shows each test in two columns with aggregate pass rates at the top.
4. When done, revert the `prompts:` list and delete the temp wrapper.

## Handling non-determinism

LLM output varies between runs, especially at higher temperatures (drafting runs at `0.7`; scoring at `0.1`). Use `--repeat N` to surface variance:

```bash
npx promptfoo@latest eval --config evals/drafting_eval.yaml --env-file .env --no-share --repeat 5
```

Pass rate per assertion across repeats shows in the report. 5/5 → stable; 3/5 → flaky on this case.

In CI, the workflow's `workflow_dispatch` button accepts a `repeat` input. Daily/PR runs default to `1`; bump to `5` when verifying a prompt before promotion.

## Run history

| Layer | What | When you'd use it |
|---|---|---|
| `npx promptfoo view` | Local HTML report for the latest run (`~/.promptfoo/` cache) | Ad-hoc dev inspection |
| CI artifacts | `evals/runs/*.{json,html}` uploaded to GitHub Actions (90-day retention) | Longitudinal trail across PRs |
| `--share` | Posts to `promptfoo.app` as a private link | Sharing reviews; off by default in this repo |

There's no built-in "compare two run JSONs and tell me if v2 improved" tool — promptfoo's answer is the side-by-side A/B in a single run. For longitudinal comparison, dig through the CI artifacts.

## Assertion hierarchy

Two tiers, code first by design (not by runtime — promptfoo runs every assertion regardless of order):

| Tier | What | Cost | Where |
|---|---|---|---|
| **Code** | `contains` / `not-contains-any` / regex / JSON schema / word counts / score-range JS | ~free | `defaultTest.assert`, plus per-test thresholds |
| **LLM-as-judge** | `type: llm-rubric` graded by Haiku, plus a richer Python grader | $$ per call | `defaultTest.assert` — every test gets it |
| **Human** | Eyeball failures in `npx promptfoo view` | your time | Not automated |

Why design cheap-first:
- **Debugging speed** — cheap failures render first; fix shape, then judge content.
- **Suite economics** — every code check is one fewer LLM call your suite needs forever.
- **Triage signal** — code-only fails → format bug; code-passes-judge-fails → quality bug.

If avoiding LLM-judge cost on tests that already failed cheap checks really matters, other frameworks (Braintrust's `Eval()` with conditional scorers) implement true fail-fast. Promptfoo doesn't.

## Running

From the repo root:

```bash
npx promptfoo@latest eval --config evals/scoring_eval.yaml  --env-file .env --no-share
npx promptfoo@latest eval --config evals/drafting_eval.yaml --env-file .env --no-share
npx promptfoo@latest view   # open the latest HTML report
```

Requires `OPENROUTER_API_KEY` in `.env`.

Optional flags:
- `--repeat N` — multiple runs per test (see Handling non-determinism)
- Multiple wrappers in `prompts:` — A/B versions (see A/B comparing)
- Drop `--no-share` — upload to `promptfoo.app`

## Adding a test

Most assertions live in `defaultTest.assert`, so typically you just add `vars` and any per-test thresholds:

```yaml
- description: "what this test is checking"
  vars:
    title: "..."
    source: "..."
    snippet: "..."
    # for drafting: also url, gate_reason
  assert:
    - type: javascript
      value: "JSON.parse(output).score >= 7"
      description: "passes the gate threshold"
```

Add a test the moment a real production output surprises you — that failure mode is the one you want a gate around before changing the prompt next time.

## Generating synthetic test cases

`generate_dataset.py` produces realistic test cases with Claude (via OpenRouter, same key as the agent) and writes them to `evals/tests/{scoring,drafting}_tests.yaml`, which the eval configs pick up automatically. Existing files are timestamped and archived before being overwritten.

Only Python in `evals/`. Uses `requests` + `python-dotenv` (already main deps) plus `pyyaml` (opt-in group in root `pyproject.toml`).

```bash
uv sync --group evals
uv run python evals/generate_dataset.py --eval scoring  --n 20
uv run python evals/generate_dataset.py --eval drafting --n 10

# Stronger model for higher-quality synthetic data:
uv run python evals/generate_dataset.py --eval scoring --n 50 --model anthropic/claude-sonnet-4-6
```

Each generated case carries a `solution_criteria` (scoring) or `grading_criteria` (drafting) field. The LLM judge uses these for per-case grading rather than generic "does it look good." Aligned with Anthropic's principle: *"more automated cases with slightly lower signal beats fewer hand-graded cases."*
