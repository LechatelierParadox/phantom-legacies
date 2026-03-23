#!/root/.openclaw/workspace/skills/phantom-legacies/venv/bin/python3
"""auto_generate.py — Daily auto-pilot: pick topic from morning cache, run pipeline
Usage: python3 auto_generate.py [--date YYYY-MM-DD] [--count 1] [--pick 1] [--hook-override detail|dramatic]
Cron: 0 13 * * * (1pm daily, 4 hours after morning_topics)

--count N: generate N reels sequentially (default 1 = top pick only)
--pick N:  override which rank to generate (default: starts from rank 1)
--date:    override date for topic cache lookup (default: today)
--hook-override: force a specific hook style instead of even/odd day auto-selection
"""
import os, sys, json, argparse, subprocess, time, urllib.request

# Visual variant rotation: cycle through variants based on day-of-year
VARIANTS = ['classic', 'crimson', 'frost', 'ember']
from datetime import datetime, date
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
CACHE_DIR = Path('/tmp')

# Load .env if present
env_file = Path("/root/openclaw/.env")
if env_file.exists():
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def discord_notify(webhook_env_key, message):
    """Post a message to a Discord webhook. Fails silently."""
    url = os.environ.get(webhook_env_key)
    if not url:
        return
    try:
        data = json.dumps({"content": message[:2000]}).encode()
        req = urllib.request.Request(url, data=data,
            headers={"Content-Type": "application/json", "User-Agent": "PhantomLegacies/1.0"})
        urllib.request.urlopen(req, timeout=10)
    except Exception:
        pass


def load_topics(target_date):
    """Load topics from morning_topics cache file. Returns (topics_list, theme)."""
    cache_path = CACHE_DIR / f"phantom-topics-{target_date.strftime('%Y-%m-%d')}.json"
    if cache_path.exists():
        with open(cache_path) as f:
            data = json.load(f)
        topics = data.get('topics', [])
        theme = data.get('theme', '')
        if topics:
            print(f"[auto_generate] Loaded {len(topics)} topics from cache (theme: {theme})", file=sys.stderr, flush=True)
            return topics, theme

    # Cache miss — run morning_topics.py to generate fresh
    print("[auto_generate] No cache found, running morning_topics.py...", file=sys.stderr, flush=True)
    date_str = target_date.strftime('%Y-%m-%d')
    result = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / 'morning_topics.py'), '--date', date_str],
        capture_output=True, text=True, timeout=120,
    )
    if result.returncode != 0:
        print(f"[auto_generate] morning_topics.py failed: {result.stderr[-500:]}", file=sys.stderr)
        return [], ''

    try:
        output = json.loads(result.stdout)
        return output.get('topics', []), output.get('theme', '')
    except json.JSONDecodeError:
        print(f"[auto_generate] Failed to parse morning_topics output", file=sys.stderr)
        return [], ''


