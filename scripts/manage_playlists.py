#!/usr/bin/env python3
"""manage_playlists.py — Manage YouTube playlists by theme.
Usage:
  python3 manage_playlists.py --create-all          (create all themed playlists)
  python3 manage_playlists.py --add --video-id <id> --theme Military
  python3 manage_playlists.py --list                (list existing playlists)
Requires: YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN in env
"""
import os, sys, json, argparse, urllib.request, urllib.parse, urllib.error
from pathlib import Path


# Load .env
_env_file = Path(os.environ.get("ENV_FILE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")))
if _env_file.exists():
    for _line in _env_file.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())
YOUTUBE_CLIENT_ID = os.environ.get("YOUTUBE_CLIENT_ID")
YOUTUBE_CLIENT_SECRET = os.environ.get("YOUTUBE_CLIENT_SECRET")
YOUTUBE_REFRESH_TOKEN = os.environ.get("YOUTUBE_REFRESH_TOKEN")
TOKEN_URL = "https://oauth2.googleapis.com/token"
YT_API = "https://www.googleapis.com/youtube/v3"

# Playlist definitions: theme -> (title, description)
PLAYLISTS = {
    "Military": (
        "⚔️ Military Mondays — Alt-History Battles",
        "What if history's greatest battles had different outcomes? Every Monday, we explore alternate military history."
    ),
    "Science": (
        "🔬 Science Tuesdays — Discoveries That Almost Weren't",
        "What if the world's greatest scientific breakthroughs never happened? Alternate history of science and discovery."
    ),
    "Empire": (
        "👑 Empire Wednesdays — Rise & Fall of Civilizations",
        "What if the world's greatest empires survived or fell differently? Alternate imperial history."
    ),
    "Assassinations & Coups": (
        "🗡️ Assassinations & Coups — Political Violence Reimagined",
        "What if history's most infamous assassinations or coups had different outcomes? Alternate political history."
    ),
    "Wildcard": (
        "🎲 Wildcard — Anything Goes",
        "The wildest what-if scenarios from across all of history. Expect the unexpected."
    ),
    "Technology": (
        "⚙️ Tech Saturdays — Inventions That Changed Everything",
        "What if key technological innovations were never invented — or arrived centuries earlier?"
    ),
    "Revolution": (
        "🔥 Revolution Sundays — Uprisings Reimagined",
        "What if history's greatest revolutions succeeded or failed differently? Alternate revolutionary history."
    ),
}

# Cache file to store playlist IDs
CACHE_FILE = Path(os.environ.get("PLAYLIST_CACHE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "playlist-cache.json")))


def get_access_token():
    data = urllib.parse.urlencode({
        "client_id": YOUTUBE_CLIENT_ID,
        "client_secret": YOUTUBE_CLIENT_SECRET,
        "refresh_token": YOUTUBE_REFRESH_TOKEN,
        "grant_type": "refresh_token",
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read())["access_token"]


def yt_api_get(endpoint, params, token):
    params_str = urllib.parse.urlencode(params)
    url = f"{YT_API}/{endpoint}?{params_str}"
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}",
        "User-Agent": "PhantomLegacies/1.0",
    })
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read())


def yt_api_post(endpoint, body, token, params=None):
    url = f"{YT_API}/{endpoint}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers={
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": "PhantomLegacies/1.0",
    }, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        err = e.read().decode()
        raise RuntimeError(f"YouTube API {endpoint}: {e.code} {err[:300]}")


def load_cache():
    if CACHE_FILE.exists():
        with open(CACHE_FILE) as f:
            return json.load(f)
    return {}


def save_cache(cache):
    with open(CACHE_FILE, "w") as f:
        json.dump(cache, f, indent=2)


