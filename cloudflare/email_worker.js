/**
 * email_worker.js — Cloudflare Email Worker for the AI Branding Agent approval flow.
 *
 * Receives reply emails sent to reply+{run_id}@hotbutter.co.
 * Parses the approval command (YES / TW / LI / SKIP + item number).
 * Looks up the drafted post from KV storage.
 * Triggers GitHub Actions via repository_dispatch to post to Twitter/X.
 *
 * Setup:
 *   1. wrangler deploy (from this directory)
 *   2. wrangler secret put GITHUB_DISPATCH_TOKEN
 *   3. In Cloudflare dashboard: Email Routing → catch-all → send to this Worker
 */

import PostalMime from "postal-mime";

export default {
  async email(message, env, ctx) {
    // Only process replies to reply+{run_id}@hotbutter.co
    const to = message.to;
    const runIdMatch = to.match(/^reply\+([^@]+)@/i);
    if (!runIdMatch) return;
    const runId = runIdMatch[1];

    // Parse the email body
    const rawEmail = await new Response(message.raw).arrayBuffer();
    const parsed   = await new PostalMime().parse(rawEmail);
    const body     = (parsed.text || stripHtml(parsed.html) || "").trim();

    // Look for the command in the first 10 lines (before any quoted original)
    const firstLines = body.split("\n").slice(0, 10).join("\n");
    const match = firstLines.match(/\b(YES|TW|LI|SKIP)\s+(\d+)/i);
    if (!match) {
      console.log("No valid command found. Preview:", firstLines.slice(0, 120));
      return;
    }

    const command   = match[1].toUpperCase();
    const itemIndex = parseInt(match[2], 10);

    if (command === "SKIP") {
      console.log(`Skipping item ${itemIndex} (run ${runId})`);
      return;
    }

    // Look up the draft from KV
    const kvKey    = `${runId}:${itemIndex}`;
    const draftRaw = await env.DRAFTS.get(kvKey);
    if (!draftRaw) {
      console.error(`Draft not found for key: ${kvKey}`);
      return;
    }

    const draft    = JSON.parse(draftRaw);
    const platform = command === "YES" ? "both"
                   : command === "TW"  ? "twitter"
                   :                     "linkedin";

    // Trigger GitHub Actions
    const resp = await fetch(
      `https://api.github.com/repos/${env.GITHUB_REPO}/dispatches`,
      {
        method: "POST",
        headers: {
          "Authorization": `Bearer ${env.GITHUB_DISPATCH_TOKEN}`,
          "Accept":        "application/vnd.github.v3+json",
          "Content-Type":  "application/json",
          "User-Agent":    "ai-branding-agent",
        },
        body: JSON.stringify({
          event_type: "post_approved",
          client_payload: {
            platform,
            twitter_text:  draft.twitter,
            linkedin_text: draft.linkedin,
          },
        }),
      }
    );

    if (resp.ok) {
      console.log(`✓ Triggered ${platform} post for item ${itemIndex} (run ${runId})`);
    } else {
      console.error(`GitHub dispatch failed (${resp.status}): ${await resp.text()}`);
    }
  },
};

function stripHtml(html = "") {
  return html.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
}
