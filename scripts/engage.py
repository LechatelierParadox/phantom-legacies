#!/usr/bin/env python3
"""Cross-platform engagement automation for Phantom Legacies.

Generates and posts engagement content (questions, teasers, polls) to Twitter/X
to drive conversation around alternate-history topics. Works within Twitter Free
tier limits (post-only, no search/mentions API access).

Also checks YouTube comment activity and surfaces engagement-worthy threads.

Usage:
    python engage.py                     # Post one engagement tweet
    python engage.py --dry-run           # Preview without posting
    python engage.py --type question     # Post a discussion question
    python engage.py --type teaser       # Post a content teaser for next reel
    python engage.py --type thread       # Post a mini alt-history thread (2-3 tweets)

Env vars (from /root/openclaw/.env):
    GEMINI_API_KEY     — Google AI Studio API key
    X_API_KEY          — Twitter Consumer Key
    X_API_SECRET       — Twitter Consumer Secret
    X_ACCESS_TOKEN     — Twitter Access Token
    X_ACCESS_SECRET    — Twitter Access Token Secret
    DISCORD_WEBHOOK_URL — Optional: notify on post

Cron: 0 16 * * * (4pm UTC = 12pm ET — peak Twitter engagement)
"""
import argparse
import json
import os
import random
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Env loader
# ---------------------------------------------------------------------------
ENV_PATH = Path("/root/openclaw/.env")


def load_env():
    if not ENV_PATH.exists():
        return
    with open(ENV_PATH) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env()

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"

X_API_KEY = os.environ.get("X_API_KEY", "")
X_API_SECRET = os.environ.get("X_API_SECRET", "")
X_ACCESS_TOKEN = os.environ.get("X_ACCESS_TOKEN", "")
X_ACCESS_SECRET = os.environ.get("X_ACCESS_SECRET", "")

DISCORD_WEBHOOK = os.environ.get("DISCORD_WEBHOOK_URL", "")
CHANNEL_HANDLE = os.environ.get("CHANNEL_HANDLE", "@PhantomLegaciesHQ")

# Topics file from morning_topics.py
TOPICS_DIR = Path("/tmp")

# Recent reels log
AUTO_LOG = Path("/var/log/phantom-auto.log")

MAX_TWEET_LENGTH = 280

# ---------------------------------------------------------------------------
# Content templates — Gemini will pick/adapt from these
# ---------------------------------------------------------------------------
ENGAGEMENT_PROMPT = """You are the social media voice for Phantom Legacies, an alternate-history
channel that explores "what if" scenarios from world history. Your tone is:
- Curious and thought-provoking, never lecturing
- Conversational — like a history nerd at a bar, not a professor
- Uses rhetorical questions to spark debate
- Occasionally uses emojis (⚔️🏛️🗺️💀) but not excessively

CONTENT TYPE: {content_type}

{type_instructions}

RULES:
- Must be under 270 characters (leave room for hashtags)
- Never use generic phrases like "History is wild" or "Imagine a world where"
- Be specific — name real people, dates, places
- No AI-sounding language (no "delve", "tapestry", "paradigm shift")
- End with something that makes people want to reply
- Do NOT include hashtags — those are added separately

{context}

Respond with ONLY the tweet text, nothing else."""

TYPE_INSTRUCTIONS = {
    "question": """Generate a thought-provoking alternate-history question that invites debate.
Make it specific enough that people will have strong opinions.
Examples of the VIBE (don't copy these):
- "If Genghis Khan's horse threw him in 1206, does Mongolia stay a collection of warring tribes forever?"
- "The Ottoman Empire takes Vienna in 1529. Does the Reformation still happen?"
- "What's the one invention that, if delayed by 50 years, changes everything?"
""",
    "teaser": """Generate a teaser for upcoming content. Make it feel like a movie trailer.
Reference a specific historical what-if scenario.
Examples of the VIBE (don't copy these):
- "Tomorrow: What happens when the Library of Alexandria survives. The answer involves gunpowder 800 years early. 🏛️"
- "Working on something about the Black Death... but what if it never reached Europe? Spoiler: it's not all good news."
""",
    "thread": """Generate the FIRST tweet of a 2-tweet mini-thread about an alternate history scenario.
This tweet should set up the scenario and end with something that makes people want to read the next tweet.
Mark it clearly as a thread starter (e.g., "🧵" at the start or "A thread:" prefix).
The tweet should be self-contained enough to be interesting even without the follow-up.
""",
    "hot_take": """Generate a spicy but defensible alternate-history hot take.
Something that sounds provocative but you can actually argue for.
Examples of the VIBE (don't copy these):
- "Hot take: if the Roman Republic never became an Empire, we'd still be speaking Latin somewhere in Europe today."
- "The most overrated 'what if' in history is 'what if Hitler was never born.' Someone else fills that vacuum. Every time."
""",
}

