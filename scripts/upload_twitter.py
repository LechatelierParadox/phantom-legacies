#!/usr/bin/env python3
"""Upload a reel to Twitter/X as a native video tweet.

Usage:
    python upload_twitter.py --video /renders/render-xxx.mp4 \\
        --text "In 1347, a ship from Caffa changed everything..." \\
        --hashtags "#AltHistory #WhatIf"

    # Link-only fallback (no video upload):
    python upload_twitter.py --text "What if Rome never fell?" \\
        --youtube-url "https://youtube.com/shorts/abc123" \\
        --hashtags "#AltHistory #WhatIf"

Env vars (from .env):
    X_API_KEY          — Consumer Key (API Key)
    X_API_SECRET       — Consumer Key Secret (API Secret)
    X_ACCESS_TOKEN     — Access Token
    X_ACCESS_SECRET    — Access Token Secret

Free tier limits: 1,500 tweets/month (~50/day). We use ~3/day.
"""
import argparse
import os
import sys
import time
import json
from pathlib import Path

# ---------------------------------------------------------------------------
# Env loader — same pattern as other pipeline scripts
# ---------------------------------------------------------------------------
ENV_PATH = Path(os.environ.get("ENV_FILE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")))

def load_env():
    """Load .env file into os.environ (simple key=value parser)."""
    if not ENV_PATH.exists():
        return
    with open(ENV_PATH) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key, value)

load_env()

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
API_KEY = os.environ.get("X_API_KEY", "")
API_SECRET = os.environ.get("X_API_SECRET", "")
ACCESS_TOKEN = os.environ.get("X_ACCESS_TOKEN", "")
ACCESS_SECRET = os.environ.get("X_ACCESS_SECRET", "")

MAX_TWEET_LENGTH = 280
MEDIA_UPLOAD_TIMEOUT = 300  # 5 min max wait for video processing
MEDIA_POLL_INTERVAL = 10   # seconds between processing status checks


def check_credentials():
    """Verify all 4 OAuth 1.0a credentials are present."""
    missing = []
    if not API_KEY:
        missing.append("X_API_KEY")
    if not API_SECRET:
        missing.append("X_API_SECRET")
    if not ACCESS_TOKEN:
        missing.append("X_ACCESS_TOKEN")
    if not ACCESS_SECRET:
        missing.append("X_ACCESS_SECRET")
    if missing:
        print(f"[twitter] Missing credentials: {', '.join(missing)}", file=sys.stderr, flush=True)
        return False
    return True


def build_tweet_text(text: str, hashtags: str = "", youtube_url: str = "") -> str:
    """Compose tweet text within 280 char limit.

    Priority: text + hashtags + url. Truncates text if needed.
    """
    parts = []

    # YouTube URL goes at the end (Twitter auto-shortens to ~23 chars via t.co)
    url_part = f"\n\n{youtube_url}" if youtube_url else ""
    url_len = 25 if youtube_url else 0  # t.co shortening

    # Hashtags
    tag_part = f"\n\n{hashtags}" if hashtags else ""
    tag_len = len(tag_part)

    # Available space for main text
    available = MAX_TWEET_LENGTH - url_len - tag_len
    if available < 50:
        # Drop hashtags if not enough room
        tag_part = ""
        tag_len = 0
        available = MAX_TWEET_LENGTH - url_len

    # Truncate text if needed
    if len(text) > available:
        text = text[: available - 3].rstrip() + "..."

    return f"{text}{tag_part}{url_part}".strip()