def list_playlists(token):
    """List all playlists on the channel."""
    result = yt_api_get("playlists", {"part": "snippet", "mine": "true", "maxResults": 50}, token)
    playlists = []
    for item in result.get("items", []):
        playlists.append({
            "id": item["id"],
            "title": item["snippet"]["title"],
            "count": item.get("contentDetails", {}).get("itemCount", "?"),
        })
    return playlists


def create_playlist(title, description, token):
    """Create a new playlist. Returns playlist ID."""
    body = {
        "snippet": {
            "title": title,
            "description": description,
        },
        "status": {
            "privacyStatus": "public",
        },
    }
    result = yt_api_post("playlists", body, token, params={"part": "snippet,status"})
    return result["id"]


def add_to_playlist(playlist_id, video_id, token):
    """Add a video to a playlist."""
    body = {
        "snippet": {
            "playlistId": playlist_id,
            "resourceId": {
                "kind": "youtube#video",
                "videoId": video_id,
            },
        },
    }
    result = yt_api_post("playlistItems", body, token, params={"part": "snippet"})
    return result.get("id")


def create_all_playlists(token):
    """Create all themed playlists (skip if already exist)."""
    cache = load_cache()
    existing = list_playlists(token)
    existing_titles = {p["title"]: p["id"] for p in existing}

    created = 0
    for theme, (title, desc) in PLAYLISTS.items():
        if theme in cache:
            print(f"[playlists] Skip (cached): {theme} -> {cache[theme]}", file=sys.stderr, flush=True)
            continue
        if title in existing_titles:
            cache[theme] = existing_titles[title]
            print(f"[playlists] Found existing: {theme} -> {cache[theme]}", file=sys.stderr, flush=True)
            continue

        try:
            pid = create_playlist(title, desc, token)
            cache[theme] = pid
            print(f"[playlists] Created: {theme} -> {pid}", file=sys.stderr, flush=True)
            created += 1
        except Exception as e:
            print(f"[playlists] Failed {theme}: {e}", file=sys.stderr, flush=True)

    save_cache(cache)
    print(json.dumps({"status": "ok", "created": created, "total": len(cache), "cache": cache}))


def add_video(video_id, theme, token):
    """Add a video to the appropriate themed playlist."""
    cache = load_cache()

    # Resolve theme to playlist ID
    playlist_id = cache.get(theme)


    if not playlist_id:
        print(f"[playlists] No playlist for theme {theme}. Run --create-all first.",
              file=sys.stderr, flush=True)
        print(json.dumps({"error": f"No playlist for theme: {theme}"}))
        sys.exit(1)

    try:
        item_id = add_to_playlist(playlist_id, video_id, token)
        print(f"[playlists] Added {video_id} to {theme} ({playlist_id})", file=sys.stderr, flush=True)
        print(json.dumps({"status": "ok", "video_id": video_id, "playlist_id": playlist_id, "theme": theme}))
    except Exception as e:
        print(f"[playlists] Failed to add {video_id}: {e}", file=sys.stderr, flush=True)
        print(json.dumps({"error": str(e)}))
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--create-all", action="store_true", help="Create all themed playlists")
    parser.add_argument("--add", action="store_true", help="Add video to playlist")
    parser.add_argument("--list", action="store_true", help="List existing playlists")
    parser.add_argument("--video-id", help="YouTube video ID to add")
    parser.add_argument("--theme", default="Wildcard", help="Theme for playlist assignment")
    args = parser.parse_args()

    if not all([YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN]):
        print(json.dumps({"error": "YouTube OAuth credentials not set"}))
        sys.exit(1)

    token = get_access_token()

    if args.create_all:
        create_all_playlists(token)
    elif args.list:
        playlists = list_playlists(token)
        for p in playlists:
            print(f"  {p['title']} ({p['id']})", file=sys.stderr, flush=True)
        print(json.dumps({"playlists": playlists}))
    elif args.add:
        if not args.video_id:
            print("Error: --video-id required with --add")
            sys.exit(1)
        add_video(args.video_id, args.theme, token)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
