"""
sources.py — Signal fetchers for the brand agent.

Each source returns a list of dicts with consistent shape:
  {
    "title":   str,
    "url":     str,
    "snippet": str,
    "source":  str,   # "hackernews" | "rss" | "tavily"
    "score":   int,   # source-native score (HN points, 0 for others)
  }

Add new sources here. agent.py and quality_gate.py don't care where
content came from — they only see the standard dict shape above.
"""

import requests
import feedparser
from datetime import datetime, timezone
from typing import Optional

# ── Hacker News ───────────────────────────────────────────────────────────────
# Free, no API key. Surfaces breaking tech news within hours.

HN_TOP_URL  = "https://hacker-news.firebaseio.com/v0/topstories.json"
HN_NEW_URL  = "https://hacker-news.firebaseio.com/v0/newstories.json"
HN_ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{id}.json"

def fetch_hackernews(
    max_stories: int = 30,
    min_score: int = 50,
    include_new: bool = True,
) -> list[dict]:
    """
    Pull top (and optionally new) HN stories.
    max_stories: how many story IDs to scan (more = slower but more coverage)
    min_score:   filter out low-engagement stories (set to 0 to get everything)
    include_new: also scan /newstories to catch breaking announcements early
    """
    results = []

    # Fetch top story IDs
    ids = _hn_ids(HN_TOP_URL, max_stories)

    # Optionally also pull from /new to catch things before they climb
    if include_new:
        new_ids = _hn_ids(HN_NEW_URL, max_stories // 2)
        ids = list(dict.fromkeys(ids + new_ids))  # dedupe, preserve order

    for story_id in ids:
        try:
            item = requests.get(
                HN_ITEM_URL.format(id=story_id), timeout=5
            ).json()

            if not item or item.get("type") != "story":
                continue
            if item.get("score", 0) < min_score and include_new is False:
                continue

            title   = item.get("title", "").strip()
            url     = item.get("url", f"https://news.ycombinator.com/item?id={story_id}")
            snippet = item.get("text", "")[:400] if item.get("text") else ""

            if not title:
                continue

            results.append({
                "title":   title,
                "url":     url,
                "snippet": snippet,
                "source":  "hackernews",
                "score":   item.get("score", 0),
            })

        except Exception:
            continue

    return results


def _hn_ids(url: str, limit: int) -> list[int]:
    try:
        return requests.get(url, timeout=5).json()[:limit]
    except Exception:
        return []


# ── RSS Feeds ─────────────────────────────────────────────────────────────────
# Free, no API key. Add/remove feeds freely.

RSS_FEEDS = [
    # Anthropic
    ("Anthropic Blog",         "https://www.anthropic.com/rss.xml"),
    # AI practitioners
    ("Simon Willison",         "https://simonwillison.net/atom/everything/"),
    ("The Batch (DeepLearning.AI)", "https://www.deeplearning.ai/the-batch/feed/"),
    # Infrastructure / DevTools
    ("Cloudflare Blog",        "https://blog.cloudflare.com/rss/"),
    ("Temporal Blog",          "https://temporal.io/blog/feed.xml"),
    # AI industry
    ("VentureBeat AI",         "https://venturebeat.com/category/ai/feed/"),
    ("Import AI (Jack Clark)", "https://importai.substack.com/feed"),
]

def fetch_rss(max_per_feed: int = 5) -> list[dict]:
    """
    Pull recent entries from all configured RSS feeds.
    max_per_feed: how many recent items to take per feed
    """
    results = []

    for feed_name, feed_url in RSS_FEEDS:
        try:
            feed = feedparser.parse(feed_url)
            entries = feed.entries[:max_per_feed]

            for entry in entries:
                title   = entry.get("title", "").strip()
                url     = entry.get("link", "")
                summary = entry.get("summary", "")[:400]

                if not title or not url:
                    continue

                results.append({
                    "title":   title,
                    "url":     url,
                    "snippet": summary,
                    "source":  f"rss:{feed_name}",
                    "score":   0,
                })

        except Exception:
            continue

    return results


# ── Tavily (keyword search) ───────────────────────────────────────────────────
# Paid but cheap. Good for specific topic searches when HN/RSS miss something.

def fetch_tavily(
    topics: list[str],
    api_key: str,
    max_results_per_topic: int = 3,
) -> list[dict]:
    """
    Keyword-driven search via Tavily. Falls back gracefully if key is missing.
    """
    if not api_key:
        print(f"No Tavily API key provided, skipping Tavily source.")
        return []

    try:
        from tavily import TavilyClient
        client = TavilyClient(api_key=api_key)
    except ImportError:
        print(f"Tavily client not available.")
        return []

    results = []

    for topic in topics:
        try:
            resp = client.search(
                query=topic,
                max_results=max_results_per_topic,
                search_depth="basic",
            )
            for r in resp.get("results", []):
                results.append({
                    "title":   r.get("title", "").strip(),
                    "url":     r.get("url", ""),
                    "snippet": r.get("content", "")[:400],
                    "source":  "tavily",
                    "score":   0,
                })
        except Exception:
            continue

    return results


# ── Aggregate all sources ─────────────────────────────────────────────────────

def fetch_all(
    tavily_api_key: Optional[str] = None,
    watch_topics: Optional[list[str]] = None,
    hn_max_stories: int = 30,
    hn_min_score: int = 50,
    rss_max_per_feed: int = 5,
    tavily_max_per_topic: int = 3,
) -> list[dict]:
    """
    Pull from all sources and return a deduplicated flat list.
    Deduplication is by URL — same story from multiple sources appears once.
    """
    all_items = []

    print("  [sources] Fetching Hacker News...")
    hn_items = fetch_hackernews(
        max_stories=hn_max_stories,
        min_score=hn_min_score,
    )
    all_items.extend(hn_items)
    print(f"  [sources] HN: {len(hn_items)} stories")

    print("  [sources] Fetching RSS feeds...")
    rss_items = fetch_rss(max_per_feed=rss_max_per_feed)
    all_items.extend(rss_items)
    print(f"  [sources] RSS: {len(rss_items)} entries")

    if tavily_api_key and watch_topics:
        print("  [sources] Fetching Tavily...")
        tavily_items = fetch_tavily(
            topics=watch_topics,
            api_key=tavily_api_key,
            max_results_per_topic=tavily_max_per_topic,
        )
        all_items.extend(tavily_items)
        print(f"  [sources] Tavily: {len(tavily_items)} results")

    # Deduplicate by URL
    seen_urls = set()
    deduped = []
    for item in all_items:
        url = item.get("url", "")
        if url and url not in seen_urls:
            seen_urls.add(url)
            deduped.append(item)

    print(f"  [sources] Total after dedup: {len(deduped)} items\n")
    return deduped
