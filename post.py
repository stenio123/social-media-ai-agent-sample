"""
post.py — Posts approved content to Twitter/X.

Triggered by .github/workflows/post.yml via GitHub repository_dispatch,
which is fired by the Cloudflare Email Worker when you reply to the digest.

Reads from environment:
  PLATFORM       — "twitter" | "linkedin" | "both"
  TWITTER_TEXT   — tweet text
  LINKEDIN_TEXT  — LinkedIn post text (auto-posting not yet implemented)
"""

import os
import tweepy


def post_twitter(text: str):
    client = tweepy.Client(
        consumer_key=os.environ["TWITTER_API_KEY"],
        consumer_secret=os.environ["TWITTER_API_SECRET"],
        access_token=os.environ["TWITTER_ACCESS_TOKEN"],
        access_token_secret=os.environ["TWITTER_ACCESS_TOKEN_SECRET"],
    )
    response = client.create_tweet(text=text)
    print(f"✓ Posted to Twitter (id: {response.data['id']})")


def run():
    platform      = os.environ.get("PLATFORM", "")
    twitter_text  = os.environ.get("TWITTER_TEXT", "")
    linkedin_text = os.environ.get("LINKEDIN_TEXT", "")

    if platform in ("twitter", "both") and twitter_text:
        post_twitter(twitter_text)

    if platform in ("linkedin", "both") and linkedin_text:
        # LinkedIn auto-posting requires LinkedIn API OAuth app approval.
        # Log the draft here until that's wired up.
        print(f"LinkedIn auto-posting not yet implemented. Draft:\n{linkedin_text}")


if __name__ == "__main__":
    run()
