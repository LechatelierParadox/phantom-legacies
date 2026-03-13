#!/usr/bin/env python3
"""check_insights.py — Weekly performance digest: IG insights + YouTube views + Notion aggregation
Usage: python3 check_insights.py [--days 7] [--dry-run]
Cron: 0 8 * * 0 (Sunday 8am)
Requires: IG_ACCESS_TOKEN, IG_USER_ID, NOTION_TOKEN, NOTION_DB_ID in env
Optional: YOUTUBE_CLIENT_ID/SECRET/REFRESH_TOKEN, GEMINI_API_KEY, DISCORD_PHANTOM_RENDERS_WEBHOOK
"""
import os, sys, json, argparse, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timedelta, timezone
from collections import defaultdict

IG_TOKEN = os.environ.get('IG_ACCESS_TOKEN')
IG_USER_ID = os.environ.get('IG_USER_ID')
NOTION_TOKEN = os.environ.get('NOTION_TOKEN')
NOTION_DB_ID = os.environ.get('NOTION_DB_ID')
DISCORD_WEBHOOK = os.environ.get('DISCORD_PHANTOM_RENDERS_WEBHOOK')
GEMINI_KEY = os.environ.get('GEMINI_API_KEY')
YT_CLIENT_ID = os.environ.get('YOUTUBE_CLIENT_ID')
YT_CLIENT_SECRET = os.environ.get('YOUTUBE_CLIENT_SECRET')
YT_REFRESH_TOKEN = os.environ.get('YOUTUBE_REFRESH_TOKEN')


# ── Instagram Graph API ─────────────────────────────────────────────────────

