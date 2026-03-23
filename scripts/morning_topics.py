#!/root/.openclaw/workspace/skills/phantom-legacies/venv/bin/python3
"""morning_topics.py — Daily topic proposal: Wikipedia "On This Day" -> Gemini -> 4 ranked ideas
Usage: python3 morning_topics.py [--date YYYY-MM-DD]
Run daily at 9am via cron. Posts to Discord #phantom-planning.
Saves topics to /tmp/phantom-topics-{YYYY-MM-DD}.json for auto_generate.py.
"""
import os, sys, json, argparse, urllib.request
try:
    from json_repair import repair_json as _lib_repair_json
except ImportError:
    _lib_repair_json = None
from datetime import datetime, date

GEMINI_KEY = os.environ.get('GEMINI_API_KEY')
USER_AGENT = 'PhantomLegacies:v1.0'

# Content calendar: themed days of the week
# Themes reframed conflict-adjacent — geopolitical/military topics get 10-100x more views
THEME_SCHEDULE = {
    0: 'Military Battles',       # Monday — classic warfare, famous battles
    1: 'Weapons & Warfare Tech', # Tuesday — weapons that changed war, military inventions
    2: 'Empire & Conquest',      # Wednesday — rise/fall of empires, territorial wars
    3: 'Assassinations & Coups', # Thursday — political violence, regime changes
    4: 'Wildcard',               # Friday — anything goes, trending topics
    5: 'Cold War & Espionage',   # Saturday — spy ops, proxy wars, nuclear standoffs
    6: 'Revolution & Uprising',  # Sunday — revolutions, civil wars, rebellions
}


def get_wikipedia_events(month, day):
    """Fetch 'On This Day' events from Wikipedia REST API."""
    url = f'https://en.wikipedia.org/api/rest_v1/feed/onthisday/events/{month}/{day}'
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
        events = data.get('events', [])
        return [f"{e.get('year', '?')}: {e.get('text', '')[:150]}" for e in events[:12]]
    except Exception as e:
        print(f"[morning_topics] Wikipedia error: {e}", file=sys.stderr)
        return []




def get_trending_historical(target_date):
    """Check Wikipedia most-read pages for trending historical topics.
    Uses Wikimedia pageviews API -- free, no key needed.
    Returns list of trending historical articles that could be relevant."""
    from datetime import timedelta
    # API gives previous day stats
    yesterday = target_date - timedelta(days=1)
    url = (f"https://wikimedia.org/api/rest_v1/metrics/pageviews/top/"
           f"en.wikipedia/all-access/{yesterday.year}/{yesterday.month:02d}/{yesterday.day:02d}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
        articles = data.get("items", [{}])[0].get("articles", [])

        # Filter for potential historical/notable figure pages
        # Exclude common non-historical pages
        EXCLUDE = {
            "Main_Page", "Special:Search", "Wikipedia", "-", "XXX",
            "Pornhub", "ChatGPT", "YouTube", "Facebook", "Instagram",
            "Google", "Twitter", "TikTok", "Amazon", "Netflix",
        }
        EXCLUDE_PREFIXES = ("Special:", "Wikipedia:", "File:", "Portal:", "Help:", "Template:", "Category:")

        trending = []
        for article in articles[:200]:  # Check top 200
            title = article.get("article", "")
            views = article.get("views", 0)

            # Skip non-content pages
            if title in EXCLUDE or any(title.startswith(p) for p in EXCLUDE_PREFIXES):
                continue
            # Skip pages with less than 100k views (not truly trending)
            if views < 100000:
                continue
            # Skip very generic terms (single words that are likely not historical)
            if "_" not in title and len(title) < 5:
                continue

            trending.append({"title": title.replace("_", " "), "views": views})

        # Return top 5 trending articles
        return trending[:5]
    except Exception as e:
        print(f"[morning_topics] Trending check failed: {e}", file=sys.stderr)
        return []




def get_reddit_topics(limit_per_sub=5):
    """Fetch hot posts from alt-history subreddits for topic inspiration.
    Uses Reddit's public JSON API (no auth needed). Returns list of dicts."""
    import time

    SUBREDDITS = [
        ('HistoryWhatIf', 'hot'),      # "What if" questions — perfect match
        ('AlternateHistory', 'hot'),    # Alt-history scenarios
        ('history', 'top'),             # General history trending (top of day)
    ]

    all_posts = []
    for sub, sort in SUBREDDITS:
        url = f'https://www.reddit.com/r/{sub}/{sort}.json?limit={limit_per_sub}&t=day'
        req = urllib.request.Request(url, headers={
            'User-Agent': 'PhantomLegacies:v1.0 (by /u/phantom-legacies)',
        })
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read())
            posts = data.get('data', {}).get('children', [])
            for p in posts:
                d = p.get('data', {})
                title = d.get('title', '')
                score = d.get('score', 0)
                comments = d.get('num_comments', 0)
                # Skip low-engagement posts
                if score < 5 and comments < 3:
                    continue
                # Skip meta/rule posts
                if any(skip in title.lower() for skip in ['megathread', 'weekly', 'rules', 'mod post', 'flair']):
                    continue
                all_posts.append({
                    'title': title[:150],
                    'subreddit': sub,
                    'score': score,
                    'comments': comments,
                    'engagement': score + comments * 2,  # Weight comments higher
                })
            time.sleep(0.5)  # Rate limit between subs
        except Exception as e:
            print(f"[morning_topics] Reddit r/{sub} error: {e}", file=sys.stderr)

    # Sort by engagement and return top results
    all_posts.sort(key=lambda x: x['engagement'], reverse=True)
    return all_posts[:8]



