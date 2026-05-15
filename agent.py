"""
Personal Brand Agent — Stenio
Runs nightly. Fetches signals → gates for quality → drafts posts → emails digest.

Architecture:
  sources.py      — fetches HN, RSS, Tavily (add new sources there)
  quality_gate.py — scores & filters items (tune thresholds there)
  agent.py        — orchestrates, drafts posts, sends email (logic lives here)
"""

import os
import json
import requests
from datetime import datetime, timezone
from dotenv import load_dotenv

import telemetry
from sources import fetch_all
from quality_gate import run_gate

load_dotenv()

# ── Config ────────────────────────────────────────────────────────────────────

OPENROUTER_API_KEY = os.environ["OPENROUTER_API_KEY"]
TAVILY_API_KEY     = os.environ.get("TAVILY_API_KEY", "")  # Optional

RESEND_API_KEY = os.environ["RESEND_API_KEY"]
EMAIL_FROM     = os.environ["EMAIL_FROM"]
EMAIL_TO       = os.environ["EMAIL_TO"]

# V2 auto-posting — Cloudflare KV (all optional; v1 works without them)
CF_ACCOUNT_ID      = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
CF_KV_NAMESPACE_ID = os.environ.get("CLOUDFLARE_KV_NAMESPACE_ID", "")
CF_API_TOKEN       = os.environ.get("CLOUDFLARE_API_TOKEN", "")
REPLY_TO_DOMAIN    = os.environ.get("REPLY_TO_DOMAIN", "")

# Token caps — your cost control lever
DRAFT_MAX_TOKENS = 600

# Models via OpenRouter
MODEL_DRAFT = "anthropic/claude-sonnet-4-6"  # Only used for final post drafting

# Tavily fallback topics (only used if Tavily key present)
# HN + RSS now handle most signal — keep this list short
WATCH_TOPICS = [
    "agentic AI enterprise production",
    "LLM infrastructure cost optimization",
    "Claude Anthropic announcements",
    "Temporal workflow orchestration durable execution",
]

# ── Brand voice ───────────────────────────────────────────────────────────────

BRAND_SYSTEM_PROMPT = """You are writing on behalf of Stenio, a principal solutions architect
and AI/infrastructure expert based in Manhattan.

His background: 20+ years in enterprise infrastructure and security. Former Google, Amazon,
HashiCorp, Temporal. Now focused on AI/ML applied to real enterprise problems. Co-founder
of Blue Sigma (AI for financial analysts). Deep experience in distributed systems, agentic
workflows, MLOps, and enterprise sales.

His voice: Direct and honest. No hype, no fluff. He calls things as he sees them.
Thinks like a practitioner, not a pundit. Warren Buffett's clarity and plainspokenness —
but without the Americana. Global perspective, urban, cosmopolitan.

When he agrees with something, he says so plainly and explains why.
When something is overhyped, he says that too.
He uses short sentences. He doesn't hide behind jargon.
He writes like he talks: confident, grounded, occasionally dry wit.

Avoid: buzzwords, passive voice, "In today's rapidly evolving landscape", filler openers,
excessive exclamation marks, AI cheerleading without substance.

LinkedIn posts: 150-250 words. Hook first line (no hashtag openers). End with a question
or clear POV. 2-3 relevant hashtags at the end only.

Twitter/X posts: Under 280 chars. Sharp take or honest observation. No hashtags unless
they add real context."""

# ── Cloudflare KV ────────────────────────────────────────────────────────────

def store_drafts_in_kv(run_id: str, drafted_items: list[dict]):
    """
    Write each drafted post to Cloudflare KV so the Email Worker can
    retrieve it when you reply to the digest. Keys expire after 7 days.
    Skipped silently if CF credentials are not configured.
    """
    if not (CF_ACCOUNT_ID and CF_KV_NAMESPACE_ID and CF_API_TOKEN):
        print("  [kv] Cloudflare KV not configured — skipping draft storage")
        return

    base_url = (
        f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}"
        f"/storage/kv/namespaces/{CF_KV_NAMESPACE_ID}/values"
    )
    headers = {"Authorization": f"Bearer {CF_API_TOKEN}"}

    for i, item in enumerate(drafted_items, 1):
        key   = f"{run_id}:{i}"
        value = json.dumps({
            "linkedin": item["drafts"]["linkedin"],
            "twitter":  item["drafts"]["twitter"],
            "title":    item.get("title", ""),
        })
        resp = requests.put(
            f"{base_url}/{key}",
            headers=headers,
            params={"expiration_ttl": 7 * 24 * 3600},
            data=value,
            timeout=10,
        )
        resp.raise_for_status()

    print(f"  [kv] Stored {len(drafted_items)} draft(s) under run {run_id}")


