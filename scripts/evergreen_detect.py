#!/usr/bin/env python3
"""evergreen_detect.py — Identify top-performing reels for re-upload/remix.

Scores all published reels by engagement, identifies evergreen content worth
re-posting with fresh visuals or hooks. Posts recommendations to Discord.

Usage:
  python3 evergreen_detect.py [--top 5] [--min-age 7] [--dry-run]

Cron: 0 9 * * 1  (Monday 9am — weekly alongside morning_topics)

Requires: NOTION_TOKEN, NOTION_DB_ID in env
Optional: DISCORD_PHANTOM_RENDERS_WEBHOOK, YOUTUBE_CLIENT_ID/SECRET/REFRESH_TOKEN
"""
import os, sys, json, argparse, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone, timedelta
from pathlib import Path

# Load .env
env_file = Path(os.environ.get("ENV_FILE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")))
if env_file.exists():
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

NOTION_TOKEN = os.environ.get('NOTION_TOKEN')
NOTION_DB_ID = os.environ.get('NOTION_DB_ID')
DISCORD_WEBHOOK = os.environ.get('DISCORD_PHANTOM_RENDERS_WEBHOOK')
YT_CLIENT_ID = os.environ.get('YOUTUBE_CLIENT_ID')
YT_CLIENT_SECRET = os.environ.get('YOUTUBE_CLIENT_SECRET')
YT_REFRESH_TOKEN = os.environ.get('YOUTUBE_REFRESH_TOKEN')


# ── Notion helpers (shared pattern with check_insights.py) ───────────────────

def notion_headers():
    return {
        'Authorization': f'Bearer {NOTION_TOKEN}',
        'Notion-Version': '2022-06-28',
        'Content-Type': 'application/json',
    }

def notion_request(method, path, payload=None):
    url = f'https://api.notion.com/v1/{path}'
    data = json.dumps(payload).encode() if payload else None
    req = urllib.request.Request(url, data=data, headers=notion_headers(), method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())

def query_all_notion_reels():
    all_rows = []
    has_more = True
    start_cursor = None
    while has_more:
        payload = {'page_size': 100}
        if start_cursor:
            payload['start_cursor'] = start_cursor
        data = notion_request('POST', f'databases/{NOTION_DB_ID}/query', payload)
        all_rows.extend(data.get('results', []))
        has_more = data.get('has_more', False)
        start_cursor = data.get('next_cursor')
    return all_rows

def parse_notion_row(row):
    props = row.get('properties', {})
    def get_text(prop_name):
        p = props.get(prop_name, {})
        if p.get('type') == 'title':
            items = p.get('title', [])
            return items[0].get('plain_text', '') if items else ''
        if p.get('type') == 'rich_text':
            items = p.get('rich_text', [])
            return items[0].get('plain_text', '') if items else ''
        if p.get('type') == 'url':
            return p.get('url') or ''
        return ''
    def get_number(prop_name):
        p = props.get(prop_name, {})
        return p.get('number') or 0
    def get_select(prop_name):
        p = props.get(prop_name, {})
        sel = p.get('select')
        return sel.get('name', '') if sel else ''
    return {
        'page_id': row['id'],
        'topic': get_text('Topic'),
        'status': get_select('Status'),
        'theme': get_select('Theme'),
        'hook_style': get_select('Hook Style'),
        'youtube_url': get_text('YouTube URL'),
        'ig_url': get_text('IG URL'),
        'plays': get_number('Plays'),
        'likes': get_number('Likes'),
        'saves': get_number('Saves'),
        'reach': get_number('Reach'),
        'yt_views': get_number('YT Views'),
        'created': row.get('created_time', ''),
    }


# ── YouTube API (read-only, API key or OAuth) ───────────────────────────────

