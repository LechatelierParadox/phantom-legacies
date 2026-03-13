#!/usr/bin/env python3
"""daily_engagement.py — Pull 24h engagement metrics from all platforms.

Usage: python3 daily_engagement.py [--days 1] [--post-discord]

Outputs JSON with per-platform metrics for the last N days.
Optionally posts a formatted summary to Discord #phantom-planning.
"""
import os, sys, json, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timedelta, timezone

# ── Load env ─────────────────────────────────────────────────────────────────
def load_env():
    env = {}
    with open(os.environ.get('ENV_FILE', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env'))) as f:
        for line in f:
            line = line.strip()
            if '=' in line and not line.startswith('#'):
                k, v = line.split('=', 1)
                env[k] = v.strip().strip('"').strip("'")
    return env

ENV = load_env()
for k, v in ENV.items():
    os.environ.setdefault(k, v)

# ── API helpers ──────────────────────────────────────────────────────────────

def api_get(url, headers=None, timeout=15):
    hdrs = {'User-Agent': 'SagiraDaily/1.0'}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        return {'error': f'HTTP {e.code}', 'detail': body[:300]}
    except Exception as e:
        return {'error': str(e)}

def api_post(url, data, headers=None, timeout=15):
    hdrs = {'User-Agent': 'SagiraDaily/1.0', 'Content-Type': 'application/x-www-form-urlencoded'}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except Exception as e:
        return {'error': str(e)}


# ── YouTube ──────────────────────────────────────────────────────────────────

def youtube_metrics():
    cid = os.environ.get('YOUTUBE_CLIENT_ID')
    csec = os.environ.get('YOUTUBE_CLIENT_SECRET')
    rtok = os.environ.get('YOUTUBE_REFRESH_TOKEN')
    if not all([cid, csec, rtok]):
        return {'error': 'missing credentials'}

    # Get access token
    tok = api_post('https://oauth2.googleapis.com/token', {
        'client_id': cid, 'client_secret': csec,
        'refresh_token': rtok, 'grant_type': 'refresh_token',
    })
    access = tok.get('access_token')
    if not access:
        return {'error': f'token refresh failed: {tok.get("error", "unknown")}'}

    auth = {'Authorization': f'Bearer {access}'}

    # Channel stats
    ch = api_get('https://www.googleapis.com/youtube/v3/channels?part=statistics,snippet&mine=true', auth)
    if 'error' in ch or not ch.get('items'):
        return {'error': ch.get('error', 'no channel data')}

    stats = ch['items'][0].get('statistics', {})
    snippet = ch['items'][0].get('snippet', {})

    # Recent videos (last 50)
    search = api_get(
        'https://www.googleapis.com/youtube/v3/search?part=snippet&forMine=true'
        '&type=video&maxResults=50&order=date', auth
    )
    video_ids = [item['id']['videoId'] for item in search.get('items', []) if item.get('id', {}).get('videoId')]

    # Get view counts for all videos
    total_recent_views = 0
    video_details = []
    if video_ids:
        ids_str = ','.join(video_ids[:50])
        vids = api_get(
            f'https://www.googleapis.com/youtube/v3/videos?part=statistics,snippet&id={ids_str}', auth
        )
        for item in vids.get('items', []):
            views = int(item.get('statistics', {}).get('viewCount', 0))
            likes = int(item.get('statistics', {}).get('likeCount', 0))
            comments = int(item.get('statistics', {}).get('commentCount', 0))
            title = item.get('snippet', {}).get('title', '')
            published = item.get('snippet', {}).get('publishedAt', '')
            total_recent_views += views
            video_details.append({
                'title': title[:60], 'views': views, 'likes': likes,
                'comments': comments, 'published': published[:10],
            })

    # Sort by views desc
    video_details.sort(key=lambda x: x['views'], reverse=True)

    return {
        'channel': snippet.get('title', 'Unknown'),
        'subscribers': int(stats.get('subscriberCount', 0)),
        'total_views': int(stats.get('viewCount', 0)),
        'total_videos': int(stats.get('videoCount', 0)),
        'top_videos': video_details[:5],
        'upload_status': 'quota_exceeded' if any(
            v['views'] == 0 and v['published'] >= (datetime.now(timezone.utc) - timedelta(days=2)).strftime('%Y-%m-%d')
            for v in video_details[:3]
        ) else 'ok',
    }


# ── Instagram ────────────────────────────────────────────────────────────────

def instagram_metrics(days=1):
    token = os.environ.get('IG_ACCESS_TOKEN')
    user_id = os.environ.get('IG_USER_ID')
    if not token or not user_id:
        return {'error': 'missing credentials'}

    # Profile info
    profile = api_get(
        f'https://graph.instagram.com/v21.0/{user_id}'
        f'?fields=username,media_count,followers_count'
        f'&access_token={token}'
    )
    if 'error' in profile:
        return profile

    # Recent media
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    media = api_get(
        f'https://graph.instagram.com/v21.0/{user_id}/media'
        f'?fields=id,caption,timestamp,media_type,permalink,like_count,comments_count'
        f'&limit=25&access_token={token}'
    )

    recent_posts = []
    for item in media.get('data', []):
        if item.get('timestamp', '') >= cutoff:
            # Try to get insights
            insights = {}
            for metric_set in [
                'ig_reels_video_view_total_count,reach,likes,saved,shares,total_interactions',
                'reach,likes,saved,total_interactions',
            ]:
                try:
                    ins = api_get(
                        f'https://graph.instagram.com/v21.0/{item["id"]}/insights'
                        f'?metric={metric_set}&period=lifetime&access_token={token}'
                    )
                    if 'data' in ins:
                        for m in ins['data']:
                            val = m.get('values', [{}])[-1].get('value', 0)
                            insights[m['name']] = val
                        break
                except Exception:
                    continue

            mtype = item.get('media_type', 'unknown')
            caption = (item.get('caption') or '')[:60]
            recent_posts.append({
                'type': mtype,
                'caption': caption,
                'permalink': item.get('permalink', ''),
                'likes': item.get('like_count', insights.get('likes', 0)),
                'comments': item.get('comments_count', 0),
                'plays': insights.get('ig_reels_video_view_total_count', insights.get('plays', 0)),
                'reach': insights.get('reach', 0),
                'saves': insights.get('saved', 0),
                'shares': insights.get('shares', 0),
            })

    return {
        'username': profile.get('username', 'unknown'),
        'followers': profile.get('followers_count', 0),
        'total_posts': profile.get('media_count', 0),
        'recent_posts': recent_posts,
        'posts_today': len(recent_posts),
    }


# ── Facebook ─────────────────────────────────────────────────────────────────

def facebook_metrics():
    page_id = os.environ.get('FB_PAGE_ID')
    token = os.environ.get('FB_PAGE_ACCESS_TOKEN')
    if not page_id or not token:
        return {'error': 'missing credentials'}

    # Page info
    page = api_get(
        f'https://graph.facebook.com/v21.0/{page_id}'
        f'?fields=name,followers_count,fan_count'
        f'&access_token={token}'
    )

    # Recent video posts
    videos = api_get(
        f'https://graph.facebook.com/v21.0/{page_id}/videos'
        f'?fields=title,description,length,views,likes.summary(true),comments.summary(true),created_time'
        f'&limit=10&access_token={token}'
    )

    recent = []
    for v in videos.get('data', []):
        recent.append({
            'title': (v.get('title') or v.get('description', ''))[:60],
            'views': v.get('views', 0),
            'likes': v.get('likes', {}).get('summary', {}).get('total_count', 0),
            'comments': v.get('comments', {}).get('summary', {}).get('total_count', 0),
            'created': v.get('created_time', '')[:10],
        })

    return {
        'page': page.get('name', 'Unknown'),
        'followers': page.get('followers_count', page.get('fan_count', 0)),
        'recent_videos': recent[:5],
    }


# ── Twitter/X ────────────────────────────────────────────────────────────────

def twitter_metrics():
    key = os.environ.get('X_API_KEY')
    secret = os.environ.get('X_API_SECRET')
    tok = os.environ.get('X_ACCESS_TOKEN')
    tok_secret = os.environ.get('X_ACCESS_SECRET')

    if not all([key, secret, tok, tok_secret]):
        return {'error': 'missing credentials'}

    # Just report that tokens are expired (known issue)
    return {'status': 'tokens_expired', 'note': 'Access tokens need regeneration in Developer Portal'}


# ── Discord post ─────────────────────────────────────────────────────────────

def post_to_discord(report):
    webhook = os.environ.get('DISCORD_PHANTOM_PLANNING_WEBHOOK')
    if not webhook:
        return

    payload = json.dumps({'content': report[:1990]}).encode()
    req = urllib.request.Request(
        webhook, data=payload,
        headers={'Content-Type': 'application/json', 'User-Agent': 'PhantomLegacies/1.0'},
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=10):
            print('[daily_engagement] Posted to Discord', file=sys.stderr)
    except Exception as e:
        print(f'[daily_engagement] Discord failed: {e}', file=sys.stderr)


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--days', type=int, default=1)
    parser.add_argument('--post-discord', action='store_true')
    args = parser.parse_args()

    report = {
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'period_days': args.days,
        'youtube': youtube_metrics(),
        'instagram': instagram_metrics(days=args.days),
        'facebook': facebook_metrics(),
        'twitter': twitter_metrics(),
    }

    print(json.dumps(report, indent=2))

    if args.post_discord:
        yt = report['youtube']
        ig = report['instagram']
        fb = report['facebook']

        lines = ['🔮 **Sagira Daily — Phantom Legacies**']
        lines.append(f'📅 {datetime.now(timezone.utc).strftime("%B %d, %Y")}')
        lines.append('')

        # YouTube
        if 'error' not in yt:
            lines.append(f'**🎬 YouTube** — {yt["subscribers"]:,} subs · {yt["total_views"]:,} total views')
            if yt.get('upload_status') == 'quota_exceeded':
                lines.append('  ⚠️ Upload quota exceeded (waiting for reset)')
            for v in yt.get('top_videos', [])[:3]:
                lines.append(f'  • {v["title"]} — {v["views"]:,} views, {v["likes"]} likes')
        else:
            lines.append(f'**🎬 YouTube** — ❌ {yt["error"]}')
        lines.append('')

        # Instagram
        if 'error' not in ig:
            lines.append(f'**📸 Instagram** — {ig["followers"]:,} followers · {ig["total_posts"]} posts')
            lines.append(f'  Posts last {args.days}d: {ig["posts_today"]}')
            for p in ig.get('recent_posts', [])[:3]:
                ptype = '🎠' if p['type'] == 'CAROUSEL_ALBUM' else '🎞️'
                lines.append(f'  {ptype} {p["caption"][:40]}… — {p["plays"]} plays, {p["likes"]} likes, {p["saves"]} saves')
        else:
            lines.append(f'**📸 Instagram** — ❌ {ig["error"]}')
        lines.append('')

        # Facebook
        if 'error' not in fb:
            lines.append(f'**📘 Facebook** — {fb["followers"]:,} followers')
            for v in fb.get('recent_videos', [])[:3]:
                lines.append(f'  • {v["title"][:40]}… — {v["views"]:,} views')
        else:
            lines.append(f'**📘 Facebook** — ❌ {fb["error"]}')
        lines.append('')

        # Twitter
        tw = report['twitter']
        if tw.get('status') == 'tokens_expired':
            lines.append('**🐦 Twitter** — ⏸️ Tokens expired (needs regeneration)')
        elif 'error' in tw:
            lines.append(f'**🐦 Twitter** — ❌ {tw["error"]}')

        post_to_discord('\n'.join(lines))

if __name__ == '__main__':
    main()
