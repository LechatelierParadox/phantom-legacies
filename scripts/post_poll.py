#!/usr/bin/env python3
"""post_poll.py — Post weekly YouTube Community poll for engagement
Usage: python3 post_poll.py [--dry-run]
Cron: 0 15 * * 3 (Wednesday 3pm UTC)
Posts a poll asking which alt-history topic to cover next.
"""
import os, sys, json, argparse, urllib.request, urllib.parse

YT_CLIENT_ID = os.environ.get("YOUTUBE_CLIENT_ID")
YT_CLIENT_SECRET = os.environ.get("YOUTUBE_CLIENT_SECRET")
YT_REFRESH_TOKEN = os.environ.get("YOUTUBE_REFRESH_TOKEN")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY")

# Load .env
from pathlib import Path
env_file = Path(os.environ.get("ENV_FILE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")))
if env_file.exists():
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())
    YT_CLIENT_ID = os.environ.get("YOUTUBE_CLIENT_ID")
    YT_CLIENT_SECRET = os.environ.get("YOUTUBE_CLIENT_SECRET")
    YT_REFRESH_TOKEN = os.environ.get("YOUTUBE_REFRESH_TOKEN")
    GEMINI_KEY = os.environ.get("GEMINI_API_KEY")


def get_access_token():
    data = urllib.parse.urlencode({
        "client_id": YT_CLIENT_ID,
        "client_secret": YT_CLIENT_SECRET,
        "refresh_token": YT_REFRESH_TOKEN,
        "grant_type": "refresh_token",
    }).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read())["access_token"]


def generate_poll():
    """Generate a poll question + 4 options using Gemini."""
    if not GEMINI_KEY:
        return fallback_poll()
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=GEMINI_KEY)

        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents="""Generate a YouTube Community poll for @PhantomLegacies (alt-history channel).

Rules:
- Question: "Which alternate history should we cover next?" or similar engaging question
- Exactly 4 options — each is a compelling "What if?" scenario
- Options should span different time periods and themes
- Keep each option under 65 characters
- Make options that people will ARGUE about

Return ONLY valid JSON:
{"question": "Which scenario should we explore next? \U0001f914", "options": ["What if X...", "What if Y...", "What if Z...", "What if W..."]}""",
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.95,
                max_output_tokens=200,
            ),
        )
        data = json.loads(resp.text)
        if "question" in data and len(data.get("options", [])) == 4:
            return data
    except Exception as e:
        print(f"[post_poll] Gemini failed: {e}", file=sys.stderr)
    return fallback_poll()


def fallback_poll():
    return {
        "question": "Which alternate history should we cover next? \U0001f914",
        "options": [
            "What if the Library of Alexandria survived?",
            "What if the Aztec Empire defeated the Spanish?",
            "What if Einstein was never born?",
            "What if the Soviet Union won the Space Race?",
        ]
    }


def post_community_poll(question, options, access_token):
    """Post a Community poll via YouTube Data API v3 activities.insert.
    
    NOTE: YouTube Data API v3 does NOT support Community posts/polls directly.
    The activities.insert endpoint was deprecated. Community posts require
    YouTube Studio or undocumented internal APIs.
    
    WORKAROUND: Post as a regular community text post with poll-style formatting,
    using the commentThreads approach on a designated "polls" video, or
    use the YouTube Studio approach via browser automation.
    
    For now, we'll post a poll-formatted comment on the most recent video,
    which still drives engagement through the comments section.
    """
    # Get the channel's most recent video
    url = ("https://www.googleapis.com/youtube/v3/search"
           "?part=snippet&forMine=true&type=video&order=date&maxResults=1")
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read())
    
    if not data.get("items"):
        raise RuntimeError("No videos found on channel")
    
    video_id = data["items"][0]["id"]["videoId"]
    
    # Format poll as an engaging comment
    poll_text = f"\U0001f4ca POLL: {question}\n\n"
    emojis = ["\U0001f170\ufe0f", "\U0001f171\ufe0f", "\U0001f172", "\U0001f173"]
    for i, opt in enumerate(options):
        poll_text += f"{emojis[i]} {opt}\n"
    poll_text += "\nDrop your letter below! \U0001f447"
    
    # Post as a pinned-style comment
    body = json.dumps({
        "snippet": {
            "videoId": video_id,
            "topLevelComment": {
                "snippet": {"textOriginal": poll_text}
            }
        }
    }).encode()
    
    req = urllib.request.Request(
        "https://www.googleapis.com/youtube/v3/commentThreads?part=snippet",
        data=body,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        result = json.loads(resp.read())
    
    return {
        "video_id": video_id,
        "comment_id": result["snippet"]["topLevelComment"]["id"],
        "poll_text": poll_text,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    for key in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"):
        if not os.environ.get(key):
            print(json.dumps({"error": f"{key} not set"}))
            sys.exit(1)

    poll = generate_poll()
    print(f"[post_poll] Question: {poll['question']}", file=sys.stderr, flush=True)
    for i, opt in enumerate(poll["options"]):
        print(f"[post_poll]   {i+1}. {opt}", file=sys.stderr, flush=True)

    if args.dry_run:
        print(json.dumps({"status": "dry_run", "poll": poll}))
        return

    access_token = get_access_token()
    result = post_community_poll(poll["question"], poll["options"], access_token)
    print(f"[post_poll] Posted on video {result['video_id']}: {result['comment_id']}",
          file=sys.stderr, flush=True)

    print(json.dumps({
        "status": "ok",
        "video_id": result["video_id"],
        "comment_id": result["comment_id"],
        "question": poll["question"],
        "options": poll["options"],
    }))


if __name__ == "__main__":
    main()