def get_youtube_access_token():
    data = urllib.parse.urlencode({
        'client_id': YT_CLIENT_ID,
        'client_secret': YT_CLIENT_SECRET,
        'refresh_token': YT_REFRESH_TOKEN,
        'grant_type': 'refresh_token',
    }).encode()
    req = urllib.request.Request(
        'https://oauth2.googleapis.com/token',
        data=data,
        headers={'Content-Type': 'application/x-www-form-urlencoded'},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read())['access_token']

def get_youtube_views(video_ids, access_token):
    """Batch-fetch view counts. Returns {video_id: views}."""
    results = {}
    batch_size = 50
    for i in range(0, len(video_ids), batch_size):
        batch = video_ids[i:i+batch_size]
        ids_str = ','.join(batch)
        url = f'https://www.googleapis.com/youtube/v3/videos?part=statistics&id={ids_str}'
        req = urllib.request.Request(url, headers={'Authorization': f'Bearer {access_token}'})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
        for item in data.get('items', []):
            vid = item['id']
            views = int(item.get('statistics', {}).get('viewCount', 0))
            results[vid] = views
    return results

def extract_youtube_video_id(url):
    if not url:
        return None
    if 'youtu.be/' in url:
        return url.split('youtu.be/')[-1].split('?')[0]
    if 'youtube.com/' in url:
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        return qs.get('v', [None])[0]
    if 'shorts/' in url:
        return url.split('shorts/')[-1].split('?')[0]
    return None


# ── Scoring ──────────────────────────────────────────────────────────────────

def compute_score(reel):
    """Composite engagement score. Weights:
    - YT views: 1x (breadth)
    - IG plays: 0.5x (lower weight, often inflated)
    - Likes: 3x (strong signal)
    - Saves: 5x (strongest signal — viewer wants to revisit)
    - Reach: 0.1x (vanity metric)
    """
    return (
        reel.get('yt_views', 0) * 1.0
        + reel.get('plays', 0) * 0.5
        + reel.get('likes', 0) * 3.0
        + reel.get('saves', 0) * 5.0
        + reel.get('reach', 0) * 0.1
    )

def days_old(created_str):
    """How many days ago was this reel created?"""
    if not created_str:
        return 0
    try:
        created = datetime.fromisoformat(created_str.replace('Z', '+00:00'))
        return (datetime.now(timezone.utc) - created).days
    except (ValueError, TypeError):
        return 0


# ── Discord ──────────────────────────────────────────────────────────────────