def upload_video(video_path: str) -> int | None:
    """Upload video to Twitter using chunked media upload (v1.1).

    Returns media_id on success, None on failure.
    """
    try:
        import tweepy
    except ImportError:
        print("[twitter] tweepy not installed. Run: pip install tweepy", file=sys.stderr, flush=True)
        return None

    auth = tweepy.OAuth1UserHandler(API_KEY, API_SECRET, ACCESS_TOKEN, ACCESS_SECRET)
    api = tweepy.API(auth, wait_on_rate_limit=True)

    file_size = os.path.getsize(video_path)
    print(f"[twitter] Uploading video: {video_path} ({file_size / 1024 / 1024:.1f} MB)", file=sys.stderr, flush=True)

    try:
        # Chunked upload for video
        media = api.media_upload(
            filename=video_path,
            media_category="tweet_video",
            chunked=True,
        )

        # Wait for video processing
        media_id = media.media_id
        print(f"[twitter] Media uploaded (id={media_id}), waiting for processing...", file=sys.stderr, flush=True)

        start = time.time()
        while time.time() - start < MEDIA_UPLOAD_TIMEOUT:
            status = api.get_media_upload_status(media_id)
            processing_info = getattr(status, "processing_info", None)

            if processing_info is None:
                # No processing info = ready
                print("[twitter] Video processing complete", file=sys.stderr, flush=True)
                return media_id

            state = processing_info.get("state", "")
            if state == "succeeded":
                print("[twitter] Video processing succeeded", file=sys.stderr, flush=True)
                return media_id
            elif state == "failed":
                error = processing_info.get("error", {})
                print(f"[twitter] Video processing failed: {error}", file=sys.stderr, flush=True)
                return None

            # Still processing — wait
            check_after = processing_info.get("check_after_secs", MEDIA_POLL_INTERVAL)
            print(f"[twitter] Processing... (state={state}, check in {check_after}s)", file=sys.stderr, flush=True)
            time.sleep(check_after)

        print("[twitter] Video processing timed out", file=sys.stderr, flush=True)
        return None

    except Exception as e:
        print(f"[twitter] Media upload failed: {e}", file=sys.stderr, flush=True)
        return None


def create_tweet(text: str, media_id: int | None = None) -> dict | None:
    """Create a tweet using Twitter API v2 via tweepy.

    Returns tweet data dict on success, None on failure.
    """
    try:
        import tweepy
    except ImportError:
        print("[twitter] tweepy not installed. Run: pip install tweepy", file=sys.stderr, flush=True)
        return None

    client = tweepy.Client(
        consumer_key=API_KEY,
        consumer_secret=API_SECRET,
        access_token=ACCESS_TOKEN,
        access_token_secret=ACCESS_SECRET,
    )

    kwargs = {"text": text}
    if media_id:
        kwargs["media_ids"] = [media_id]

    try:
        response = client.create_tweet(**kwargs)
        tweet_data = response.data
        tweet_id = tweet_data["id"]
        # Construct tweet URL (X doesn't return permalink in v2 response)
        tweet_url = f"https://x.com/PhantomLegacy0/status/{tweet_id}"
        print(f"[twitter] Tweet posted: {tweet_url}", file=sys.stderr, flush=True)
        return {"id": tweet_id, "url": tweet_url, "text": text}

    except tweepy.errors.TweepyException as e:
        print(f"[twitter] Tweet creation failed: {e}", file=sys.stderr, flush=True)
        return None


def main():
    parser = argparse.ArgumentParser(description="Post to Twitter/X")
    parser.add_argument("--video", help="Path to video file for native upload")
    parser.add_argument("--text", required=True, help="Tweet text (hook line)")
    parser.add_argument("--hashtags", default="#AltHistory #WhatIf #History",
                        help="Hashtags to append")
    parser.add_argument("--youtube-url", default="", help="YouTube Shorts URL to include")
    parser.add_argument("--dry-run", action="store_true", help="Print tweet without posting")
    args = parser.parse_args()

    if not check_credentials():
        sys.exit(1)

    # Build tweet text
    tweet_text = build_tweet_text(args.text, args.hashtags, args.youtube_url)

    if args.dry_run:
        print(f"[twitter] DRY RUN — would tweet ({len(tweet_text)} chars):", file=sys.stderr, flush=True)
        print(tweet_text)
        return

    # Strategy: try native video upload first, fall back to link tweet
    media_id = None
    if args.video and os.path.exists(args.video):
        media_id = upload_video(args.video)
        if media_id:
            # With native video, don't include YouTube URL (redundant)
            tweet_text = build_tweet_text(args.text, args.hashtags)
        else:
            print("[twitter] Video upload failed, falling back to link tweet", file=sys.stderr, flush=True)
            # Keep youtube_url in tweet_text (already built above)

    result = create_tweet(tweet_text, media_id)

    if result:
        # Output JSON for pipeline.py to parse
        print(json.dumps(result))
        sys.exit(0)
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