# ── Drafting ──────────────────────────────────────────────────────────────────

def draft_posts(item: dict) -> dict:
    """Use Sonnet to write LinkedIn + Twitter drafts for a scored item."""
    url = item.get('url', '')
    prompt = f"""Story: {item.get('title', '')}
URL: {url}
Source: {item.get('source', '')}
Context: {item.get('snippet', '')[:400]}
Why this matters: {item.get('gate_reason', '')}

Write two things:

1. LINKEDIN: A post (150-250 words) with Stenio's honest take on this.
2. TWITTER: A sharp tweet under 240 characters (leave room for the URL). End with the URL on its own line. Add 1-2 relevant hashtags after the URL.

Format exactly:
LINKEDIN:
[post here]

TWITTER:
[tweet here]
{url}
#Hashtag1 #Hashtag2"""

    response = call_openrouter(
        model=MODEL_DRAFT,
        prompt=prompt,
        max_tokens=DRAFT_MAX_TOKENS,
        system=BRAND_SYSTEM_PROMPT,
    )
    return parse_drafts(response)


def call_openrouter(model: str, prompt: str, max_tokens: int,
                    system: str = None) -> str:
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    resp = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
            "HTTP-Referer": "https://github.com/stenio123/social-media-ai-agent",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.7,
        },
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    telemetry.record_llm_call(model, data.get("usage", {}))
    return data["choices"][0]["message"]["content"].strip()


def parse_drafts(text: str) -> dict:
    linkedin, twitter = "", ""
    if "LINKEDIN:" in text and "TWITTER:" in text:
        parts    = text.split("TWITTER:")
        linkedin = parts[0].replace("LINKEDIN:", "").strip()
        twitter  = parts[1].strip()
    else:
        linkedin = text.strip()
    return {"linkedin": linkedin, "twitter": twitter}


# ── Email digest ──────────────────────────────────────────────────────────────

def build_email_html(drafted_items: list[dict], gate_log: str) -> str:
    date_str = datetime.now().strftime("%B %d, %Y")
    sections = ""

    for i, item in enumerate(drafted_items, 1):
        title    = item.get("title", "")
        url      = item.get("url", "")
        source   = item.get("source", "")
        score    = item.get("gate_score", "")
        reason   = item.get("gate_reason", "")
        linkedin = item["drafts"]["linkedin"]
        twitter  = item["drafts"]["twitter"]

        sections += f"""
        <div style="margin-bottom:40px; border-left:3px solid #e0e0e0; padding-left:16px;">
          <p style="font-size:11px; color:#999; text-transform:uppercase; letter-spacing:1px;">
            {source} &nbsp;·&nbsp; relevance {score}/10 &nbsp;·&nbsp; {reason}
          </p>
          <h2 style="margin:4px 0 6px; font-size:16px; color:#111;">{title}</h2>
          <p style="margin:0 0 16px;"><a href="{url}" style="font-size:12px; color:#666;">{url[:80]}</a></p>

          <p style="font-size:12px; font-weight:600; color:#555; margin-bottom:6px;">LINKEDIN DRAFT</p>
          <div style="background:#f9f9f9; padding:14px; border-radius:6px;
                      font-size:14px; line-height:1.6; color:#222; white-space:pre-wrap;">{linkedin}</div>

          <p style="font-size:12px; font-weight:600; color:#555; margin:16px 0 6px;">TWITTER / X DRAFT</p>
          <div style="background:#f0f7ff; padding:14px; border-radius:6px;
                      font-size:14px; line-height:1.6; color:#222;">{twitter}</div>

          <p style="margin-top:12px; font-size:12px; color:#888;">
            Reply: <strong>YES {i}</strong> both &nbsp;|&nbsp;
            <strong>LI {i}</strong> LinkedIn &nbsp;|&nbsp;
            <strong>TW {i}</strong> Twitter &nbsp;|&nbsp;
            <strong>SKIP {i}</strong> discard
          </p>
        </div>
        """

    gate_section = f"""
    <details style="margin-top:32px;">
      <summary style="font-size:12px; color:#aaa; cursor:pointer;">
        Quality gate log (what was considered and dropped)
      </summary>
      <pre style="font-size:11px; color:#999; margin-top:8px; line-height:1.8;">{gate_log}</pre>
    </details>
    """

    instructions = """
    <div style="background:#f5f8ff;border:1px solid #d0d8f0;border-radius:6px;
                padding:14px 16px;margin-bottom:28px;font-size:13px;
                line-height:1.8;color:#444;">
      <strong>To approve a story, reply to this email with a command:</strong><br>
      &nbsp;&nbsp;<code>TW 2</code> &mdash; post story&nbsp;2 to Twitter<br>
      &nbsp;&nbsp;<code>YES 2</code> &mdash; post to both Twitter and LinkedIn<br>
      &nbsp;&nbsp;<code>SKIP 2</code> &mdash; discard<br>
      One command per reply. For multiple stories, send separate replies.<br>
      <span style="color:#888;font-size:12px;">
        Note: LinkedIn auto-posting is not yet active &mdash; LI and YES commands
        will post to Twitter only and log the LinkedIn draft.
      </span>
    </div>
    """

    return f"""
    <html><body style="font-family:-apple-system,sans-serif;max-width:680px;
                       margin:0 auto;padding:24px;color:#111;">
      <h1 style="font-size:20px;margin-bottom:4px;">Brand Agent Digest</h1>
      <p style="color:#888;font-size:13px;margin-top:0;">{date_str}</p>
      <hr style="border:none;border-top:1px solid #eee;margin:20px 0;">
      {instructions}
      {sections}
      {gate_section}
      <p style="color:#bbb;font-size:11px;margin-top:40px;">
        Sources: Hacker News · RSS feeds · Tavily search
      </p>
    </body></html>
    """