def post_discord(content):
    if not DISCORD_WEBHOOK:
        print("[evergreen] No Discord webhook, skipping", file=sys.stderr, flush=True)
        return
    payload = json.dumps({'content': content[:2000]}).encode()
    req = urllib.request.Request(
        DISCORD_WEBHOOK,
        data=payload,
        headers={'Content-Type': 'application/json', 'User-Agent': 'PhantomLegacies/1.0'},
        method='POST',
    )
    try:
        urllib.request.urlopen(req, timeout=15)
    except Exception as e:
        print(f"[evergreen] Discord post failed: {e}", file=sys.stderr, flush=True)


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description='Find evergreen content for re-upload')
    parser.add_argument('--top', type=int, default=5, help='Number of top reels to flag')
    parser.add_argument('--min-age', type=int, default=7, help='Min days old to be considered evergreen')
    parser.add_argument('--dry-run', action='store_true', help='Print results without posting to Discord')
    args = parser.parse_args()

    if not NOTION_TOKEN or not NOTION_DB_ID:
        print(json.dumps({'error': 'NOTION_TOKEN and NOTION_DB_ID required'}))
        sys.exit(1)

    # 1. Fetch all published reels from Notion
    print("[evergreen] Querying Notion for published reels...", file=sys.stderr, flush=True)
    rows = query_all_notion_reels()
    reels = [parse_notion_row(r) for r in rows]
    reels = [r for r in reels if r.get('status') == 'published']
    print(f"[evergreen] Found {len(reels)} published reels", file=sys.stderr, flush=True)

    if not reels:
        print(json.dumps({'status': 'no_reels', 'message': 'No published reels found'}))
        return

    # 2. Refresh YouTube views
    yt_updated = 0
    if YT_CLIENT_ID and YT_CLIENT_SECRET and YT_REFRESH_TOKEN:
        try:
            yt_token = get_youtube_access_token()
            yt_id_map = {}
            for r in reels:
                vid = extract_youtube_video_id(r.get('youtube_url'))
                if vid:
                    yt_id_map[vid] = r
            if yt_id_map:
                views = get_youtube_views(list(yt_id_map.keys()), yt_token)
                for vid, count in views.items():
                    yt_id_map[vid]['yt_views'] = count
                    yt_updated += 1
            print(f"[evergreen] Updated YT views for {yt_updated} videos", file=sys.stderr, flush=True)
        except Exception as e:
            print(f"[evergreen] YouTube views failed: {e}", file=sys.stderr, flush=True)

    # 3. Score and rank
    for r in reels:
        r['score'] = compute_score(r)
        r['age_days'] = days_old(r['created'])

    # Filter by minimum age
    eligible = [r for r in reels if r['age_days'] >= args.min_age]

    if not eligible:
        msg = f"No reels old enough ({args.min_age}+ days). Total reels: {len(reels)}"
        print(f"[evergreen] {msg}", file=sys.stderr, flush=True)
        print(json.dumps({'status': 'too_new', 'message': msg, 'total_reels': len(reels)}))
        return

    # Sort by score descending
    eligible.sort(key=lambda r: r['score'], reverse=True)
    top = eligible[:args.top]

    # Also find underperformers for context
    bottom = sorted(eligible, key=lambda r: r['score'])[:3]

    # 4. Compute averages
    avg_score = sum(r['score'] for r in eligible) / len(eligible)
    avg_yt = sum(r.get('yt_views', 0) for r in eligible) / len(eligible)

    # 5. Build report
    lines = [f"🌲 **Evergreen Content Report** — {datetime.now(timezone.utc).strftime('%B %d, %Y')}"]
    lines.append(f"📊 {len(eligible)} eligible reels (≥{args.min_age} days old) | Avg score: {avg_score:.0f}")
    lines.append("")
    lines.append("**🏆 Top Performers (re-upload candidates):**")
    for i, r in enumerate(top, 1):
        yt = f"{r.get('yt_views', 0):,} YT" if r.get('yt_views') else "no YT"
        ig = f"{r.get('plays', 0):,} plays" if r.get('plays') else "no IG"
        theme_tag = f"[{r['theme']}]" if r.get('theme') else ""
        score_ratio = r['score'] / avg_score if avg_score > 0 else 0
        lines.append(f"{i}. **{r['topic'][:60]}** {theme_tag}")
        lines.append(f"   Score: {r['score']:.0f} ({score_ratio:.1f}x avg) | {yt} | {ig} | {r['age_days']}d old")
        if r.get('youtube_url'):
            lines.append(f"   {r['youtube_url']}")

    lines.append("")
    lines.append("**📉 Lowest performers (skip for re-upload):**")
    for r in bottom:
        lines.append(f"- {r['topic'][:50]} — score {r['score']:.0f}")

    lines.append("")
    lines.append("💡 **Re-upload strategy:** Take the top performer, generate a new script "
                 "with a fresh hook and different stock footage. Same topic, new angle.")

    report = '\n'.join(lines)

    if args.dry_run:
        print(report)
    else:
        post_discord(report)
        print(f"[evergreen] Posted report to Discord", file=sys.stderr, flush=True)

    # Output JSON for programmatic use
    result = {
        'status': 'ok',
        'total_published': len(reels),
        'eligible': len(eligible),
        'avg_score': round(avg_score, 1),
        'top_performers': [
            {'topic': r['topic'], 'score': round(r['score'], 1),
             'yt_views': r.get('yt_views', 0), 'plays': r.get('plays', 0),
             'youtube_url': r.get('youtube_url', ''), 'age_days': r['age_days']}
            for r in top
        ],
    }
    print(json.dumps(result))


if __name__ == '__main__':
    main()
