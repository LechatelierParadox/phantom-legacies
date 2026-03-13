#!/usr/bin/env python3
"""upload_youtube.py — Upload rendered reel to YouTube Shorts
Usage:
  First time: python3 upload_youtube.py --auth
  Normal:     python3 upload_youtube.py --job-id <id>
Requires: YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN in env
One-time setup: Create OAuth credentials in Google Cloud Console → YouTube Data API v3
"""
import os, sys, json, argparse, urllib.request, urllib.parse, urllib.error
from pathlib import Path

YOUTUBE_CLIENT_ID = os.environ.get('YOUTUBE_CLIENT_ID')
YOUTUBE_CLIENT_SECRET = os.environ.get('YOUTUBE_CLIENT_SECRET')
YOUTUBE_REFRESH_TOKEN = os.environ.get('YOUTUBE_REFRESH_TOKEN')

TOKEN_URL = 'https://oauth2.googleapis.com/token'
UPLOAD_URL = 'https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status'
AUTH_URL = 'https://accounts.google.com/o/oauth2/v2/auth'
SCOPE = 'https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.force-ssl'
REDIRECT_URI = 'http://localhost'

# Render search paths — /renders/ is the current Docker bind mount
RENDER_SEARCH_PATHS = [Path(os.environ.get('RENDERS_DIR', '/renders'))]


def get_access_token():
    """Exchange refresh token for access token."""
    data = urllib.parse.urlencode({
        'client_id': YOUTUBE_CLIENT_ID,
        'client_secret': YOUTUBE_CLIENT_SECRET,
        'refresh_token': YOUTUBE_REFRESH_TOKEN,
        'grant_type': 'refresh_token',
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=data, headers={'Content-Type': 'application/x-www-form-urlencoded'})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read())['access_token']
    except urllib.error.HTTPError as e:
        err = e.read().decode()
        print(json.dumps({'error': f'Token refresh failed: {err[:200]}'}))
        sys.exit(1)


