"""
Personal Brand Agent — Stenio
Runs nightly, researches topics, drafts LinkedIn + Twitter posts,
emails a digest for approval. Uses OpenRouter for LLM routing.
"""

import os
import json
import smtplib
import requests
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from dotenv import load_dotenv

load_dotenv()

# ── Config ────────────────────────────────────────────────────────────────────

OPENROUTER_API_KEY = os.environ["OPENROUTER_API_KEY"]
TAVILY_API_KEY     = os.environ["TAVILY_API_KEY"]

EMAIL_FROM    = os.environ["EMAIL_FROM"]
EMAIL_TO      = os.environ["EMAIL_TO"]
EMAIL_PASS    = os.environ["EMAIL_PASS"]

# Hard token caps — your main cost control lever
SUMMARIZE_MAX_TOKENS = 400   # Haiku: research → bullet summary
DRAFT_MAX_TOKENS     = 600   # Sonnet: bullet summary → posts

# Models via OpenRouter
MODEL_CHEAP  = "anthropic/claude-haiku-4-5"
MODEL_DRAFT  = "anthropic/claude-sonnet-4-6"

SEARCH_RESULTS_PER_TOPIC = 3

# ── Brand voice system prompt ─────────────────────────────────────────────────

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

# ── Topics to monitor ─────────────────────────────────────────────────────────

WATCH_TOPICS = [
    "AI agents enterprise adoption 2025",
    "LLM infrastructure cost optimization",
    "agentic AI production failures lessons",
    "Claude Anthropic new features",
    "AI solutions architecture patterns",
]

# ── Core functions ─────────────────────────────────────────────────────────────

def search_topic(topic: str) -> list[dict]:
    from tavily import TavilyClient
    client = TavilyClient(api_key=TAVILY_API_KEY)
    results = client.search(
        query=topic,
        max_results=SEARCH_RESULTS_PER_TOPIC,
        search_depth="basic",
    )
    return results.get("results", [])


def summarize_research(topic: str, results: list[dict]) -> str:
    content = "\n\n".join(
        f"Title: {r.get('title','')}\nSnippet: {r.get('content','')[:400]}"
        for r in results
    )
    prompt = f"""Topic: {topic}

Search results:
{content}

Extract 3-5 key insights worth a thought leader commenting on.
Be specific. Skip obvious points. Output as short bullet points only."""

    return call_openrouter(MODEL_CHEAP, prompt, SUMMARIZE_MAX_TOKENS)


def draft_posts(topic: str, summary: str) -> dict:
    prompt = f"""Topic: {topic}

Key insights from research:
{summary}

Write two things:

1. LINKEDIN: A post (150-250 words) sharing an honest take on this topic.
2. TWITTER: A sharp tweet under 280 characters.

Format your response exactly like this:
LINKEDIN:
[post here]

TWITTER:
[tweet here]"""

    response = call_openrouter(MODEL_DRAFT, prompt, DRAFT_MAX_TOKENS,
                               system=BRAND_SYSTEM_PROMPT)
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
            "HTTP-Referer": "https://github.com/stenio/brand-agent",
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
    return resp.json()["choices"][0]["message"]["content"].strip()


def parse_drafts(text: str) -> dict:
    linkedin, twitter = "", ""
    if "LINKEDIN:" in text and "TWITTER:" in text:
        parts = text.split("TWITTER:")
        linkedin = parts[0].replace("LINKEDIN:", "").strip()
        twitter = parts[1].strip()
    else:
        linkedin = text.strip()
    return {"linkedin": linkedin, "twitter": twitter}


# ── Email digest ───────────────────────────────────────────────────────────────

def build_email_html(drafts_by_topic: list[dict]) -> str:
    date_str = datetime.now().strftime("%B %d, %Y")
    sections = ""

    for i, item in enumerate(drafts_by_topic, 1):
        topic    = item["topic"]
        linkedin = item["drafts"]["linkedin"]
        twitter  = item["drafts"]["twitter"]

        sections += f"""
        <div style="margin-bottom:40px; border-left:3px solid #e0e0e0; padding-left:16px;">
          <p style="font-size:11px; color:#999; text-transform:uppercase; letter-spacing:1px;">
            Topic {i}
          </p>
          <h2 style="margin:4px 0 16px; font-size:16px; color:#111;">{topic}</h2>

          <p style="font-size:12px; font-weight:600; color:#555; margin-bottom:6px;">LINKEDIN DRAFT</p>
          <div style="background:#f9f9f9; padding:14px; border-radius:6px;
                      font-size:14px; line-height:1.6; color:#222; white-space:pre-wrap;">{linkedin}</div>

          <p style="font-size:12px; font-weight:600; color:#555; margin:16px 0 6px;">TWITTER / X DRAFT</p>
          <div style="background:#f0f7ff; padding:14px; border-radius:6px;
                      font-size:14px; line-height:1.6; color:#222;">{twitter}</div>

          <p style="margin-top:12px; font-size:12px; color:#888;">
            Reply: <strong>YES {i}</strong> approve both &nbsp;|&nbsp;
            <strong>LI {i}</strong> LinkedIn only &nbsp;|&nbsp;
            <strong>TW {i}</strong> Twitter only &nbsp;|&nbsp;
            <strong>SKIP {i}</strong> discard
          </p>
        </div>
        """

    return f"""
    <html><body style="font-family:-apple-system,sans-serif;max-width:680px;
                       margin:0 auto;padding:24px;color:#111;">
      <h1 style="font-size:20px;margin-bottom:4px;">Brand Agent Digest</h1>
      <p style="color:#888;font-size:13px;margin-top:0;">{date_str}</p>
      <hr style="border:none;border-top:1px solid #eee;margin:20px 0;">
      {sections}
      <p style="color:#bbb;font-size:11px;margin-top:40px;">
        {len(drafts_by_topic)} topic(s) monitored today.
      </p>
    </body></html>
    """


def send_digest(html: str):
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"Brand Digest — {datetime.now().strftime('%b %d')}"
    msg["From"]    = EMAIL_FROM
    msg["To"]      = EMAIL_TO
    msg.attach(MIMEText(html, "html"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(EMAIL_FROM, EMAIL_PASS)
        server.sendmail(EMAIL_FROM, EMAIL_TO, msg.as_string())

    print(f"✓ Digest sent to {EMAIL_TO}")


# ── Main ───────────────────────────────────────────────────────────────────────

def run():
    print(f"\n{'─'*50}")
    print(f"Brand Agent — {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'─'*50}\n")

    drafts_by_topic = []

    for topic in WATCH_TOPICS:
        print(f"→ {topic}")
        try:
            results = search_topic(topic)
            if not results:
                print(f"  No results, skipping.")
                continue
            summary = summarize_research(topic, results)
            drafts  = draft_posts(topic, summary)
            drafts_by_topic.append({"topic": topic, "drafts": drafts})
            print(f"  ✓ Done")
        except Exception as e:
            print(f"  ✗ {e}")
            continue

    if drafts_by_topic:
        send_digest(build_email_html(drafts_by_topic))
        print(f"\n✓ {len(drafts_by_topic)} topic(s) sent.\n")
    else:
        print("Nothing to send.")


if __name__ == "__main__":
    run()