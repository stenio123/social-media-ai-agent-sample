"""
config.py — Everything you need to customize for your own brand agent.

Edit this file to:
  - Add/remove RSS feeds
  - Set Tavily keyword topics

To change the brand voice or scoring criteria, edit the text files in prompts/.
Those same files are loaded by the eval suite — single source of truth.

For Cloudflare Worker config (GitHub repo name etc.), edit cloudflare/wrangler.toml.
For API keys and email addresses, edit .env (see env.example).
"""

from pathlib import Path

_PROMPTS_DIR = Path(__file__).parent / "prompts"


# ── Prompts (shared with eval suite via evals/prompts/*.yaml) ─────────────────
# Naming convention: the live/current prompt has NO suffix. To roll a new
# version, archive the current to prompts/<name>_v<N>.txt and edit
# prompts/<name>.txt in place. See evals/README.md for the A/B workflow.

BRAND_VOICE      = (_PROMPTS_DIR / "drafting.txt").read_text(encoding="utf-8")
SCORING_CRITERIA = (_PROMPTS_DIR / "scoring.txt").read_text(encoding="utf-8")


# ── RSS feeds ─────────────────────────────────────────────────────────────────
# List of (display_name, feed_url) tuples. Add or remove freely.

RSS_FEEDS = [
    ("Anthropic Blog",              "https://www.anthropic.com/rss.xml"),
    ("Simon Willison",              "https://simonwillison.net/atom/everything/"),
    ("The Batch (DeepLearning.AI)", "https://www.deeplearning.ai/the-batch/feed/"),
    ("Cloudflare Blog",             "https://blog.cloudflare.com/rss/"),
    ("Temporal Blog",               "https://temporal.io/blog/feed.xml"),
    ("VentureBeat AI",              "https://venturebeat.com/category/ai/feed/"),
    ("Import AI (Jack Clark)",      "https://importai.substack.com/feed"),
]


# ── Tavily keyword topics ─────────────────────────────────────────────────────
# Only used if TAVILY_API_KEY is set. Keep this list short — each topic
# costs API credits and overlaps with HN/RSS for broad terms.

WATCH_TOPICS = [
    "agentic AI enterprise production",
    "LLM infrastructure cost optimization",
    "Claude Anthropic announcements",
    "Temporal workflow orchestration durable execution",
]