def run_auth_flow():
    """One-time OAuth authorization code flow to get refresh token."""
    if not YOUTUBE_CLIENT_ID or not YOUTUBE_CLIENT_SECRET:
        print("Error: YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET must be set in .env")
        sys.exit(1)

    auth_params = urllib.parse.urlencode({
        'client_id': YOUTUBE_CLIENT_ID,
        'redirect_uri': REDIRECT_URI,
        'response_type': 'code',
        'scope': SCOPE,
        'access_type': 'offline',
        'prompt': 'consent',
    })
    auth_url = f'{AUTH_URL}?{auth_params}'

    print()
    print('=' * 60)
    print('YouTube Authorization Required')
    print('=' * 60)
    print()
    print('Open this URL in your browser:')
    print()
    print(auth_url)
    print()
    print('After authorizing, your browser will redirect to localhost.')
    print('Since this is a remote server, that page will fail to load.')
    print('Copy the FULL URL from your browser address bar and paste it below.')
    print()

    manual = input('Paste the redirect URL here: ').strip()

    auth_code = None
    if 'code=' in manual:
        parsed = urllib.parse.parse_qs(urllib.parse.urlparse(manual).query)
        auth_code = parsed.get('code', [None])[0]
    elif manual:
        auth_code = manual

    if not auth_code:
        print('No authorization code received. Run again.')
        sys.exit(1)

    # Exchange auth code for tokens
    token_data = urllib.parse.urlencode({
        'client_id': YOUTUBE_CLIENT_ID,
        'client_secret': YOUTUBE_CLIENT_SECRET,
        'code': auth_code,
        'grant_type': 'authorization_code',
        'redirect_uri': REDIRECT_URI,
    }).encode()
    req = urllib.request.Request(
        TOKEN_URL,
        data=token_data,
        headers={'Content-Type': 'application/x-www-form-urlencoded'},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            tokens = json.loads(resp.read())
            if 'refresh_token' in tokens:
                print()
                print('Authorized! Add this to your .env:')
                print(f"YOUTUBE_REFRESH_TOKEN={tokens['refresh_token']}")
                return
            else:
                print(f'Error: No refresh_token in response: {tokens}')
                sys.exit(1)
    except urllib.error.HTTPError as e:
        err = e.read().decode()
        print(f'Token exchange failed: {err}')
        sys.exit(1)


def transcript_to_srt(words):
    """Convert word-level transcript to SRT format."""
    if not words:
        return None
    lines = []
    chunk_size = 8  # words per subtitle line
    idx = 1
    for i in range(0, len(words), chunk_size):
        chunk = words[i:i + chunk_size]
        start_ms = chunk[0]['startMs']
        end_ms = chunk[-1]['endMs']
        text = ' '.join(w['word'] for w in chunk)

        def ms_to_srt(ms):
            s, ms_r = divmod(ms, 1000)
            m, s = divmod(s, 60)
            h, m = divmod(m, 60)
            return f'{h:02d}:{m:02d}:{s:02d},{ms_r:03d}'

        lines.append(f'{idx}')
        lines.append(f'{ms_to_srt(start_ms)} --> {ms_to_srt(end_ms)}')
        lines.append(text)
        lines.append('')
        idx += 1
    return '\n'.join(lines)


def upload_captions(video_id, srt_content, access_token):
    """Upload SRT captions to suppress YouTube auto-captions."""
    # Multipart upload: metadata + SRT body
    boundary = '----CaptionBoundary'
    metadata = json.dumps({
        'snippet': {
            'videoId': video_id,
            'language': 'en',
            'name': 'English',
        }
    })
    body_parts = [
        f'--{boundary}',
        'Content-Type: application/json; charset=UTF-8',
        '',
        metadata,
        f'--{boundary}',
        'Content-Type: application/x-subrip',
        '',
        srt_content,
        f'--{boundary}--',
    ]
    body = '\r\n'.join(body_parts).encode('utf-8')

    req = urllib.request.Request(
        'https://www.googleapis.com/upload/youtube/v3/captions?uploadType=multipart&part=snippet',
        data=body,
        headers={
            'Authorization': f'Bearer {access_token}',
            'Content-Type': f'multipart/related; boundary={boundary}',
            'Content-Length': str(len(body)),
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read())
            print(f"[upload_youtube] Captions uploaded: {result.get('id', 'ok')}", file=sys.stderr, flush=True)
            return True
    except urllib.error.HTTPError as e:
        err = e.read().decode()
        print(f"[upload_youtube] Caption upload failed (non-fatal): {err[:200]}", file=sys.stderr, flush=True)
        return False


def find_render(job_id, script_data):
    """Find render MP4 — checks RENDERS_DIR env var (default: /renders)."""
    render_url = script_data.get('render_url', '')
    if render_url:
        fname = Path(render_url).name
        for base in RENDER_SEARCH_PATHS:
            candidate = base / fname
            if candidate.exists():
                return candidate

    # Fallback: glob search across all render directories
    for renders_dir in RENDER_SEARCH_PATHS:
        if not renders_dir.exists():
            continue
        for f in sorted(renders_dir.glob('*.mp4'), key=lambda p: p.stat().st_mtime, reverse=True):
            if job_id in f.name:
                return f

    return None


def upload_video(video_path, title, description, tags, access_token):
    """Resumable upload to YouTube."""
    file_size = os.path.getsize(video_path)

    metadata = json.dumps({
        'snippet': {
            'title': title[:100],
            'description': description[:5000],
            'tags': tags[:500],
            'categoryId': '27',  # Education
            'defaultLanguage': 'en',
        },
        'status': {
            'privacyStatus': 'public',  # Auto-publish as public Short
            'selfDeclaredMadeForKids': False,
        },
    }).encode()

    # Initiate resumable upload
    req = urllib.request.Request(
        UPLOAD_URL,
        data=metadata,
        headers={
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/json',
            'X-Upload-Content-Type': 'video/mp4',
            'X-Upload-Content-Length': str(file_size),
        },
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        upload_uri = resp.headers['Location']

    print(f"[upload_youtube] Uploading {file_size // 1024}KB to YouTube...", file=sys.stderr, flush=True)

    # Upload file in chunks
    chunk_size = 5 * 1024 * 1024  # 5MB
    offset = 0
    with open(video_path, 'rb') as f:
        while offset < file_size:
            chunk = f.read(chunk_size)
            end = offset + len(chunk) - 1
            headers = {
                'Authorization': f'Bearer {access_token}',
                'Content-Type': 'video/mp4',
                'Content-Range': f'bytes {offset}-{end}/{file_size}',
                'Content-Length': str(len(chunk)),
            }
            req = urllib.request.Request(upload_uri, data=chunk, headers=headers, method='PUT')
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    if resp.status in (200, 201):
                        result = json.loads(resp.read())
                        return result['id']
                    offset += len(chunk)
                    pct = int(offset / file_size * 100)
                    print(f"[upload_youtube] {pct}% uploaded", file=sys.stderr, flush=True)
            except urllib.error.HTTPError as e:
                if e.code == 308:  # Resume Incomplete — normal for chunked upload
                    range_hdr = e.headers.get('Range', f'bytes=0-{offset-1}')
                    offset = int(range_hdr.split('-')[1]) + 1
                else:
                    err = e.read().decode()
                    print(json.dumps({'error': f'Upload error {e.code}: {err[:300]}'}))
                    sys.exit(1)

    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--job-id', help='Job ID to upload')
    parser.add_argument('--auth', action='store_true', help='Run one-time OAuth setup')
    args = parser.parse_args()

    if args.auth:
        run_auth_flow()
        return

    if not args.job_id:
        print(json.dumps({'error': '--job-id required (or --auth for first-time setup)'}))
        sys.exit(1)

    for key in ('YOUTUBE_CLIENT_ID', 'YOUTUBE_CLIENT_SECRET', 'YOUTUBE_REFRESH_TOKEN'):
        if not os.environ.get(key):
            print(json.dumps({'error': f'{key} not set. Run with --auth first.'}))
            sys.exit(1)

    job_dir = Path(f'public/jobs/{args.job_id}')
    if not job_dir.exists():
        print(json.dumps({'error': f'Job directory not found: {job_dir}'}))
        sys.exit(1)

    # Read script and caption data first (script.json has render_url)
    caption_path = job_dir / 'caption.json'
    script_path = job_dir / 'script.json'

    caption_data = {}
    if caption_path.exists():
        with open(caption_path) as f:
            caption_data = json.load(f)

    script_data = {}
    if script_path.exists():
        with open(script_path) as f:
            script_data = json.load(f)

    # Find render output
    video_path = find_render(args.job_id, script_data)

    if not video_path:
        print(json.dumps({'error': f'No render MP4 found for job {args.job_id}'}))
        sys.exit(1)

    hook = script_data.get('hook', {}).get('text', args.job_id)
    short_title = script_data.get('short_title', '')
    topic = script_data.get('topic', '')
    ig_caption = caption_data.get('instagram_caption', '')
    hashtags = caption_data.get('hashtags', script_data.get('hashtags', []))

    # Title priority: short_title (gen_script.py) > hook text (truncated)
    if short_title and len(short_title) <= 70:
        yt_title = short_title
    else:
        # Fallback to hook, trimmed to ~60 chars at word boundary
        if len(hook) > 60:
            yt_title = hook[:57].rsplit(' ', 1)[0] + '...'
        else:
            yt_title = hook

    # Build premium YouTube description
    yt_description_custom = caption_data.get('youtube_description', '')
    vo_script = script_data.get('voiceover', {}).get('script', '')

    # Hashtags: first 3 topic-specific go in description body, rest at bottom
    topic_tags = [h for h in hashtags if h.lower() not in ('#alternatehistory', '#whatif', '#historyshorts', '#didyouknow', '#mindblown', '#historyfacts', '#historynerd', '#knowledgebomb')][:3]
    discovery_tags = ['#AlternateHistory', '#WhatIf', '#HistoryShorts']

    if yt_description_custom:
        desc_body = yt_description_custom
    elif vo_script:
        # Use first sentence of VO as teaser
        first_sentence = vo_script.split('.')[0].strip() + '.'
        desc_body = first_sentence
    else:
        desc_body = ig_caption

    yt_description = f"""{desc_body}

👇 Drop your answer in the comments
🔔 Subscribe @PhantomLegacies for daily what-if scenarios

{' '.join(topic_tags)}
{' '.join(discovery_tags)} #Shorts"""

    yt_tags = list(set([h.lstrip('#') for h in hashtags] + ['AlternateHistory', 'WhatIf', 'HistoryShorts', 'Shorts', 'History']))

    print(f"[upload_youtube] Job: {args.job_id}", file=sys.stderr, flush=True)
    print(f"[upload_youtube] Video: {video_path}", file=sys.stderr, flush=True)
    print(f"[upload_youtube] Title: {yt_title}", file=sys.stderr, flush=True)

    access_token = get_access_token()
    video_id = upload_video(str(video_path), yt_title, yt_description, yt_tags, access_token)

    if video_id:
        yt_url = f'https://youtube.com/shorts/{video_id}'
        print(f"[upload_youtube] Uploaded: {yt_url}", file=sys.stderr, flush=True)

        # Captions are burned into the render via KaraokeCaptions component.
        # Do NOT upload SRT — it creates double captions on YouTube.
        caption_uploaded = False

        print(json.dumps({'status': 'ok', 'video_id': video_id, 'url': yt_url, 'privacy': 'public', 'captions': caption_uploaded}))
    else:
        print(json.dumps({'error': 'Upload completed but no video_id returned'}))
        sys.exit(1)


if __name__ == '__main__':
    main()