def get_news_headlines(max_headlines=10):
    """Fetch current world/military news from Google News RSS (free, no API key).
    Returns list of headline strings for Gemini context."""
    import xml.etree.ElementTree as ET

    # Google News RSS topic feeds — world news + military
    FEEDS = [
        'https://news.google.com/rss/topics/CAAqJggKIiBDQkFTRWdvSUwyMHZNRFZxYUdjU0FtVnVHZ0pWVXlnQVAB',  # World
        'https://news.google.com/rss/search?q=military+war+conflict&hl=en-US&gl=US&ceid=US:en',  # Military/war
    ]

    headlines = []
    seen = set()
    for feed_url in FEEDS:
        try:
            req = urllib.request.Request(feed_url, headers={'User-Agent': USER_AGENT})
            with urllib.request.urlopen(req, timeout=10) as resp:
                xml_data = resp.read()
            root = ET.fromstring(xml_data)
            for item in root.findall('.//item')[:8]:
                title = item.findtext('title', '')
                # Strip " - Source Name" suffix that Google News adds
                if ' - ' in title:
                    title = title.rsplit(' - ', 1)[0]
                title = title.strip()
                if title and title.lower() not in seen:
                    seen.add(title.lower())
                    headlines.append(title)
        except Exception as e:
            print(f"[morning_topics] News RSS error: {e}", file=sys.stderr)

    return headlines[:max_headlines]

