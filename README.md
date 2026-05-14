# Personal Brand Agent

Runs every morning. Researches your topics, drafts LinkedIn + Twitter posts,
emails you a digest. You reply to approve. That's it.

## Architecture

```
Cron (7am daily)
  → agent.py
    → Tavily search (per topic)
    → Haiku (summarize research)      ← cheap, fast
    → Sonnet (draft posts)            ← better quality for content
  → Gmail SMTP (digest email to you)
```

LLM routing via OpenRouter with hard `max_tokens` caps per call.
Estimated cost: ~$2–5/month at daily cadence, 5 topics.

## Setup

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure environment
```bash
cp .env.example .env
# Edit .env with your keys
```

**Keys you need:**
- **OpenRouter** — openrouter.ai/keys (use your existing credits)
- **Tavily** — tavily.com (free tier: 1,000 searches/month, enough for ~6 topics/day)
- **Gmail App Password** — myaccount.google.com/apppasswords

### 3. Run manually to test
```bash
python agent.py
```

### 4. Schedule it (pick one)

**Option A — Railway (recommended, free tier)**
1. Push to GitHub
2. Connect repo at railway.app
3. Add env vars in Railway dashboard
4. Set cron: `0 7 * * *` (7am UTC daily)

**Option B — Mac/Linux cron (runs only when laptop is on)**
```bash
crontab -e
# Add:
0 7 * * * cd /path/to/brand-agent && python agent.py
```

**Option C — GitHub Actions (completely free)**
Create `.github/workflows/brand-agent.yml`:
```yaml
name: Brand Agent
on:
  schedule:
    - cron: '0 12 * * *'  # 7am EST = noon UTC
jobs:
  run:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - uses: actions/setup-python@v4
        with: { python-version: '3.11' }
      - run: pip install -r requirements.txt
      - run: python agent.py
        env:
          OPENROUTER_API_KEY: ${{ secrets.OPENROUTER_API_KEY }}
          TAVILY_API_KEY: ${{ secrets.TAVILY_API_KEY }}
          EMAIL_FROM: ${{ secrets.EMAIL_FROM }}
          EMAIL_TO: ${{ secrets.EMAIL_TO }}
          EMAIL_PASS: ${{ secrets.EMAIL_PASS }}
```
Add secrets in GitHub repo Settings → Secrets.

## Customizing topics

Edit `WATCH_TOPICS` in `agent.py`:
```python
WATCH_TOPICS = [
    "AI agents enterprise adoption",
    "LLM infrastructure cost optimization",
    "agentic AI production failures lessons",
    "Claude Anthropic new features",
    "AI solutions architecture patterns",
]
```

More topics = slightly more cost. 5–8 is the sweet spot.

## Budget controls

Two levers in `agent.py`:

```python
SUMMARIZE_MAX_TOKENS = 400   # Haiku calls — research summaries
DRAFT_MAX_TOKENS     = 600   # Sonnet calls — post drafts
```

Also set a **monthly spend cap** in your OpenRouter dashboard at openrouter.ai/settings.
$10/month is generous for this workload.

## Approving posts

Reply to the digest email:
- `YES 1` — approve both LinkedIn and Twitter for topic 1
- `LI 1` — LinkedIn only
- `TW 1` — Twitter only  
- `SKIP 1` — discard

**Note:** Auto-posting (v2) requires LinkedIn API access (apply at linkedin.com/developers)
and Twitter API v2 (developer.twitter.com). For now, copy-paste from the email.

## Interview talking points

This system demonstrates:
- **LLM routing** — different models for different subtask cost/quality profiles
- **Agentic workflow** — research → summarize → draft → human-in-loop approval
- **Cost optimization** — hard token caps, cheap model for bulk work, better model for output
- **Practical architecture** — no over-engineering, runs on free infra, real-world use case
