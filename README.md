# Personal Brand Agent

Runs every morning. Fetches signals from Hacker News, RSS feeds, and optionally Tavily search. Scores items for relevance. Drafts LinkedIn + Twitter posts for the best ones. Emails you a digest. You reply to approve. That's it.

## Blog Post
[video]
https://compellingcloud.substack.com/p/ai-agent-for-social-media-thought

## Architecture

**V1 — Digest (always on)**
```
Cron (7am daily, GitHub Actions)
  → sources.py      — fetch Hacker News + RSS feeds + Tavily (optional)
  → quality_gate.py — score each item 1-10 with Haiku, drop below threshold
  → agent.py        — draft posts with Sonnet for top items
                    — store drafts in Cloudflare KV (keyed by run_id)
  → Resend          — email digest with reply-to: reply+{run_id}@hotbutter.co
```

**V2 — Approval loop** (requires Cloudflare + Twitter API setup)
```
You reply to digest: "TW 1" or "YES 2"
  → Cloudflare Email Worker (cloudflare/email_worker.js)
      — parses command + run_id, looks up draft from KV
      — calls GitHub repository_dispatch API
  → GitHub Actions (post.yml)
      → post.py — posts to Twitter/X via Tweepy
```

LLM routing via OpenRouter. Haiku for scoring, Sonnet for drafting. Estimated cost: ~$2–5/month at daily cadence.

## Setup

```bash
uv sync
cp env.example .env       # then edit with your keys
uv run python agent.py    # smoke test
```

**Keys (V1):**
- **OpenRouter** — openrouter.ai/keys
- **Resend** — resend.com/api-keys; `EMAIL_FROM` must be a verified sender domain
- **Tavily** *(optional)* — tavily.com (1K free searches/month)

**Additional keys (V2 — auto-posting):**
- **Cloudflare** — account ID + KV namespace ID + API token with KV write
- **Twitter/X** — API key + secret + access token + secret (developer.twitter.com)
- **GitHub PAT** — classic PAT with `repo` scope, set as a Cloudflare Worker secret

## Schedule

The included GitHub Action (`.github/workflows/brand-agent.yml`) runs daily. Add these repo secrets in **Settings → Secrets and variables → Actions**:
`OPENROUTER_API_KEY`, `RESEND_API_KEY`, `EMAIL_FROM`, `EMAIL_TO`, optionally `TAVILY_API_KEY`.

For V2 also: `REPLY_TO_DOMAIN`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_KV_NAMESPACE_ID`, `CLOUDFLARE_API_TOKEN`, `TWITTER_API_KEY`, `TWITTER_API_SECRET`, `TWITTER_ACCESS_TOKEN`, `TWITTER_ACCESS_TOKEN_SECRET`.

Alternatives: Railway (cron `0 12 * * *`) or local cron (`0 7 * * * cd /path && uv run python agent.py`).

## Customization

Personalization lives in two places:
- **`config.py`** — RSS feeds, Tavily watch topics
- **`prompts/`** — `drafting.txt` (voice) and `scoring.txt` (relevance criteria). Single source of truth — also read by the eval suite.

For Cloudflare Worker config (GitHub repo, etc.), edit `cloudflare/wrangler.toml`. Token caps in `agent.py` (`DRAFT_MAX_TOKENS`) and `quality_gate.py` (`GATE_MAX_TOKENS`). Set a monthly spend cap in OpenRouter too — $10/month is generous.

## Approving posts

Reply to the digest with one of: `YES 1` (LinkedIn + Twitter for item 1), `TW 1` (Twitter only), `LI 1` (LinkedIn only), `SKIP 1` (discard). The email footer shows the quality-gate log — what was considered and why.

**V2 Cloudflare Email Worker setup:**
1. Create a KV namespace in Cloudflare → copy the ID into `cloudflare/wrangler.toml`.
2. From `cloudflare/`: `npm install && npx wrangler deploy`.
3. `npx wrangler secret put GITHUB_DISPATCH_TOKEN` — use a **classic** GitHub PAT with `repo` scope (fine-grained PATs need `contents:write` for repository_dispatch, which is unintuitive).
4. Cloudflare Email Routing → add a **catch-all** rule pointing at the worker.
5. Add V2 secrets to the GitHub repo (see Schedule above).
6. Twitter app: set **Read and Write** permissions in developer.twitter.com → App Settings BEFORE generating Access Token + Secret — tokens bake in the permission level at generation time.

Twitter posts live; LinkedIn auto-posting logs the draft until LinkedIn OAuth is configured.

## Tests and evals

```bash
uv run pytest tests/ -v                                                                # deterministic code (fetch, filter, format)
npx promptfoo@latest eval --config evals/scoring_eval.yaml  --env-file .env --no-share
npx promptfoo@latest eval --config evals/drafting_eval.yaml --env-file .env --no-share
```

Pytest covers the deterministic code paths. The promptfoo eval suite covers the two LLM calls (quality-gate scoring, post drafting) — see [evals/README.md](evals/README.md) for prompt versioning, A/B comparison, and the synthetic test generator. CI runs both on push/PR.

## What this demonstrates

- **LLM routing** — Haiku for bulk scoring, Sonnet for final drafts
- **Quality gate** — structured scoring before spending tokens on drafting
- **Multi-source signals** — HN trending, RSS subscriptions, keyword search
- **Human-in-loop** — approval step before anything posts
- **Cost discipline** — hard token caps, cheap model for volume work