def run_pipeline(topic, theme, hook_style, hook_text, skip_ig=False, visual_mode='stock'):
    """Run pipeline.py for a single topic. Returns (success, result_json, duration)."""
    print(f"\n[auto_generate] {'='*60}", file=sys.stderr, flush=True)
    print(f"[auto_generate] Generating: {topic}", file=sys.stderr, flush=True)
    print(f"[auto_generate] Theme: {theme} | Hook: {hook_style}", file=sys.stderr, flush=True)
    print(f"[auto_generate] {'='*60}", file=sys.stderr, flush=True)

    start = time.time()
    try:
        # Pick visual variant based on day of year (rotates through 4 styles)
        from datetime import datetime
        variant = VARIANTS[datetime.now().timetuple().tm_yday % len(VARIANTS)]
        cmd = [sys.executable, str(SCRIPTS_DIR / 'pipeline.py'), '--topic', topic, '--variant', variant]
        if theme:
            cmd += ['--theme', theme]
        if hook_style:
            cmd += ['--hook-style', hook_style]
        if hook_text:
            cmd += ['--hook-text', hook_text]
        if visual_mode and visual_mode != 'stock':
            cmd += ['--visual-mode', visual_mode]
        if skip_ig:
            cmd += ['--skip-ig']
        else:
            pass  # carousel disabled — reel-only for IG growth

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)  # 30min max
        duration = round(time.time() - start, 1)

        # Parse the last line of stdout as JSON (pipeline outputs JSON result)
        stdout_lines = result.stdout.strip().splitlines()
        result_json = None
        for line in reversed(stdout_lines):
            try:
                result_json = json.loads(line)
                break
            except json.JSONDecodeError:
                continue

        if result.returncode == 0 and result_json:
            # Log pipeline stderr for debugging (R2/IG/FB status)
            if result.stderr:
                for line in result.stderr.strip().splitlines()[-50:]:
                    if any(k in line for k in ["[pipeline]", "R2", "Instagram", "Facebook", "Twitter", "twitter", "YouTube", "Duration", "FAILED"]):
                        print(line, file=sys.stderr, flush=True)
            print(f"[auto_generate] Done in {duration}s", file=sys.stderr, flush=True)
            return True, result_json, duration
        else:
            err_tail = result.stderr[-500:] if result.stderr else 'no stderr'
            print(f"[auto_generate] Failed in {duration}s: {err_tail}", file=sys.stderr, flush=True)
            return False, {'error': err_tail}, duration

    except subprocess.TimeoutExpired:
        duration = round(time.time() - start, 1)
        print(f"[auto_generate] Timed out after {duration}s", file=sys.stderr, flush=True)
        return False, {'error': 'Pipeline timed out (30min)'}, duration
    except Exception as e:
        duration = round(time.time() - start, 1)
        print(f"[auto_generate] Exception: {e}", file=sys.stderr, flush=True)
        return False, {'error': str(e)}, duration


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--date', default=None, help='Date for topic lookup (YYYY-MM-DD)')
    parser.add_argument('--count', type=int, default=1, help='Number of reels to generate (1-3)')
    parser.add_argument('--pick', type=int, default=1, help='Starting rank to generate (1-4)')
    parser.add_argument('--hook-override', choices=['detail', 'dramatic'], default=None,
                        help='Force hook style (overrides even/odd day auto-selection)')
    parser.add_argument('--ig-limit', type=int, default=4,
                        help='Max reels to post to Instagram (default: 4, all reels go to IG)')
    args = parser.parse_args()

    target = datetime.strptime(args.date, '%Y-%m-%d').date() if args.date else date.today()
    count = max(1, min(4, args.count))
    start_rank = max(1, min(4, args.pick))

    # Determine hook style: even day -> detail, odd day -> dramatic (or override)
    hook_style = args.hook_override or ('detail' if target.day % 2 == 0 else 'dramatic')

    ig_limit = max(0, args.ig_limit)
    print(f"[auto_generate] {target.strftime('%B %d, %Y')} -- generating {count} reel(s) from rank {start_rank} (IG limit: {ig_limit})",
          file=sys.stderr, flush=True)
    print(f"[auto_generate] Hook style: {hook_style} ({'override' if args.hook_override else 'auto: day ' + str(target.day)})",
          file=sys.stderr, flush=True)

    topics, theme = load_topics(target)
    if not topics:
        msg = f"Auto-generate failed -- no topics available for {target.strftime('%B %d, %Y')}"
        discord_notify('DISCORD_PHANTOM_PLANNING_WEBHOOK', msg)
        print(json.dumps({'error': 'No topics available'}))
        sys.exit(1)

    print(f"[auto_generate] Theme: {theme}", file=sys.stderr, flush=True)

    # Select topics by rank
    selected = []
    for i in range(start_rank - 1, min(start_rank - 1 + count, len(topics))):
        selected.append(topics[i])

    if not selected:
        print(json.dumps({'error': f'No topic at rank {start_rank}'}))
        sys.exit(1)

    # Run pipeline for each selected topic
    results = []
    total_start = time.time()

    for idx, topic_data in enumerate(selected):
        topic = topic_data.get('topic', '')
        if not topic:
            results.append({'topic': '(empty)', 'success': False, 'error': 'Empty topic'})
            continue

        # Select the right hook text based on style
        hook_key = f'hook_{hook_style}'
        hook_text = topic_data.get(hook_key, topic_data.get('hook', ''))

        # Cooldown between runs (skip for first)
        if idx > 0:
            print(f"\n[auto_generate] Cooldown 60s before next render...", file=sys.stderr, flush=True)
            time.sleep(60)

        # Skip IG for reels beyond the ig_limit (rank-aware for separate cron invocations)
        actual_rank = start_rank + idx  # 1-indexed rank of this topic
        skip_ig = (actual_rank > ig_limit)
        if skip_ig:
            print(f"[auto_generate] Reel rank {actual_rank}: YouTube-only (IG limit = {ig_limit})", file=sys.stderr, flush=True)

        # A/B test: odd ranks (1,3) = imagen, even ranks (2,4) = stock
        # Rank 1: current events + Imagen | Rank 2: current events + Pexels
        # Rank 3: historical + Imagen   | Rank 4: historical + Pexels
        visual_mode = 'imagen' if actual_rank % 2 == 1 else 'stock'
        success, result_json, duration = run_pipeline(topic, theme, hook_style, hook_text, skip_ig=skip_ig, visual_mode=visual_mode)
        results.append({
            'topic': topic,
            'rank': topic_data.get('rank', idx + 1),
            'success': success,
            'duration': duration,
            'hook_style': hook_style,
            'visual_mode': visual_mode,
            'theme': theme,
            'youtube_url': result_json.get('youtube_url') if success else None,
            'facebook_url': result_json.get('facebook_url') if success else None,
            'twitter_url': result_json.get('twitter_url') if success else None,
            'instagram_url': result_json.get('instagram_url') if success else None,
            'error': result_json.get('error') if not success else None,
        })

    total_duration = round(time.time() - total_start, 1)

    # Build batch summary
    successes = sum(1 for r in results if r['success'])
    lines = [f"Auto-generate complete -- {successes}/{len(results)} reels ({target.strftime('%B %d')})\n"]
    if theme:
        lines.append(f"Theme: **{theme}** | Hook: **{hook_style}**\n")
    for r in results:
        icon = 'OK' if r['success'] else 'FAIL'
        line = f"{icon} #{r.get('rank', '?')}: {r['topic'][:60]}"
        if r['success'] and r.get('youtube_url'):
            line += f"\n   YT: {r['youtube_url']}"
            if r.get("instagram_url"):
                line += f"\n   IG: {r['instagram_url']}"
            if r.get("facebook_url"):
                line += f"\n   FB: {r['facebook_url']}"
            if r.get("twitter_url"):
                line += f"\n   X: {r['twitter_url']}"
        elif not r['success']:
            line += f"\n   Err: {(r.get('error') or 'unknown')[:100]}"
        lines.append(line)
    lines.append(f"\nTotal: {total_duration}s")

    summary = '\n'.join(lines)
    print(f"\n{summary}", file=sys.stderr, flush=True)

    # Post summary to Discord
    webhook = 'DISCORD_PHANTOM_RENDERS_WEBHOOK' if successes > 0 else 'DISCORD_PHANTOM_PLANNING_WEBHOOK'
    discord_notify(webhook, summary)

    # Output JSON
    print(json.dumps({
        'status': 'ok' if successes == len(results) else 'partial' if successes > 0 else 'failed',
        'date': target.strftime('%Y-%m-%d'),
        'theme': theme,
        'hook_style': hook_style,
        'generated': successes,
        'total': len(results),
        'duration': total_duration,
        'results': results,
    }))


if __name__ == '__main__':
    main()
