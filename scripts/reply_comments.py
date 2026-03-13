#!/usr/bin/env python3
"""reply_comments.py — Auto-reply to YouTube comments for engagement
Usage: python3 reply_comments.py [--max-replies 10] [--dry-run]
       python3 reply_comments.py --pin-question [--dry-run]
Cron: daily at 20:00 UTC — replies to new comments from the last 24 hours.
YouTube algorithm rewards creator replies — doubles comment count + signals active channel.
"""
import os, sys, json, argparse, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timedelta, timezone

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


def yt_api(url, access_token, method="GET", body=None):
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(url, data=data, headers={
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "User-Agent": "PhantomLegacies/1.0",
    }, method=method)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read())


def get_channel_id(access_token):
    data = yt_api("https://www.googleapis.com/youtube/v3/channels?part=id&mine=true", access_token)
    return data["items"][0]["id"]


def get_recent_comments(channel_id, access_token, since_hours=24):
    """Get comments on channel videos from the last N hours (excludes own comments)."""
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=since_hours)).isoformat()
    url = (f"https://www.googleapis.com/youtube/v3/commentThreads"
           f"?part=snippet&allThreadsRelatedToChannelId={channel_id}"
           f"&maxResults=50&order=time&moderationStatus=published")
    data = yt_api(url, access_token)

    comments = []
    for item in data.get("items", []):
        snippet = item["snippet"]["topLevelComment"]["snippet"]
        published = snippet.get("publishedAt", "")
        author_channel = snippet.get("authorChannelId", {}).get("value", "")

        # Skip own comments and old comments
        if author_channel == channel_id:
            continue
        if published < cutoff:
            continue

        # Skip if already replied to
        reply_count = item["snippet"].get("totalReplyCount", 0)

        comments.append({
            "comment_id": item["snippet"]["topLevelComment"]["id"],
            "thread_id": item["id"],
            "video_id": snippet["videoId"],
            "author": snippet.get("authorDisplayName", ""),
            "text": snippet.get("textDisplay", ""),
            "published": published,
            "has_replies": reply_count > 0,
        })

    return comments


def generate_reply(comment_text, author_name):
    """Generate a short, human reply using Gemini."""
    if not GEMINI_KEY:
        return fallback_reply(author_name)
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=GEMINI_KEY)

        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=f"""You run @PhantomLegacies, an alt-history YouTube Shorts channel.
Reply to this viewer comment in 1-2 SHORT sentences (max 150 chars).

Comment by {author_name}: "{comment_text}"

Rules:
- Sound like a real person, warm but brief
- Ask a follow-up question OR validate their opinion
- Use 1 emoji max
- NEVER use hashtags
- NEVER be generic like "Thanks for watching!"
- If they picked a side (A or B), acknowledge it specifically

Return ONLY the reply text.""",
            config=types.GenerateContentConfig(temperature=0.9, max_output_tokens=80),
        )
        reply = resp.text.strip().strip('"').strip("'")
        if 5 < len(reply) < 200:
            return reply
    except Exception as e:
        print(f"[reply_comments] Gemini failed: {e}", file=sys.stderr)
    return fallback_reply(author_name)


def fallback_reply(author_name):
    import random
    replies = [
        f"Great take {author_name}! What alt-history topic should we cover next? \U0001f914",
        f"Love this perspective! Would you have done anything differently? \U0001f525",
        f"Solid point! History is wild when you think about it differently \U0001f4a1",
        f"That's exactly what makes this scenario so fascinating! More coming soon \U0001f3ac",
    ]
    return random.choice(replies)


def post_reply(thread_id, reply_text, access_token):
    """Post a reply to a comment thread."""
    body = {
        "snippet": {
            "parentId": thread_id,
            "textOriginal": reply_text
        }
    }
    url = "https://www.googleapis.com/youtube/v3/comments?part=snippet"
    # For replies, parentId should be the top-level comment ID, not the thread ID
    result = yt_api(url, access_token, method="POST", body=body)
    return result.get("id", "")


# ---------------------------------------------------------------------------
# Engagement question feature (post creator top-level comment for pinning)
# ---------------------------------------------------------------------------

def get_recent_videos(channel_id, access_token, days=7):
    """Get channel's videos from the last N days."""
    published_after = (datetime.now(timezone.utc) - timedelta(days=days)).strftime('%Y-%m-%dT%H:%M:%SZ')
    url = (f"https://www.googleapis.com/youtube/v3/search"
           f"?part=snippet&channelId={channel_id}&type=video"
           f"&publishedAfter={published_after}&maxResults=20&order=date")
    data = yt_api(url, access_token)
    videos = []
    for item in data.get("items", []):
        videos.append({
            "video_id": item["id"]["videoId"],
            "title": item["snippet"]["title"],
            "published": item["snippet"]["publishedAt"],
        })
    return videos


def has_creator_comment(video_id, channel_id, access_token):
    """Check if the creator has already posted a top-level comment on this video."""
    url = (f"https://www.googleapis.com/youtube/v3/commentThreads"
           f"?part=snippet&videoId={video_id}&maxResults=100")
    try:
        data = yt_api(url, access_token)
        for item in data.get("items", []):
            author_channel = (item["snippet"]["topLevelComment"]["snippet"]
                              .get("authorChannelId", {}).get("value", ""))
            if author_channel == channel_id:
                return True
    except Exception:
        pass
    return False