def ig_request(path, params=None):
    """GET from Instagram Graph API."""
    base_params = {'access_token': IG_TOKEN}
    if params:
        base_params.update(params)
    qs = urllib.parse.urlencode(base_params)
    url = f'https://graph.instagram.com/v21.0/{path}?{qs}'
    req = urllib.request.Request(url, headers={'User-Agent': 'PhantomInsights/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        err = json.loads(e.read().decode())
        raise RuntimeError(f"IG API {e.code}: {err.get('error', {}).get('message', str(err))}")


def get_recent_media(days=7):
    """Get recent media posts within the last N days."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    data = ig_request(f'{IG_USER_ID}/media', {
        'fields': 'id,caption,timestamp,media_type,permalink',
        'limit': 50,
    })
    posts = []
    for item in data.get('data', []):
        if item.get('timestamp', '') >= cutoff and item.get('media_type') == 'VIDEO':
            posts.append(item)
    return posts


def get_media_insights(media_id):
    """Get insights for a single media item (Reels)."""
    # Try Reels-specific metrics first, fall back to legacy
    metric_sets = [
        'ig_reels_video_view_total_count,reach,likes,saved,shares,total_interactions',
        'reach,likes,saved,total_interactions',
    ]
    for metrics in metric_sets:
        try:
            data = ig_request(f'{media_id}/insights', {
                'metric': metrics,
                'period': 'lifetime',
            })
            result = {}
            for item in data.get('data', []):
                name = item['name']
                val = item.get('values', [{}])[-1].get('value', 0)
                result[name] = val
                # Normalize reel views to 'plays' key for consistency
                if name == 'ig_reels_video_view_total_count':
                    result['plays'] = val
            return result
        except Exception:
            continue
    print(f"[check_insights] Warning: all insight metrics failed for {media_id}", file=sys.stderr)
    return {}


# ── YouTube Data API ────────────────────────────────────────────────────────

def get_youtube_access_token():
    """Exchange refresh token for YouTube access token."""
    if not YT_CLIENT_ID or not YT_CLIENT_SECRET or not YT_REFRESH_TOKEN:
        return None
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
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read())['access_token']
    except Exception as e:
        print(f"[check_insights] YouTube token refresh failed: {e}", file=sys.stderr)
        return None


def get_youtube_views(video_ids, access_token):
    """Fetch view counts for YouTube videos. Returns {video_id: view_count}."""
    if not video_ids or not access_token:
        return {}

    # YouTube API accepts up to 50 IDs per request
    results = {}
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i:i + 50]
        ids_str = ','.join(batch)
        url = f'https://www.googleapis.com/youtube/v3/videos?part=statistics&id={ids_str}'
        req = urllib.request.Request(url, headers={
            'Authorization': f'Bearer {access_token}',
            'User-Agent': 'PhantomInsights/1.0',
        })
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read())
            for item in data.get('items', []):
                vid = item['id']
                views = int(item.get('statistics', {}).get('viewCount', 0))
                results[vid] = views
        except Exception as e:
            print(f"[check_insights] YouTube API error: {e}", file=sys.stderr)

    return results


def extract_youtube_video_id(url):
    """Extract video ID from YouTube URL (shorts or regular)."""
    if not url:
        return None
    # https://youtube.com/shorts/VIDEO_ID or https://www.youtube.com/watch?v=VIDEO_ID
    if '/shorts/' in url:
        vid = url.split('/shorts/')[-1].split('?')[0].split('/')[0]
        return vid if vid else None
    parsed = urllib.parse.urlparse(url)
    params = urllib.parse.parse_qs(parsed.query)
    return params.get('v', [None])[0]


# ── Notion ──────────────────────────────────────────────────────────────────

def notion_headers():
    return {
        'Authorization': f'Bearer {NOTION_TOKEN}',
        'Notion-Version': '2022-06-28',
        'Content-Type': 'application/json',
    }


def notion_request(method, path, payload=None):
    """Make a Notion API request."""
    url = f'https://api.notion.com/v1/{path}'
    data = json.dumps(payload).encode() if payload else None
    req = urllib.request.Request(url, data=data, headers=notion_headers(), method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def query_all_notion_reels():
    """Query all reels from Notion DB with pagination."""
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
    """Extract useful fields from a Notion row."""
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

    def get_date(prop_name):
        p = props.get(prop_name, {})
        d = p.get('date')
        return d.get('start', '') if d else ''

    return {
        'page_id': row['id'],
        'topic': get_text('Topic'),
        'job_id': get_text('Job ID'),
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
        'cost': get_number('Cost'),
        'created': row.get('created_time', ''),
    }


def update_notion_row(page_id, properties):
    """Update a Notion page with given properties dict."""
    props = {}
    for key, val in properties.items():
        if isinstance(val, (int, float)):
            props[key] = {'number': val}
        elif isinstance(val, str):
            props[key] = {'rich_text': [{'text': {'content': val}}]}
    if props:
        notion_request('PATCH', f'pages/{page_id}', {'properties': props})


def update_notion_insights(page_id, plays=None, likes=None, saves=None, reach=None, yt_views=None):
    """Update insight columns on a Notion row."""
    props = {}
    if plays is not None:
        props['Plays'] = {'number': plays}
    if likes is not None:
        props['Likes'] = {'number': likes}
    if saves is not None:
        props['Saves'] = {'number': saves}
    if reach is not None:
        props['Reach'] = {'number': reach}
    if yt_views is not None:
        props['YT Views'] = {'number': yt_views}
    if props:
        notion_request('PATCH', f'pages/{page_id}', {'properties': props})


# ── Aggregation ─────────────────────────────────────────────────────────────

def aggregate_by_field(reels, field_name):
    """Aggregate reel metrics grouped by a field. Returns {value: {plays, likes, saves, reach, yt_views, count}}."""
    groups = defaultdict(lambda: {'plays': 0, 'likes': 0, 'saves': 0, 'reach': 0, 'yt_views': 0, 'count': 0})
    for r in reels:
        key = r.get(field_name, '') or 'Unknown'
        g = groups[key]
        g['plays'] += r.get('plays', 0)
        g['likes'] += r.get('likes', 0)
        g['saves'] += r.get('saves', 0)
        g['reach'] += r.get('reach', 0)
        g['yt_views'] += r.get('yt_views', 0)
        g['count'] += 1
    # Compute averages
    for key, g in groups.items():
        n = max(g['count'], 1)
        g['avg_plays'] = round(g['plays'] / n, 1)
        g['avg_likes'] = round(g['likes'] / n, 1)
        g['avg_saves'] = round(g['saves'] / n, 1)
        g['avg_yt_views'] = round(g['yt_views'] / n, 1)
    return dict(groups)


def get_day_of_week(created_str):
    """Extract day of week name from ISO datetime string."""
    if not created_str:
        return 'Unknown'
    try:
        dt = datetime.fromisoformat(created_str.replace('Z', '+00:00'))
        return dt.strftime('%A')
    except (ValueError, TypeError):
        return 'Unknown'


def get_posting_hour(created_str):
    """Extract posting hour (UTC) from ISO datetime string."""
    if not created_str:
        return 'Unknown'
    try:
        dt = datetime.fromisoformat(created_str.replace('Z', '+00:00'))
        return f"{dt.hour:02d}:00 UTC"
    except (ValueError, TypeError):
        return 'Unknown'


# ── Gemini Analysis ─────────────────────────────────────────────────────────

def analyze_performance(reels, by_theme, by_hook, by_day, by_hour, recent_ig_data):
    """Enhanced Gemini analysis with aggregated data."""
    if not GEMINI_KEY:
        return None

    # Build data summary
    lines = ["OVERALL: {} reels total\n".format(len(reels))]

    # Theme performance
    if any(v for v in by_theme if v != 'Unknown'):
        lines.append("PERFORMANCE BY THEME:")
        for theme, stats in sorted(by_theme.items(), key=lambda x: x[1]['avg_plays'], reverse=True):
            if theme == 'Unknown':
                continue
            lines.append(f"  {theme}: {stats['count']} reels, avg {stats['avg_plays']} plays, "
                         f"avg {stats['avg_likes']} likes, avg {stats['avg_saves']} saves, "
                         f"avg {stats['avg_yt_views']} YT views")

    # Hook style A/B comparison
    if any(v for v in by_hook if v != 'Unknown'):
        lines.append("\nA/B HOOK STYLE COMPARISON:")
        for style, stats in sorted(by_hook.items()):
            if style == 'Unknown':
                continue
            lines.append(f"  {style}: {stats['count']} reels, avg {stats['avg_plays']} plays, "
                         f"avg {stats['avg_likes']} likes, avg {stats['avg_saves']} saves")

    # Day of week
    if any(v for v in by_day if v != 'Unknown'):
        lines.append("\nPERFORMANCE BY DAY OF WEEK:")
        for day, stats in sorted(by_day.items(), key=lambda x: x[1]['avg_plays'], reverse=True):
            if day == 'Unknown':
                continue
            lines.append(f"  {day}: {stats['count']} reels, avg {stats['avg_plays']} plays")

    # Posting hour performance
    if any(v for v in by_hour if v != 'Unknown'):
        lines.append("\nPERFORMANCE BY POSTING HOUR (UTC):")
        for hour, stats in sorted(by_hour.items()):
            if hour == 'Unknown':
                continue
            lines.append(f"  {hour}: {stats['count']} reels, avg {stats['avg_plays']} plays, "
                         f"avg {stats['avg_yt_views']} YT views")

    # Recent IG insights (this week's detailed data)
    if recent_ig_data:
        lines.append("\nTHIS WEEK'S REELS (detailed IG insights):")
        for p in recent_ig_data:
            caption = (p.get('caption') or '')[:80]
            ins = p.get('insights', {})
            lines.append(f"  \"{caption}\" → {ins.get('plays', 0)} plays, "
                         f"{ins.get('likes', 0)} likes, {ins.get('saved', 0)} saves, "
                         f"{ins.get('reach', 0)} reach")

    # Top/bottom performers
    with_plays = [r for r in reels if r.get('plays', 0) > 0]
    if with_plays:
        top = sorted(with_plays, key=lambda x: x.get('plays', 0), reverse=True)[:3]
        bottom = sorted(with_plays, key=lambda x: x.get('plays', 0))[:3]
        lines.append("\nTOP 3 PERFORMERS:")
        for r in top:
            lines.append(f"  {r['topic'][:60]} — {r['plays']} plays, theme={r.get('theme','?')}, hook={r.get('hook_style','?')}")
        lines.append("\nBOTTOM 3 PERFORMERS:")
        for r in bottom:
            lines.append(f"  {r['topic'][:60]} — {r['plays']} plays, theme={r.get('theme','?')}, hook={r.get('hook_style','?')}")

    data_block = '\n'.join(lines)

    prompt = f"""You manage @PhantomLegacies, an alternative history Instagram Reels / YouTube Shorts channel.
Here is the performance data:

{data_block}

Provide a strategic analysis in 4-5 sentences covering:
1. Which THEME performs best and worst — recommend focusing/dropping any?
2. A/B HOOK TEST result — does 'detail' or 'dramatic' win? (if insufficient data, say so)
3. Best DAY OF WEEK and POSTING HOUR for engagement
4. ONE specific content strategy recommendation for next week
Be data-driven and specific. Reference actual numbers."""

    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=GEMINI_KEY)
        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.7,
                max_output_tokens=300,
            ),
        )
        return response.text.strip()
    except ImportError:
        # Fallback to REST API with header-based auth
        payload = json.dumps({
            'contents': [{'role': 'user', 'parts': [{'text': prompt}]}],
            'generationConfig': {'temperature': 0.7, 'maxOutputTokens': 300},
        }).encode()
        req = urllib.request.Request(
            'https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent',
            data=payload,
            headers={
                'Content-Type': 'application/json',
                'x-goog-api-key': GEMINI_KEY,
                'User-Agent': 'PhantomInsights/1.0',
            },
            method='POST',
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read())
                return data['candidates'][0]['content']['parts'][0]['text'].strip()
        except Exception as e:
            print(f"[check_insights] Gemini analysis failed: {e}", file=sys.stderr)
            return None
    except Exception as e:
        print(f"[check_insights] Gemini analysis failed: {e}", file=sys.stderr)
        return None


# ── Discord ─────────────────────────────────────────────────────────────────

def post_discord_digest(reels, by_theme, by_hook, by_day, by_hour, recent_ig_count, analysis):
    """Post enhanced weekly digest to Discord."""
    if not DISCORD_WEBHOOK:
        return

    total_reels = len(reels)
    total_plays = sum(r.get('plays', 0) for r in reels)
    total_yt = sum(r.get('yt_views', 0) for r in reels)

    lines = [f"📊 **Weekly Digest — @PhantomLegacies** ({total_reels} total reels)"]
    lines.append(f"📱 IG plays: {total_plays:,} | 🎬 YT views: {total_yt:,}")
    lines.append("")

    # Theme rankings
    themed = {k: v for k, v in by_theme.items() if k != 'Unknown' and v['count'] > 0}
    if themed:
        lines.append("**Theme Performance** (avg plays):")
        for theme, stats in sorted(themed.items(), key=lambda x: x[1]['avg_plays'], reverse=True):
            bar = '█' * min(int(stats['avg_plays'] / max(1, max(s['avg_plays'] for s in themed.values())) * 10), 10)
            lines.append(f"  {theme}: {bar} {stats['avg_plays']:.0f} ({stats['count']} reels)")
        lines.append("")

    # A/B hook results
    hooked = {k: v for k, v in by_hook.items() if k != 'Unknown' and v['count'] > 0}
    if hooked:
        lines.append("**A/B Hook Test:**")
        for style, stats in sorted(hooked.items()):
            lines.append(f"  {style}: avg {stats['avg_plays']:.0f} plays, "
                         f"{stats['avg_likes']:.0f} likes, {stats['avg_saves']:.0f} saves "
                         f"({stats['count']} reels)")
        if len(hooked) == 2:
            styles = list(hooked.keys())
            a, b = hooked[styles[0]], hooked[styles[1]]
            if a['avg_plays'] > 0 and b['avg_plays'] > 0:
                winner = styles[0] if a['avg_plays'] > b['avg_plays'] else styles[1]
                lines.append(f"  → **{winner}** leads on avg plays")
        lines.append("")

    # Best posting hours
    hour_data = {k: v for k, v in by_hour.items() if k != 'Unknown' and v['count'] >= 2}
    if hour_data:
        best_hour = max(hour_data.items(), key=lambda x: x[1]['avg_plays'])
        lines.append(f"⏰ **Best posting time:** {best_hour[0]} (avg {best_hour[1]['avg_plays']:.0f} plays)")
        lines.append("")

    # Top performer this week
    with_plays = [r for r in reels if r.get('plays', 0) > 0]
    if with_plays:
        top = max(with_plays, key=lambda x: x.get('plays', 0))
        lines.append(f"🏆 **Top reel:** \"{top['topic'][:55]}...\"")
        lines.append(f"   {top['plays']:,} plays · {top.get('likes', 0)} likes · "
                     f"{top.get('saves', 0)} saves · {top.get('yt_views', 0):,} YT views")
        lines.append("")

    # Recent IG reels count
    lines.append(f"📝 Reels posted this week: {recent_ig_count}")
    lines.append("")

    # Gemini recommendation
    if analysis:
        # Truncate to fit Discord 2000 char limit
        max_analysis = 500
        analysis_text = analysis[:max_analysis]
        lines.append(f"💡 **Strategy:** {analysis_text}")

    content = '\n'.join(lines)

    # Discord has 2000 char limit
    if len(content) > 1990:
        content = content[:1987] + '...'

    payload = json.dumps({'content': content}).encode()
    req = urllib.request.Request(
        DISCORD_WEBHOOK,
        data=payload,
        headers={'Content-Type': 'application/json', 'User-Agent': 'PhantomInsights/1.0'},
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            print(f"[check_insights] Posted digest to Discord", file=sys.stderr, flush=True)
    except Exception as e:
        print(f"[check_insights] Discord post failed: {e}", file=sys.stderr)


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--days', type=int, default=7, help='Look back N days for IG insights')
    parser.add_argument('--dry-run', action='store_true', help='Print results without updating Notion')
    args = parser.parse_args()

    # ── Step 1: Fetch all reels from Notion ──────────────────────────────────
    print(f"[check_insights] Querying Notion DB for all reels...", file=sys.stderr, flush=True)
    notion_reels = []
    if NOTION_TOKEN and NOTION_DB_ID:
        try:
            rows = query_all_notion_reels()
            notion_reels = [parse_notion_row(r) for r in rows]
            notion_reels = [r for r in notion_reels if r.get('status') == 'published']
            print(f"[check_insights] Found {len(notion_reels)} published reels in Notion", file=sys.stderr, flush=True)
        except Exception as e:
            print(f"[check_insights] Notion query failed: {e}", file=sys.stderr)
    else:
        print(f"[check_insights] Notion not configured, skipping DB query", file=sys.stderr)

    # ── Step 2: Fetch YouTube views and update Notion ────────────────────────
    yt_updated = 0
    if notion_reels:
        # Collect YouTube video IDs
        yt_id_map = {}  # video_id -> page_id
        for r in notion_reels:
            vid = extract_youtube_video_id(r.get('youtube_url'))
            if vid:
                yt_id_map[vid] = r['page_id']

        if yt_id_map:
            print(f"[check_insights] Fetching YouTube views for {len(yt_id_map)} videos...", file=sys.stderr, flush=True)
            yt_token = get_youtube_access_token()
            if yt_token:
                yt_views = get_youtube_views(list(yt_id_map.keys()), yt_token)
                print(f"[check_insights] Got views for {len(yt_views)} videos", file=sys.stderr, flush=True)

                # Update Notion rows with YT views
                for vid, views in yt_views.items():
                    page_id = yt_id_map[vid]
                    # Also update the in-memory reel data
                    for r in notion_reels:
                        if r['page_id'] == page_id:
                            r['yt_views'] = views
                            break
                    if not args.dry_run:
                        try:
                            update_notion_insights(page_id, yt_views=views)
                            yt_updated += 1
                        except Exception as e:
                            print(f"[check_insights] Failed to update YT views for {vid}: {e}", file=sys.stderr)

                print(f"[check_insights] Updated {yt_updated} Notion rows with YT views", file=sys.stderr, flush=True)
            else:
                print(f"[check_insights] No YouTube token, skipping views fetch", file=sys.stderr)

    # ── Step 3: Fetch IG insights for recent reels ───────────────────────────
    recent_ig_data = []
    if IG_TOKEN and IG_USER_ID:
        print(f"[check_insights] Fetching IG reels from last {args.days} days...", file=sys.stderr, flush=True)
        try:
            posts = get_recent_media(days=args.days)
            print(f"[check_insights] Found {len(posts)} IG reels", file=sys.stderr, flush=True)

            for post in posts:
                insights = get_media_insights(post['id'])
                post['insights'] = insights
                recent_ig_data.append(post)

                # Update Notion row if we can match
                if not args.dry_run and NOTION_TOKEN and NOTION_DB_ID:
                    permalink = post.get('permalink', '')
                    # Try to match by IG URL in Notion
                    for r in notion_reels:
                        if r.get('ig_url') and permalink and r['ig_url'].rstrip('/') == permalink.rstrip('/'):
                            try:
                                update_notion_insights(
                                    r['page_id'],
                                    plays=insights.get('plays', 0),
                                    likes=insights.get('likes', 0),
                                    saves=insights.get('saved', 0),
                                    reach=insights.get('reach', 0),
                                )
                                # Update in-memory data too
                                r['plays'] = insights.get('plays', 0)
                                r['likes'] = insights.get('likes', 0)
                                r['saves'] = insights.get('saved', 0)
                                r['reach'] = insights.get('reach', 0)
                                print(f"[check_insights] Updated Notion: {r['topic'][:40]}", file=sys.stderr)
                            except Exception as e:
                                print(f"[check_insights] Notion update failed: {e}", file=sys.stderr)
                            break
        except Exception as e:
            print(f"[check_insights] IG fetch failed: {e}", file=sys.stderr)
    else:
        print(f"[check_insights] IG not configured, skipping insights", file=sys.stderr)

    # ── Step 4: Aggregate data ───────────────────────────────────────────────
    # Add day_of_week to each reel for aggregation
    for r in notion_reels:
        r['day_of_week'] = get_day_of_week(r.get('created'))

    by_theme = aggregate_by_field(notion_reels, 'theme')
    by_hook = aggregate_by_field(notion_reels, 'hook_style')
    by_day = aggregate_by_field(notion_reels, 'day_of_week')

    # Add posting hour to each reel for time analysis
    for r in notion_reels:
        r['posting_hour'] = get_posting_hour(r.get('created'))
    by_hour = aggregate_by_field(notion_reels, 'posting_hour')

    print(f"[check_insights] Aggregated: {len(by_theme)} themes, {len(by_hook)} hook styles, {len(by_day)} days",
          file=sys.stderr, flush=True)

    # ── Step 5: Gemini strategic analysis ────────────────────────────────────
    analysis = analyze_performance(notion_reels, by_theme, by_hook, by_day, by_hour, recent_ig_data)
    if analysis:
        print(f"[check_insights] Analysis: {analysis[:200]}...", file=sys.stderr, flush=True)

    # ── Step 6: Discord digest ───────────────────────────────────────────────
    post_discord_digest(notion_reels, by_theme, by_hook, by_day, by_hour, len(recent_ig_data), analysis)

    # ── Output ───────────────────────────────────────────────────────────────
    output = {
        'status': 'ok',
        'total_reels': len(notion_reels),
        'ig_reels_this_week': len(recent_ig_data),
        'yt_views_updated': yt_updated,
        'themes': {k: {'count': v['count'], 'avg_plays': v['avg_plays']}
                   for k, v in by_theme.items() if k != 'Unknown'},
        'hook_styles': {k: {'count': v['count'], 'avg_plays': v['avg_plays']}
                        for k, v in by_hook.items() if k != 'Unknown'},
        'analysis': analysis,
    }
    print(json.dumps(output))


if __name__ == '__main__':
    main()