# Hashtag sets — rotated to avoid looking spammy
HASHTAG_SETS = [
    "#WhatIf #AlternateHistory",
    "#AltHistory #HistoryTwitter",
    "#WhatIf #History",
    "#AlternateHistory #HistoryNerd",
    "#WhatIfHistory #AltHistory",
]


# ---------------------------------------------------------------------------
# Gemini
# ---------------------------------------------------------------------------
def gemini_generate(prompt: str) -> str | None:
    """Call Gemini to generate text."""
    if not GEMINI_API_KEY:
        print("[engage] No GEMINI_API_KEY set", file=sys.stderr, flush=True)
        return None

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 1.0,
            "maxOutputTokens": 500,
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }

    req = urllib.request.Request(
        GEMINI_URL,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read())
        text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        # Clean up any quotes Gemini might wrap around it
        if text.startswith('"') and text.endswith('"'):
            text = text[1:-1]
        return text
    except Exception as e:
        print(f"[engage] Gemini error: {e}", file=sys.stderr, flush=True)
        return None


# ---------------------------------------------------------------------------
# Context gathering
# ---------------------------------------------------------------------------
def get_today_topics() -> list[str]:
    """Read today's morning topics for context."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    topics_file = TOPICS_DIR / f"phantom-topics-{today}.json"
    if not topics_file.exists():
        return []
    try:
        data = json.loads(topics_file.read_text())
        return [t.get("topic", t.get("title", "")) for t in data.get('topics', []) if isinstance(t, dict)]
    except Exception:
        return []


def get_recent_reels(n: int = 3) -> list[dict]:
    """Get last N successful reel topics from auto log."""
    if not AUTO_LOG.exists():
        return []
    reels = []
    try:
        with open(AUTO_LOG) as f:
            for line in f:
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    entry = json.loads(line)
                    if entry.get("success"):
                        reels.append(entry)
                except json.JSONDecodeError:
                    continue
        return reels[-n:]
    except Exception:
        return []


def build_context() -> str:
    """Build context string for Gemini from available data."""
    parts = []

    topics = get_today_topics()
    if topics:
        parts.append(f"Today's planned topics: {', '.join(topics[:3])}")

    reels = get_recent_reels(3)
    if reels:
        recent = [r.get("topic", "unknown") for r in reels]
        parts.append(f"Recent reels we've made: {', '.join(recent)}")
        parts.append("Avoid repeating these exact topics — riff on adjacent ideas instead.")

    if not parts:
        parts.append("No specific context available. Pick any interesting alternate-history angle.")

    return "CONTEXT:\n" + "\n".join(parts)


# ---------------------------------------------------------------------------
# Twitter posting
# ---------------------------------------------------------------------------
def post_tweet(text: str, in_reply_to: str | None = None) -> dict | None:
    """Post a tweet via Twitter API v2."""
    try:
        import tweepy
    except ImportError:
        print("[engage] tweepy not installed", file=sys.stderr, flush=True)
        return None

    client = tweepy.Client(
        consumer_key=X_API_KEY,
        consumer_secret=X_API_SECRET,
        access_token=X_ACCESS_TOKEN,
        access_token_secret=X_ACCESS_SECRET,
    )

    kwargs = {"text": text}
    if in_reply_to:
        kwargs["in_reply_to_tweet_id"] = in_reply_to

    try:
        response = client.create_tweet(**kwargs)
        tweet_id = response.data["id"]
        tweet_url = f"https://x.com/PhantomLegacy0/status/{tweet_id}"
        print(f"[engage] Posted: {tweet_url}", file=sys.stderr, flush=True)
        return {"id": tweet_id, "url": tweet_url, "text": text}
    except Exception as e:
        print(f"[engage] Tweet failed: {e}", file=sys.stderr, flush=True)
        return None


def generate_thread_followup(first_tweet: str) -> str | None:
    """Generate the second tweet in a thread."""
    prompt = f"""You are the social media voice for Phantom Legacies (alternate history channel).

You just posted this tweet as the start of a thread:
"{first_tweet}"