def send_digest(html: str, reply_to: str = None):
    payload = {
        "from":    EMAIL_FROM,
        "to":      EMAIL_TO,
        "subject": f"Brand Digest — {datetime.now().strftime('%b %d')}",
        "html":    html,
    }
    if reply_to:
        payload["reply_to"] = reply_to

    resp = requests.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {RESEND_API_KEY}"},
        json=payload,
        timeout=15,
    )
    resp.raise_for_status()
    print(f"✓ Digest sent to {EMAIL_TO}" + (f" (reply-to: {reply_to})" if reply_to else ""))


# ── Main ──────────────────────────────────────────────────────────────────────

def run():
    print(f"\n{'─'*50}")
    print(f"Brand Agent — {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'─'*50}\n")

    telemetry.start_run()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")

    # 1. Fetch signals from all sources
    print("Step 1: Fetching signals...")
    raw_items = fetch_all(
        tavily_api_key=TAVILY_API_KEY,
        watch_topics=WATCH_TOPICS,
    )

    if not raw_items:
        print("No items fetched. Exiting.")
        return

    telemetry.record_sources(raw_items)

    # 2. Quality gate — score and filter
    print("Step 2: Running quality gate...")
    filtered_items, gate_log = run_gate(raw_items, OPENROUTER_API_KEY)

    if not filtered_items:
        print("Nothing passed the quality gate. Exiting.")
        return

    # 3. Draft posts for survivors
    print(f"Step 3: Drafting posts for {len(filtered_items)} items...")
    drafted_items = []
    for item in filtered_items:
        try:
            print(f"  → {item.get('title', '')[:60]}")
            item["drafts"] = draft_posts(item)
            drafted_items.append(item)
        except Exception as e:
            print(f"  ✗ Draft failed: {e}")
            continue

    if not drafted_items:
        print("Drafting failed for all items. Exiting.")
        return

    # 4. Store drafts in KV and send digest
    print("\nStep 4: Sending digest...")
    store_drafts_in_kv(run_id, drafted_items)
    reply_to = f"reply+{run_id}@{REPLY_TO_DOMAIN}" if REPLY_TO_DOMAIN else None
    html = build_email_html(drafted_items, gate_log)
    send_digest(html, reply_to=reply_to)

    telemetry.flush()
    print(f"\n✓ Done. {len(drafted_items)} post(s) in digest.\n")


if __name__ == "__main__":
    run()