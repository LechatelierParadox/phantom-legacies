#!/usr/bin/env python3
"""post_comment.py — Auto-post and pin a first comment on YouTube Shorts
Usage: python3 post_comment.py --video-id <id> --topic "What if..."
Creates a conversation-starter comment and pins it to drive engagement.
"""
import os, sys, json, argparse, urllib.request, urllib.parse, urllib.error

YOUTUBE_CLIENT_ID = os.environ.get("YOUTUBE_CLIENT_ID")
YOUTUBE_CLIENT_SECRET = os.environ.get("YOUTUBE_CLIENT_SECRET")
YOUTUBE_REFRESH_TOKEN = os.environ.get("YOUTUBE_REFRESH_TOKEN")

TOKEN_URL = "https://oauth2.googleapis.com/token"
COMMENTS_URL = "https://www.googleapis.com/youtube/v3/commentThreads?part=snippet"


def get_access_token():
    data = urllib.parse.urlencode({
        "client_id": YOUTUBE_CLIENT_ID,
        "client_secret": YOUTUBE_CLIENT_SECRET,
        "refresh_token": YOUTUBE_REFRESH_TOKEN,
        "grant_type": "refresh_token",
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read())["access_token"]


def generate_comment(topic):
    """Generate an engaging pinned comment using Gemini."""
    GEMINI_KEY = os.environ.get("GEMINI_API_KEY")
    if not GEMINI_KEY:
        return fallback_comment(topic)
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=GEMINI_KEY)

        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=f"""You're the creator of @PhantomLegacies, an alt-history YouTube Shorts channel. Write a pinned first comment for a video about: {topic}

GOAL: Maximize reply count. The comment must be impossible to scroll past without wanting to respond.

FORMAT — pick ONE of these proven structures:
1. BINARY POLL: "🅰️ [Option A] or 🅱️ [Option B]? Reply with A or B 👇"
2. HOT TAKE: State a controversial opinion about the outcome, then "Agree or disagree?"
3. FILL-IN-THE-BLANK: "The real winner would've been _____ because..." 
4. CHALLENGE: "Bet you can't name 3 reasons [X] would actually work 👇"

RULES:
- Max 280 characters total (two parts — see below)
- Sound like a real creator, NOT a corporate account
- Reference the SPECIFIC topic, never generic
- 1-2 emoji max (👇 🅰️ 🅱️ ⚔️ 💀 🔥 — pick what fits)
- No hashtags, no links
- Never say "What do you think?" (lazy)
- The question must have a genuinely debatable answer — no obvious right answer
- STRUCTURE: Line 1 = the engagement question. Line 2 = "Subscribe — the past was never set in stone."
  The subscribe line is ALWAYS included as a second line, separated by a newline.

EXAMPLES:
- "🅰️ Rome adapts and survives or 🅱️ it crumbles within a decade? Reply below 👇\nSubscribe — the past was never set in stone."
- "Hot take: Napoleon would've lost anyway even with 10 more minutes. Agree or disagree?\nSubscribe — the past was never set in stone."
- "Name ONE thing that could've actually stopped this. Bet you can't 💀\nSubscribe — the past was never set in stone."

Return ONLY the comment text (two lines: question + subscribe line), nothing else.""",
            config=types.GenerateContentConfig(temperature=0.9, max_output_tokens=300, thinking_config=types.ThinkingConfig(thinking_budget=0)),
        )
        comment = resp.text.strip().strip('"').strip("'")
        if 10 < len(comment) < 250:
            return comment
    except Exception as e:
        print(f"[post_comment] Gemini failed: {e}", file=sys.stderr, flush=True)
    return fallback_comment(topic)


def fallback_comment(topic):
    """Fallback comment if Gemini fails."""
    return f"🅰️ or 🅱️ — which side wins this one? Reply below 👇\nSubscribe — the past was never set in stone."


def post_comment(video_id, comment_text, access_token):
    """Post a top-level comment on a YouTube video."""
    body = json.dumps({
        "snippet": {
            "videoId": video_id,
            "topLevelComment": {
                "snippet": {
                    "textOriginal": comment_text
                }
            }
        }
    }).encode()

    req = urllib.request.Request(
        COMMENTS_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        result = json.loads(resp.read())
        comment_id = result["snippet"]["topLevelComment"]["id"]
        return comment_id


def pin_comment(comment_id, access_token):
    """Pin a comment using the YouTube comments.setModerationStatus or direct pin."""
    # YouTube Data API doesn't have a direct "pin" endpoint via v3 REST.
    # The workaround is to use the comments.markAsSpam=false + channelId approach,
    # but pinning is only available via YouTube Studio or the undocumented API.
    # For now, we post the comment which appears at the top as the channel owner.
    # Channel-owner comments are naturally prominent.
    print(f"[post_comment] Comment posted (channel owner = appears prominently): {comment_id}", file=sys.stderr, flush=True)
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--video-id", required=True, help="YouTube video ID")
    parser.add_argument("--topic", required=True, help="Video topic for comment generation")
    args = parser.parse_args()

    for key in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"):
        if not os.environ.get(key):
            print(json.dumps({"error": f"{key} not set"}))
            sys.exit(1)

    comment_text = generate_comment(args.topic)
    print(f"[post_comment] Comment: {comment_text}", file=sys.stderr, flush=True)

    access_token = get_access_token()
    comment_id = post_comment(args.video_id, comment_text, access_token)
    pin_comment(comment_id, access_token)

    print(json.dumps({"status": "ok", "comment_id": comment_id, "text": comment_text}))


if __name__ == "__main__":
    main()