Now write the follow-up tweet (tweet 2 of 2) that:
- Delivers on the setup from tweet 1
- Gives a surprising or counterintuitive conclusion
- Ends with a question or call to discussion
- Is under 270 characters
- Mentions our YouTube channel {CHANNEL_HANDLE} naturally if possible (not forced)

Respond with ONLY the tweet text."""

    return gemini_generate(prompt)


# ---------------------------------------------------------------------------
# Discord notification
# ---------------------------------------------------------------------------
def notify_discord(tweet_type: str, tweet_url: str, text: str):
    """Send engagement tweet notification to Discord."""
    if not DISCORD_WEBHOOK:
        return

    payload = {
        "embeds": [
            {
                "title": f"🐦 Engagement Tweet ({tweet_type})",
                "description": text[:200],
                "url": tweet_url,
                "color": 0x1DA1F2,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        ]
    }

    try:
        req = urllib.request.Request(
            DISCORD_WEBHOOK,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=10)
    except Exception as e:
        print(f"[engage] Discord notify failed: {e}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Cross-platform engagement automation")
    parser.add_argument(
        "--type",
        choices=["question", "teaser", "hot_take", "thread", "random"],
        default="random",
        help="Type of engagement content to generate",
    )
    parser.add_argument("--dry-run", action="store_true", help="Preview without posting")
    parser.add_argument("--no-discord", action="store_true", help="Skip Discord notification")
    args = parser.parse_args()

    # Validate credentials
    missing = []
    if not GEMINI_API_KEY:
        missing.append("GEMINI_API_KEY")
    if not X_API_KEY:
        missing.append("X_API_KEY")
    if not X_ACCESS_TOKEN:
        missing.append("X_ACCESS_TOKEN")
    if missing:
        print(f"[engage] Missing: {', '.join(missing)}", file=sys.stderr, flush=True)
        sys.exit(1)

    # Pick content type
    content_type = args.type
    if content_type == "random":
        # Weight toward questions (highest engagement) and hot takes
        content_type = random.choices(
            ["question", "hot_take", "teaser", "thread"],
            weights=[40, 30, 20, 10],
            k=1,
        )[0]

    print(f"[engage] Generating {content_type}...", file=sys.stderr, flush=True)

    # Build prompt
    context = build_context()
    prompt = ENGAGEMENT_PROMPT.format(
        content_type=content_type,
        type_instructions=TYPE_INSTRUCTIONS[content_type],
        context=context,
    )

    # Generate content
    tweet_text = gemini_generate(prompt)
    if not tweet_text:
        print("[engage] Failed to generate content", file=sys.stderr, flush=True)
        sys.exit(1)

    # Add hashtags
    hashtags = random.choice(HASHTAG_SETS)
    full_tweet = f"{tweet_text}\n\n{hashtags}"

    # Truncate if over limit
    if len(full_tweet) > MAX_TWEET_LENGTH:
        available = MAX_TWEET_LENGTH - len(f"\n\n{hashtags}") - 3
        tweet_text = tweet_text[:available].rstrip() + "..."
        full_tweet = f"{tweet_text}\n\n{hashtags}"

    print(f"[engage] Generated ({len(full_tweet)} chars):", file=sys.stderr, flush=True)
    print(f"[engage] {full_tweet}", file=sys.stderr, flush=True)

    if args.dry_run:
        print(f"\n--- DRY RUN ({content_type}) ---")
        print(full_tweet)
        if content_type == "thread":
            followup = generate_thread_followup(tweet_text)
            if followup:
                print(f"\n--- THREAD REPLY ---")
                print(followup)
        return

    # Post tweet
    result = post_tweet(full_tweet)
    if not result:
        sys.exit(1)

    # If thread, post the follow-up
    if content_type == "thread":
        followup = generate_thread_followup(tweet_text)
        if followup:
            time.sleep(2)  # Small delay between thread tweets
            reply_result = post_tweet(followup, in_reply_to=result["id"])
            if reply_result:
                print(f"[engage] Thread reply posted: {reply_result['url']}", file=sys.stderr, flush=True)

    # Discord notification
    if not args.no_discord:
        notify_discord(content_type, result["url"], full_tweet)

    # Output JSON for logging
    output = {
        "type": content_type,
        "tweet_id": result["id"],
        "tweet_url": result["url"],
        "text": full_tweet,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    print(json.dumps(output))


if __name__ == "__main__":
    main()