def rank_with_gemini(wiki_events, today_str, theme, trending=None, recent_topics=None, reddit_topics=None, news_headlines=None):
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=GEMINI_KEY)

    theme_constraint = ''
    if theme and theme != 'Wildcard':
        theme_constraint = f'\nCONSTRAINT: Today\'s theme is "{theme}". All 4 topics MUST relate to this theme.'

    trending_context = ""
    if trending:
        trending_lines = [f"- {t['title']} ({t['views']:,} views yesterday)" for t in trending]
        trending_context = "\n\nTRENDING ON WIKIPEDIA RIGHT NOW:\n" + chr(10).join(trending_lines) + \
            "\nIMPORTANT: Rank 1 MUST be inspired by trending topics or current news headlines above." + \
            "\nTrending topics get 10-50x more views. Geopolitical and conflict-related topics perform especially well."

    reddit_context = ""
    if reddit_topics:
        reddit_lines = [f'- r/{r["subreddit"]}: {r["title"]} ({r["score"]} upvotes, {r["comments"]} comments)' for r in reddit_topics]
        reddit_context = "\n\nREDDIT — AUDIENCE-VALIDATED TOPICS (these got real engagement):\n" + chr(10).join(reddit_lines) + \
            "\nThese are PROVEN to interest history fans. Use them as inspiration — adapt and reframe as dramatic alt-history scenarios."

    news_context = ""
    if news_headlines:
        news_lines = [f"- {h}" for h in news_headlines]
        news_context = "\n\nBREAKING NEWS / CURRENT EVENTS (from today's headlines):\n" + chr(10).join(news_lines) + \
            "\nCURRENT EVENTS ARE GOLD. If ANY headline relates to military, geopolitics, or conflict, " + \
            "create at least ONE topic that ties current events to an alt-history 'what if' scenario. " + \
            "Example: if headline says 'US deploys carrier to South China Sea' → 'What if a US carrier " + \
            "strike group faced China\'s hypersonic missiles in the Taiwan Strait?'"

    dedup_context = ""
    if recent_topics:
        dedup_lines = list(recent_topics)[:15]
        dedup_context = "\n\nRECENTLY COVERED (DO NOT REPEAT these or very similar topics):\n" + chr(10).join(f"- {t}" for t in dedup_lines)

    context = f"""Today is {today_str}.

Wikipedia -- On This Day:
{chr(10).join(wiki_events) if wiki_events else '(no events found -- generate from general history knowledge)'}{trending_context}{reddit_context}{news_context}{dedup_context}"""

    prompt = f"""{context}

You are the content strategist for @PhantomLegacies, a faceless alt-history Instagram channel.
Generate exactly 4 "What if?" reel topic ideas with this MANDATORY structure:
- RANK 1 (CURRENT EVENTS A): Must be tied to a headline from the last 7 days. Geopolitical, military, or conflict-related. This is the channel's growth engine.
- RANK 2 (CURRENT EVENTS B): A DIFFERENT current events what-if, also tied to recent news. Must be a distinct topic from Rank 1.
- RANK 3 (HISTORICAL A): A classic alt-history scenario from any era. Use Wikipedia "On This Day" or broader knowledge.
- RANK 4 (HISTORICAL B): A DIFFERENT historical what-if. Must be a distinct topic/era from Rank 3.

RANKING PRIORITY (from real channel data — follow this strictly):
1. SUPERPOWER / NATION-VS-NATION confrontations (avg 600+ views) — US vs China, NATO vs Russia, Cold War escalations
2. Military matchups with specific weapons/tech (avg 400+ views) — carrier strike groups, nuclear arsenals, fighter jets
3. Famous assassinations/coups with named leaders (avg 300+ views) — Caesar, JFK, specific named figures
4. Empire collapses / dramatic reversals (avg 200+ views)
AVOID: Abstract "what if" without specific actors, technology-only topics, obscure regional conflicts nobody knows (avg 0-4 views)

DATA FROM OUR CHANNEL:
- Iran war uprising: 864 views
- Naval battle (David vs Goliath): 805 views
- Roman legion vs insurgency: 547 views
- Flight tragedy: 316 views
- Cyber defense: 1 view
- Cultural movement: 39 views
LESSON: Always lean into conflict, war, and geopolitical drama. Even "Science" topics should be framed as military/warfare science.
{theme_constraint}
Use the Wikipedia events as inspiration but you may also draw from broader historical knowledge.
Prefer dramatic turning points, famous figures, and visually compelling scenarios.

MATCHUP FORMAT (REQUIRED — at least 2 of 4 must be X-vs-Y matchup or direct confrontation format):
A matchup is a hypothetical X vs Y confrontation or comparison, e.g.:
- Could a Roman legion defeat a medieval English army?
- What if Napoleon had modern artillery at Waterloo?
- Ancient Spartans vs Viking raiders — who wins?
- What if the Aztec Empire had European gunpowder?
- Could Alexander the Great conquer the Roman Empire?
Matchups are HIGHLY engaging because the audience watches for the satisfying breakdown.
The outcome should be somewhat predictable but fun to explore.
Mark matchup topics with "matchup": true in the JSON output.
Non-matchup topics should have "matchup": false.

TITLE RULE: short_title must name specific nations, leaders, or weapons — never generic phrases like 'History's Biggest Mistake' or 'The War Nobody Expected'.

For each topic, generate TWO hook variants:
- hook_detail: A factual, specific hook using a concrete detail, number, or date (e.g., "In 1347, a ship from Caffa changed everything")
- hook_dramatic: A dramatic, provocative hook that creates tension or emotional impact (e.g., "The deadliest weapon in history wasn't a sword")

For topics with rich enough material, set "series": true (can be covered in 2-3 parts across multiple days).
Most topics should be "series": false (single reel). At most 1 of the 4 topics should be a series candidate.

Return ONLY valid JSON:
{{
  "topics": [
    {{"rank": 1, "topic": "What if X happened?", "hook_detail": "Factual hook...", "hook_dramatic": "Dramatic hook...", "hook": "Best one-liner", "source": "Why timely", "appeal": "Why this works", "series": false, "matchup": false}},
    {{"rank": 2, ...}},
    {{"rank": 3, ...}},
    {{"rank": 4, ...}}
  ],
  "date": "{today_str}"
}}"""

    def _try_parse(text):
        """Parse JSON with repair fallback."""
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            if _lib_repair_json:
                repaired = _lib_repair_json(text)
                if isinstance(repaired, str):
                    return json.loads(repaired)
                return repaired  # json_repair may return parsed object directly
            raise

    # Try up to 3 times with decreasing temperature
    last_error = None
    for attempt, temp in enumerate([0.85, 0.5, 0.2], 1):
        try:
            if attempt == 1:
                response = client.models.generate_content(
                    model='gemini-2.5-flash',
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type='application/json',
                        temperature=temp,
                        max_output_tokens=4096,
                    ),
                )
            else:
                extra = ""
                if attempt == 3:
                    extra = "\n\nCRITICAL: Return ONLY valid JSON. Keep responses concise."
                response = client.models.generate_content(
                    model='gemini-2.5-flash',
                    contents=prompt + extra,
                    config=types.GenerateContentConfig(
                        response_mime_type='application/json',
                        temperature=temp,
                        max_output_tokens=4096,
                    ),
                )
            result = _try_parse(response.text)
            # Validate we got topics
            if not result.get('topics') or len(result['topics']) < 4:
                raise ValueError(f"Only {len(result.get('topics', []))} topics (need 4)")
            return result
        except Exception as e:
            last_error = e
            print(f"[morning_topics] Attempt {attempt} failed: {e}", file=sys.stderr, flush=True)

    raise RuntimeError(f"Gemini returned unparseable response after 3 attempts: {last_error}")