def generate_pin_question(video_title):
    """Generate an engagement question for pinning."""
    if not GEMINI_KEY:
        return "What do you think would've happened differently? Drop your theory below! \U0001f447"
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=GEMINI_KEY)
        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=f"""You run @PhantomLegacies, an alt-history YouTube Shorts channel.
This video's title: "{video_title}"

Write a SHORT (1-2 sentences, max 200 chars) engagement question to post as a pinned comment.
The question should ask viewers to pick a side, share their theory, or debate an outcome.
Use 1 emoji. Be specific to the topic, not generic.

Return ONLY the comment text.""",
            config=types.GenerateContentConfig(temperature=0.9, max_output_tokens=80),
        )
        q = resp.text.strip().strip('"').strip("'")
        if 10 < len(q) < 250:
            return q
    except Exception as e:
        print(f"[reply_comments] Pin question generation failed: {e}", file=sys.stderr)
    return "What do you think would've happened differently? Drop your theory below! \U0001f447"


def post_top_level_comment(video_id, text, access_token):
    """Post a top-level comment on a video."""
    body = {
        "snippet": {
            "videoId": video_id,
            "topLevelComment": {
                "snippet": {
                    "textOriginal": text
                }
            }
        }
    }
    url = "https://www.googleapis.com/youtube/v3/commentThreads?part=snippet"
    result = yt_api(url, access_token, method="POST", body=body)
    return result.get("id", "")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-replies", type=int, default=10, help="Max replies per run")
    parser.add_argument("--since-hours", type=int, default=25, help="Look back N hours")
    parser.add_argument("--dry-run", action="store_true", help="Print replies without posting")
    parser.add_argument("--pin-question", action="store_true",
                        help="Post engagement questions on recent videos (for manual pinning)")
    parser.add_argument("--pin-days", type=int, default=7,
                        help="Look back N days for videos needing engagement questions")
    parser.add_argument("--skip-replies", action="store_true",
                        help="Skip comment replies, only run engagement questions")
    args = parser.parse_args()

    for key in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"):
        if not os.environ.get(key):
            print(json.dumps({"error": f"{key} not set"}))
            sys.exit(1)

    access_token = get_access_token()
    channel_id = get_channel_id(access_token)
    print(f"[reply_comments] Channel: {channel_id}", file=sys.stderr, flush=True)

    # --- Phase 1: Reply to viewer comments ---
    replied = 0
    total_comments = 0
    unreplied_count = 0

    if not args.skip_replies:
        comments = get_recent_comments(channel_id, access_token, since_hours=args.since_hours)
        unreplied = [c for c in comments if not c["has_replies"]]
        total_comments = len(comments)
        unreplied_count = len(unreplied)
        print(f"[reply_comments] Found {total_comments} recent comments, {unreplied_count} unreplied",
              file=sys.stderr, flush=True)

        for comment in unreplied[:args.max_replies]:
            reply_text = generate_reply(comment["text"], comment["author"])
            print(f"[reply_comments] @{comment['author']}: {comment['text'][:60]}",
                  file=sys.stderr, flush=True)
            print(f"[reply_comments] \u2192 {reply_text}", file=sys.stderr, flush=True)

            if not args.dry_run:
                try:
                    reply_id = post_reply(comment["comment_id"], reply_text, access_token)
                    replied += 1
                    print(f"[reply_comments] Posted reply: {reply_id}", file=sys.stderr, flush=True)
                except Exception as e:
                    print(f"[reply_comments] Reply failed: {e}", file=sys.stderr, flush=True)
            else:
                replied += 1

    # --- Phase 2: Post engagement questions on recent videos ---
    pinned_questions = 0

    if args.pin_question or not args.skip_replies:
        # Run engagement questions after replies (or standalone with --pin-question)
        print(f"[reply_comments] Checking for videos needing engagement questions...",
              file=sys.stderr, flush=True)
        recent_videos = get_recent_videos(channel_id, access_token, days=args.pin_days)
        print(f"[reply_comments] Found {len(recent_videos)} videos from last {args.pin_days} days",
              file=sys.stderr, flush=True)

        for video in recent_videos:
            if has_creator_comment(video["video_id"], channel_id, access_token):
                print(f"[reply_comments] Already has creator comment: {video['title'][:40]}",
                      file=sys.stderr, flush=True)
                continue

            question = generate_pin_question(video["title"])
            print(f"[reply_comments] Posting question on '{video['title'][:40]}': {question[:60]}...",
                  file=sys.stderr, flush=True)

            if not args.dry_run:
                try:
                    comment_id = post_top_level_comment(video["video_id"], question, access_token)
                    pinned_questions += 1
                    print(f"[reply_comments] Posted engagement comment: {comment_id}",
                          file=sys.stderr, flush=True)
                except Exception as e:
                    print(f"[reply_comments] Engagement comment failed: {e}",
                          file=sys.stderr, flush=True)
            else:
                pinned_questions += 1

    print(json.dumps({
        "status": "ok",
        "total_comments": total_comments,
        "unreplied": unreplied_count,
        "replied": replied,
        "pinned_questions": pinned_questions,
        "dry_run": args.dry_run,
    }))


if __name__ == "__main__":
    main()
