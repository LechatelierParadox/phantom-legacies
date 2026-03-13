#!/usr/bin/env python3
"""upload_tiktok.py — Upload reel to TikTok via Content Publishing API
Usage: python3 upload_tiktok.py --job-id <id> [--caption "..."] [--render-url "..."]

Requires TIKTOK_ACCESS_TOKEN in .env
TikTok Content Publishing API: https://developers.tiktok.com/doc/content-publishing-api-reference-direct-post
"""
import os, sys, json, argparse, urllib.request, urllib.error, time
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
JOBS_BASE = Path(os.environ.get('JOBS_DIR', 'public/jobs'))
RENDERS_DIR = Path("/renders")

# Load .env
env_file = Path(os.environ.get("ENV_FILE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")))
if env_file.exists():
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

TIKTOK_TOKEN = os.environ.get("TIKTOK_ACCESS_TOKEN", "")
TIKTOK_API_BASE = "https://open.tiktokapis.com"


def tiktok_api(endpoint, data, method="POST"):
    """Make a TikTok API request."""
    url = f"{TIKTOK_API_BASE}{endpoint}"
    payload = json.dumps(data).encode()
    req = urllib.request.Request(url, data=payload, headers={
        "Authorization": f"Bearer {TIKTOK_TOKEN}",
        "Content-Type": "application/json; charset=UTF-8",
        "User-Agent": "PhantomLegacies/1.0",
    }, method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def upload_video(render_file, caption, hashtags=None):
    """Upload video to TikTok using direct post (pull from URL not supported for <60s).
    
    Flow:
    1. Call /v2/post/publish/video/init/ to get upload URL
    2. PUT video bytes to upload URL
    3. Return publish_id for status checking
    """
    if not TIKTOK_TOKEN:
        raise RuntimeError("TIKTOK_ACCESS_TOKEN not set in .env")

    # Build caption with hashtags
    full_caption = caption or ""
    if hashtags:
        tag_str = " ".join(h if h.startswith("#") else f"#{h}" for h in hashtags)
        full_caption = f"{full_caption}\n\n{tag_str}".strip()
    
    # Truncate to TikTok's 2200 char limit
    if len(full_caption) > 2200:
        full_caption = full_caption[:2197] + "..."

    # Get file size
    file_size = os.path.getsize(render_file)
    print(f"[tiktok] Video: {render_file} ({file_size / 1024 / 1024:.1f}MB)", file=sys.stderr, flush=True)

    # Step 1: Init upload
    init_data = {
        "post_info": {
            "title": full_caption[:150],  # Title max 150 chars
            "privacy_level": "PUBLIC_TO_EVERYONE",
            "disable_duet": False,
            "disable_comment": False,
            "disable_stitch": False,
            "video_cover_timestamp_ms": 1000,  # 1s into video for thumbnail
        },
        "source_info": {
            "source": "FILE_UPLOAD",
            "video_size": file_size,
            "chunk_size": file_size,  # Single chunk for <60s videos
            "total_chunk_count": 1,
        }
    }

    print(f"[tiktok] Initializing upload...", file=sys.stderr, flush=True)
    init_resp = tiktok_api("/v2/post/publish/video/init/", init_data)
    
    if init_resp.get("error", {}).get("code") != "ok":
        error_msg = init_resp.get("error", {}).get("message", "Unknown error")
        raise RuntimeError(f"TikTok init failed: {error_msg}")

    upload_url = init_resp["data"]["upload_url"]
    publish_id = init_resp["data"]["publish_id"]
    print(f"[tiktok] Upload URL received, publish_id: {publish_id}", file=sys.stderr, flush=True)

    # Step 2: Upload video file
    with open(render_file, "rb") as f:
        video_data = f.read()

    upload_req = urllib.request.Request(upload_url, data=video_data, headers={
        "Content-Type": "video/mp4",
        "Content-Length": str(file_size),
        "Content-Range": f"bytes 0-{file_size - 1}/{file_size}",
    }, method="PUT")

    print(f"[tiktok] Uploading video ({file_size / 1024 / 1024:.1f}MB)...", file=sys.stderr, flush=True)
    with urllib.request.urlopen(upload_req, timeout=120) as resp:
        upload_status = resp.status
        print(f"[tiktok] Upload response: {upload_status}", file=sys.stderr, flush=True)

    # Step 3: Check publish status (poll a few times)
    for attempt in range(5):
        time.sleep(3)
        try:
            status_resp = tiktok_api("/v2/post/publish/status/fetch/", {
                "publish_id": publish_id
            })
            status = status_resp.get("data", {}).get("status", "PROCESSING")
            print(f"[tiktok] Publish status: {status} (attempt {attempt + 1})", file=sys.stderr, flush=True)
            if status == "PUBLISH_COMPLETE":
                return {
                    "publish_id": publish_id,
                    "status": "published",
                }
            elif status in ("FAILED", "PUBLISH_FAILED"):
                fail_reason = status_resp.get("data", {}).get("fail_reason", "unknown")
                raise RuntimeError(f"TikTok publish failed: {fail_reason}")
        except urllib.error.HTTPError:
            pass  # Status check can fail while processing

    # Return even if still processing (async completion)
    return {
        "publish_id": publish_id,
        "status": "processing",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--caption", default=None)
    parser.add_argument("--render-url", default=None)
    args = parser.parse_args()

    job_dir = JOBS_BASE / args.job_id
    script_path = job_dir / "script.json"

    # Load script data
    if script_path.exists():
        with open(script_path) as f:
            script = json.load(f)
    else:
        script = {}

    # Build caption
    caption = args.caption or script.get("instagram_caption", script.get("topic", ""))
    hashtags = script.get("hashtags", [])

    # Find render file
    render_file = None
    for pattern in [f"render-*.mp4"]:
        for f in sorted(RENDERS_DIR.glob(pattern), key=os.path.getmtime, reverse=True):
            render_file = str(f)
            break
    
    # Also check job dir for render reference
    if not render_file:
        # Try to find from render URL
        if args.render_url:
            fname = args.render_url.rstrip("/").split("/")[-1]
            candidate = RENDERS_DIR / fname
            if candidate.exists():
                render_file = str(candidate)

    if not render_file or not os.path.exists(render_file):
        print(json.dumps({"status": "error", "error": "No render file found"}))
        sys.exit(1)

    try:
        result = upload_video(render_file, caption, hashtags)
        print(json.dumps({"status": "ok", **result}))
    except Exception as e:
        print(f"[tiktok] Error: {e}", file=sys.stderr, flush=True)
        print(json.dumps({"status": "error", "error": str(e)}))
        sys.exit(1)


if __name__ == "__main__":
    main()