def format_discord(topics_data, today_str, theme):
    topics = topics_data.get('topics', [])
    emojis = ['1️⃣', '2️⃣', '3️⃣', '4️⃣']
    theme_label = f" | Theme: **{theme}**" if theme else ""
    lines = [f"Good morning! Here are today's reel ideas ({today_str}{theme_label}):\n"]
    for t in topics:
        r = t.get('rank', 1) - 1
        e = emojis[r] if r < len(emojis) else '\u25aa\ufe0f'
        lines.append(f"{e} **{t.get('topic')}**")
        lines.append(f"   Detail: _{t.get('hook_detail', t.get('hook', 'N/A'))}_")
        lines.append(f"   Dramatic: _{t.get('hook_dramatic', t.get('hook', 'N/A'))}_")
        if t.get('series'):
            lines.append(f"   📺 **Series candidate** — can be 2-3 parts")
        lines.append(f"   _{t.get('source')}_\n")
    lines.append("Reply **1**, **2**, **3**, or **4** to generate. Or: `make a reel: [your topic]`")
    lines.append("_Auto-generates #1 in 4 hours if no reply._")
    return '\n'.join(lines)


def post_to_discord(message):
    """Post message to Discord #phantom-planning. Fails silently."""
    webhook_url = os.environ.get('DISCORD_PHANTOM_PLANNING_WEBHOOK')
    if not webhook_url:
        print("[morning_topics] No DISCORD_PHANTOM_PLANNING_WEBHOOK set, skipping", file=sys.stderr)
        return False
    try:
        data = json.dumps({"content": message[:2000]}).encode()
        req = urllib.request.Request(webhook_url, data=data,
            headers={"Content-Type": "application/json", "User-Agent": USER_AGENT})
        urllib.request.urlopen(req, timeout=10)
        print("[morning_topics] Posted to Discord #phantom-planning", file=sys.stderr, flush=True)
        return True
    except Exception as e:
        print(f"[morning_topics] Discord post failed: {e}", file=sys.stderr)
        return False


