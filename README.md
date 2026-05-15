# Personal Brand Agent

Runs every morning. Fetches signals from Hacker News, RSS feeds, and optionally Tavily search.
Scores items for relevance. Drafts LinkedIn + Twitter posts for the best ones.
Emails you a digest. You reply to approve. That's it.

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

**V2 — Approval loop (requires Cloudflare + Twitter API setup)**
```
You reply to digest: "TW 1" or "YES 2"
  → Cloudflare Email Worker (cloudflare/email_worker.js)
      — parses command + run_id from reply address
      — looks up draft from KV
      — calls GitHub repository_dispatch API
  → GitHub Actions (post.yml)
      → post.py — posts to Twitter/X via Tweepy
```

LLM routing via OpenRouter. Haiku for scoring (fast, cheap). Sonnet for drafting (better quality).
Estimated cost: ~$2–5/month at daily cadence.

## Setup

### 1. Install dependencies
```bash
uv sync
```

### 2. Configure environment
```bash
cp env.example .env
# Edit .env with your keys
```

**Keys you need (V1):**
- **OpenRouter** — openrouter.ai/keys
- **Resend** — resend.com/api-keys. `EMAIL_FROM` must be a verified sender domain in your Resend account.
- **Tavily** *(optional)* — tavily.com (free tier: 1,000 searches/month). Hacker News + RSS work without it.

**Additional keys for V2 (auto-posting):**
- **Cloudflare** — account ID + a KV namespace ID + an API token with KV write permission
- **Twitter/X** — API key + secret + access token + secret from developer.twitter.com
- **GitHub PAT** — classic personal access token with `repo` scope only, set as a Cloudflare Worker secret

### 3. Run manually to test
```bash
uv run python agent.py
```

### 4. Schedule it (pick one)

**Option A — GitHub Actions (free, already included)**

The workflow is in `.github/workflows/brand-agent.yml`. Add these secrets in repo **Settings → Secrets and variables → Actions → Repository secrets**:
`OPENROUTER_API_KEY`, `RESEND_API_KEY`, `EMAIL_FROM`, `EMAIL_TO`, and optionally `TAVILY_API_KEY`.

For V2 also add: `REPLY_TO_DOMAIN`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_KV_NAMESPACE_ID`, `CLOUDFLARE_API_TOKEN`, `TWITTER_API_KEY`, `TWITTER_API_SECRET`, `TWITTER_ACCESS_TOKEN`, `TWITTER_ACCESS_TOKEN_SECRET`.

**Option B — Railway (free tier)**
1. Push to GitHub, connect repo at railway.app
2. Add env vars in Railway dashboard
3. Set cron: `0 12 * * *` (noon UTC = 7am EST)

**Option C — Mac/Linux cron**
```bash
crontab -e
# Add:
0 7 * * * cd /path/to/brand-agent && uv run python agent.py
```

## Customization

Everything you need to personalize lives in one file: **`config.py`**.

- **`BRAND_VOICE`** — describe yourself, your audience, your tone. This is the system prompt used when drafting posts.
- **`SCORING_CRITERIA`** — define what counts as relevant content. Tune this as your brand evolves.
- **`RSS_FEEDS`** — add or remove feeds as `(name, url)` tuples.
- **`WATCH_TOPICS`** — keyword topics for Tavily search. Only used if `TAVILY_API_KEY` is set.

For Cloudflare Worker config (GitHub repo name etc.), edit `cloudflare/wrangler.toml`.

**Budget** — adjust `DRAFT_MAX_TOKENS` in `agent.py` and `GATE_MAX_TOKENS` in `quality_gate.py`.
Also set a monthly spend cap in your OpenRouter dashboard ($10/month is generous for this workload).

## Approving posts

Reply to the digest email:
- `YES 1` — post both LinkedIn and Twitter for item 1
- `TW 1` — Twitter only
- `LI 1` — LinkedIn only
- `SKIP 1` — discard

The email footer shows the quality gate log — what was considered and why it was kept or dropped.

**V2 setup — Cloudflare Email Worker:**
1. Create a KV namespace in Cloudflare dashboard → copy the namespace ID (from the dashboard URL) into `wrangler.toml`
2. From the `cloudflare/` directory: `npm install && npx wrangler deploy`
3. Set the Worker secret: `npx wrangler secret put GITHUB_DISPATCH_TOKEN`
   - Use a **classic GitHub PAT** with `repo` scope (not fine-grained — fine-grained PATs need `contents:write` for repository_dispatch which is unintuitive)
4. In Cloudflare Email Routing: add a **catch-all** rule → send to Worker `ai-branding-agent-email`
   - Specific address rules take priority, so a rule for `stenio@hotbutter.co` → Gmail coexists fine
5. Add V2 secrets to GitHub repo (see Setup above)
6. Twitter app must have **Read and Write** permissions. Set this in developer.twitter.com → App Settings → User authentication settings before generating Access Token + Secret — tokens bake in the permission level at generation time.

Twitter posts live — LinkedIn auto-posting logs the draft until LinkedIn API OAuth is configured.

## Running tests

```bash
uv run pytest tests/ -v
```

## What this demonstrates

- **LLM routing** — Haiku for bulk scoring, Sonnet for final drafts
- **Quality gate** — structured scoring before spending tokens on drafting
- **Multi-source signals** — HN trending, RSS subscriptions, keyword search in one pipeline
- **Human-in-loop** — approval step before anything is posted
- **Cost discipline** — hard token caps, cheap model for volume work, no unnecessary API calls