def save_topics_cache(topics_data, target_date, theme):
    """Save topics to /tmp for auto_generate.py to consume."""
    cache_path = f"/tmp/phantom-topics-{target_date.strftime('%Y-%m-%d')}.json"
    topics_data['theme'] = theme
    try:
        with open(cache_path, 'w') as f:
            json.dump(topics_data, f, indent=2)
        print(f"[morning_topics] Cached to {cache_path}", file=sys.stderr, flush=True)
    except Exception as e:
        print(f"[morning_topics] Cache write failed: {e}", file=sys.stderr)



def get_recent_topics(days=14):
    """Load topics from recent auto-generate logs and topic caches to prevent repeats."""
    from pathlib import Path
    from datetime import timedelta
    recent = set()

    # Check topic cache files
    for i in range(days):
        d = (date.today() - timedelta(days=i)).strftime('%Y-%m-%d')
        cache = Path(f"/tmp/phantom-topics-{d}.json")
        if cache.exists():
            try:
                data = json.load(open(cache))
                for t in data.get('topics', []):
                    topic = t.get('topic', '')
                    recent.add(topic.lower().strip())
            except Exception:
                pass

    # Also scan auto-generate log for generated topics
    log_path = Path("/var/log/phantom-auto.log")
    if log_path.exists():
        import re
        try:
            text = log_path.read_text()
            for m in re.finditer(r'"topic":\s*"([^"]+)"', text):
                recent.add(m.group(1).lower().strip())
        except Exception:
            pass

    return recent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--date', default=None)
    args = parser.parse_args()

    if not GEMINI_KEY:
        print(json.dumps({'error': 'GEMINI_API_KEY not set'}))
        sys.exit(1)

    target = datetime.strptime(args.date, '%Y-%m-%d').date() if args.date else date.today()
    today_str = target.strftime('%B %d, %Y')

    # Determine today's theme from content calendar
    theme = THEME_SCHEDULE.get(target.weekday(), 'Wildcard')

    print(f"[morning_topics] {today_str} | Theme: {theme}", file=sys.stderr, flush=True)

    wiki_events = get_wikipedia_events(target.month, target.day)
    print(f"[morning_topics] Wikipedia: {len(wiki_events)} events", file=sys.stderr, flush=True)

    # Check for trending historical topics
    trending = get_trending_historical(target)
    if trending:
        trending_names = [t["title"] for t in trending]
        print(f"[morning_topics] Trending: {trending_names}", file=sys.stderr, flush=True)
    else:
        trending = []

    # Fetch Reddit topics for audience-validated inspiration
    reddit_topics = get_reddit_topics(limit_per_sub=5)
    if reddit_topics:
        reddit_subs = [r['subreddit'] for r in reddit_topics]
        print(f"[morning_topics] Reddit: {len(reddit_topics)} posts from {set(reddit_subs)}", file=sys.stderr, flush=True)
    else:
        reddit_topics = []

    # Fetch current news headlines for trend-jacking
    news_headlines = get_news_headlines(max_headlines=10)
    if news_headlines:
        print(f"[morning_topics] News: {len(news_headlines)} headlines", file=sys.stderr, flush=True)
    else:
        news_headlines = []

    recent_topics = get_recent_topics(days=14)
    if recent_topics:
        print(f"[morning_topics] Dedup: {len(recent_topics)} recent topics loaded", file=sys.stderr, flush=True)
    topics_data = rank_with_gemini(wiki_events, today_str, theme, trending, recent_topics, reddit_topics, news_headlines)
    discord_msg = format_discord(topics_data, today_str, theme)

    # Save cache for auto_generate.py (includes theme)
    save_topics_cache(topics_data, target, theme)

    # Post to Discord
    post_to_discord(discord_msg)

    print(f"\n{discord_msg}\n", file=sys.stderr, flush=True)
    print(json.dumps({
        'status': 'ok', 'date': today_str, 'theme': theme,
        'topics': topics_data.get('topics', []),
        'discord_message': discord_msg,
        'wikipedia_events': len(wiki_events),
        'reddit_topics': len(reddit_topics),
        'news_headlines': len(news_headlines),
    }))


if __name__ == '__main__':
    main()
