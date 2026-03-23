#!/root/.openclaw/workspace/skills/phantom-legacies/venv/bin/python3
"""pipeline.py — PhantomLegacies main pipeline orchestrator
Usage: python3 pipeline.py --topic "What if Caesar survived?" [--provider hybrid|openai|gemini|fal|kling] [--theme Military] [--hook-style detail|dramatic] [--hook-text "..."]
Providers: hybrid=Pexels stock+Kling AI (~$0.15), openai=pure Sora (~$2.74), gemini=pure Veo (~$9.82), kling=pure Kling (~$0.87), fal=pure LTX 2.3 (~$1.80)
"""
import os, sys, json, argparse, subprocess, time, concurrent.futures, urllib.request, urllib.error
from pathlib import Path
from glob import glob

SCRIPTS_DIR = Path(__file__).parent

# Load .env if present
env_file = Path("/root/openclaw/.env")
if env_file.exists():
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())
JOBS_BASE = Path('/root/remotion/public/jobs')


# -- Discord Notifications --

def discord_notify(webhook_env_key, message):
    """Post a message to a Discord webhook. Fails silently."""
    url = os.environ.get(webhook_env_key)
    if not url:
        return
    try:
        data = json.dumps({"content": message[:2000]}).encode()
        req = urllib.request.Request(url, data=data, headers={
            "Content-Type": "application/json",
            "User-Agent": "PhantomLegacies/1.0",
        })
        urllib.request.urlopen(req, timeout=10)
    except Exception as e:
        print(f"[pipeline] Discord notify failed: {e}", file=sys.stderr)


# -- Notion Integration --

NOTION_TOKEN = os.environ.get('NOTION_TOKEN')
NOTION_DB_ID = os.environ.get('NOTION_DB_ID')

def notion_create_row(topic, job_id, provider, theme=None, hook_style=None):
    """Create a Notion row for this reel. Returns page_id or None."""
    if not NOTION_TOKEN or not NOTION_DB_ID:
        return None
    from datetime import date
    properties = {
        'Topic': {'title': [{'text': {'content': topic}}]},
        'Job ID': {'rich_text': [{'text': {'content': job_id}}]},
        'Provider': {'select': {'name': provider}},
        'Status': {'select': {'name': 'generating'}},
        'Date': {'date': {'start': date.today().isoformat()}},
    }
    if theme:
        properties['Theme'] = {'select': {'name': theme}}
    if hook_style:
        properties['Hook Style'] = {'select': {'name': hook_style}}

    payload = json.dumps({
        'parent': {'database_id': NOTION_DB_ID},
        'properties': properties
    }).encode()
    req = urllib.request.Request(
        'https://api.notion.com/v1/pages',
        data=payload,
        headers={
            'Authorization': f'Bearer {NOTION_TOKEN}',
            'Notion-Version': '2022-06-28',
            'Content-Type': 'application/json',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
            page_id = data['id']
            print(f"[pipeline] Notion row created: {page_id}", file=sys.stderr, flush=True)
            return page_id
    except Exception as e:
        print(f"[pipeline] Notion create failed: {e}", file=sys.stderr)
        return None


def get_previous_best_topic():
    """Query Notion for the best-performing published reel's topic (for watchNext)."""
    if not NOTION_TOKEN or not NOTION_DB_ID:
        return ''
    try:
        payload = json.dumps({
            'database_id': NOTION_DB_ID,
            'filter': {'property': 'Status', 'select': {'equals': 'published'}},
            'sorts': [{'property': 'YT Views', 'direction': 'descending'}],
            'page_size': 1,
        }).encode()
        req = urllib.request.Request(
            f'https://api.notion.com/v1/databases/{NOTION_DB_ID}/query',
            data=payload,
            headers={
                'Authorization': f'Bearer {NOTION_TOKEN}',
                'Notion-Version': '2022-06-28',
                'Content-Type': 'application/json',
            },
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
        results = data.get('results', [])
        if results:
            title_items = results[0].get('properties', {}).get('Topic', {}).get('title', [])
            if title_items:
                return title_items[0].get('plain_text', '')[:60]
        return ''
    except Exception as e:
        print(f"[pipeline] get_previous_best failed: {e}", file=sys.stderr)
        return ''


def notion_update(page_id, props):
    """Update a Notion page's properties. props = dict of Notion property objects."""
    if not page_id or not NOTION_TOKEN:
        return
    payload = json.dumps({'properties': props}).encode()
    req = urllib.request.Request(
        f'https://api.notion.com/v1/pages/{page_id}',
        data=payload,
        headers={
            'Authorization': f'Bearer {NOTION_TOKEN}',
            'Notion-Version': '2022-06-28',
            'Content-Type': 'application/json',
        },
        method='PATCH',
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            pass
    except Exception as e:
        print(f"[pipeline] Notion update failed: {e}", file=sys.stderr)


# Global step timing ledger
_step_timings = []

def run_script(name, script_args, label=None):
    """Run a pipeline script and return its parsed JSON stdout."""
    label = label or name
    cmd = [sys.executable, str(SCRIPTS_DIR / name)] + script_args
    print(f"[pipeline] > {label}", file=sys.stderr, flush=True)
    t0 = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True, env=os.environ.copy())
    elapsed = round(time.time() - t0, 1)
    _step_timings.append((label, elapsed))
    for line in (proc.stderr or '').strip().split('\n'):
        if line.strip():
            print(f"    {line}", file=sys.stderr, flush=True)
    if proc.returncode != 0:
        try:
            raw_err = proc.stdout.strip()
            last_err = raw_err.split(chr(10))[-1] if raw_err else raw_err
            err = json.loads(last_err)
        except Exception:
            try:
                err = json.loads(proc.stdout)
            except Exception:
                err = {"error": proc.stdout or f"{name} exited {proc.returncode}"}
        print(f"[pipeline] {label} FAILED ({elapsed}s): {err.get('error')}", file=sys.stderr, flush=True)
        raise RuntimeError(f"{label}: {err.get('error', 'failed')}")
    try:
        raw = proc.stdout.strip()
        last_line = raw.split(chr(10))[-1] if raw else raw
        out = json.loads(last_line)
    except Exception:
        try:
            out = json.loads(proc.stdout)
        except Exception:
            print(f"[pipeline] WARNING: {label} stdout not JSON: {repr(proc.stdout[:200])}", file=sys.stderr, flush=True)
            out = {"raw": proc.stdout}
    print(f"[pipeline] {label} OK ({elapsed}s)", file=sys.stderr, flush=True)
    return out


def print_timing_summary():
    """Print a breakdown of time spent in each pipeline step."""
    if not _step_timings:
        return
    total = sum(t for _, t in _step_timings)
    print(f"\n[pipeline] === Step Timing Breakdown ({total:.0f}s total) ===", file=sys.stderr, flush=True)
    for label, elapsed in _step_timings:
        pct = (elapsed / total * 100) if total > 0 else 0
        bar = '#' * int(pct / 3)
        print(f"  {elapsed:>7.1f}s ({pct:4.1f}%) {bar} {label}", file=sys.stderr, flush=True)
    print(f"[pipeline] === End Timing ===\n", file=sys.stderr, flush=True)



def reshare_to_story(media_id, permalink):
    """Reshare an IG reel to Stories for additional algorithmic boost.
    Uses the Instagram Graph API stories endpoint.
    Note: IG API for stories is limited -- this creates a story mention.
    """
    ig_token = os.environ.get('IG_ACCESS_TOKEN')
    ig_user_id = os.environ.get('IG_USER_ID')
    if not ig_token or not ig_user_id:
        return

    # Instagram Graph API doesn't have a direct "reshare to story" endpoint
    # for programmatic use. The Stories Content Publishing API only supports
    # photo/video uploads, not reshares of existing posts.
    # Log this as a feature gap -- manual reshare recommended.
    print(f"[pipeline] IG Story: auto-reshare not supported via API (manual recommended)", file=sys.stderr, flush=True)
    print(f"[pipeline] IG Story: reel permalink: {permalink}", file=sys.stderr, flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--topic', required=True)
    parser.add_argument('--job-id', default='auto')
    parser.add_argument('--provider', default='hybrid', choices=['hybrid', 'openai', 'gemini', 'fal', 'kling'])
    parser.add_argument('--skip-ai-video', action='store_true', help='Skip Sora/Veo calls (use stock only)')
    parser.add_argument('--skip-upload', action='store_true', help='Skip YouTube/Instagram upload')
    parser.add_argument('--skip-ig', action='store_true', help='Skip Instagram upload + carousel (YouTube only)')
    parser.add_argument('--skip-fb', action='store_true', help='Skip Facebook upload')
    parser.add_argument('--skip-carousel', action='store_true', default=False, help='Skip carousel generation')
    parser.add_argument('--carousel', action='store_true', help='Enable carousel generation')
    parser.add_argument('--theme', default=None, help='Content calendar theme (e.g., Military, Science)')
    parser.add_argument('--hook-style', choices=['detail', 'dramatic'], default=None, help='A/B hook style')
    parser.add_argument('--hook-text', default=None, help='Pre-generated hook text for scene 0')
    parser.add_argument('--variant', default=None, help='Visual variant (classic/crimson/frost/ember)')
    parser.add_argument('--visual-mode', default='stock', choices=['stock', 'imagen', 'auto'],
                        help='Visual source: stock=Pexels, imagen=Imagen 4.0 AI, auto=random')
    args = parser.parse_args()

    provider_video_map = {
        'gemini': 'veo', 'openai': 'sora', 'hybrid': 'kling',
        'fal': 'fal', 'kling': 'kling',
    }
    video_provider = provider_video_map.get(args.provider, 'kling')
    tts_provider = 'openai' if args.provider == 'openai' else 'gemini'

    print(f"\n[pipeline] === PhantomLegacies Pipeline ===", file=sys.stderr, flush=True)
    print(f"[pipeline] Topic: {args.topic}", file=sys.stderr, flush=True)
    print(f"[pipeline] Provider: {args.provider} | Video: {video_provider} | TTS: {tts_provider}", file=sys.stderr, flush=True)
    if args.theme:
        print(f"[pipeline] Theme: {args.theme}", file=sys.stderr, flush=True)
    if args.hook_style:
        print(f"[pipeline] Hook style: {args.hook_style}", file=sys.stderr, flush=True)

    # Pre-flight: disk space check (need at least 5GB free)
    try:
        st = os.statvfs('/renders')
        free_gb = (st.f_bavail * st.f_frsize) / (1024**3)
        if free_gb < 5.0:
            print(f"[pipeline] DISK LOW: {free_gb:.1f}GB free (need 5GB+). Aborting.", file=sys.stderr, flush=True)
            discord_notify('DISCORD_PHANTOM_PLANNING_WEBHOOK',
                f"DISK CRITICAL: {free_gb:.1f}GB free. Pipeline aborted.")
            print(json.dumps({"status": "error", "error": f"Disk too low: {free_gb:.1f}GB"}))
            sys.exit(1)
        print(f"[pipeline] Disk: {free_gb:.1f}GB free", file=sys.stderr, flush=True)
    except Exception:
        pass

    total_cost = {}
    youtube_url = None
    twitter_url = None
    ig_media_id = None
    instagram_url = None
    carousel_permalink = None
    facebook_url = None

    # Step 1: Script — pass hook-style and hook-text if provided
    script_cmd = ['--topic', args.topic, '--job-id', args.job_id]
    if args.hook_style:
        script_cmd += ['--hook-style', args.hook_style]
    if args.hook_text:
        script_cmd += ['--hook-text', args.hook_text]
    script_out = run_script('gen_script.py', script_cmd, 'Script (Gemini 2.5)')
    job_id = script_out['job_id']
    job_dir = JOBS_BASE / job_id
    total_cost['script'] = 0.01

    with open(job_dir / 'script.json') as f:
        script = json.load(f)

    print(f"[pipeline] Job ID: {job_id}", file=sys.stderr, flush=True)

    # Create Notion row with theme + hook style
    notion_page_id = notion_create_row(args.topic, job_id, args.provider,
                                        theme=args.theme, hook_style=args.hook_style)

    try:
        # Step 2: TTS (with fallback to other provider)
        fallback_tts = 'gemini' if tts_provider == 'openai' else 'openai'
        try:
            run_script('gen_tts.py', ['--job-dir', str(job_dir), '--provider', tts_provider], f'TTS ({tts_provider})')
        except RuntimeError as e:
            print(f"[pipeline] TTS {tts_provider} failed, falling back to {fallback_tts}", file=sys.stderr, flush=True)
            run_script('gen_tts.py', ['--job-dir', str(job_dir), '--provider', fallback_tts], f'TTS ({fallback_tts})')
        total_cost['tts'] = 0.01

        # Step 3: Whisper transcription
        run_script('gen_whisper.py', ['--job-dir', str(job_dir)], 'Whisper captions')
        total_cost['whisper'] = 0.004

        # Step 4: Reload script (now has caption words)
        with open(job_dir / 'script.json') as f:
            script = json.load(f)
        scenes = script.get('scenes', [])

        # Step 4b+5-7: Assets, music, AND captions in parallel
        # Caption generation only needs script.json (not TTS), so it runs alongside assets
        video_cost = 0.0
        errors = []

        def process_scene(scene):
            nonlocal video_cost
            idx = scene['index']
            stype = scene.get('type')
            vmode = scene.get('video_mode')

            # A/B test: if visual_mode is 'imagen', generate AI image instead of video
            visual_mode = getattr(args, 'visual_mode', 'stock')
            if visual_mode == 'auto':
                import random
                visual_mode = random.choice(['stock', 'imagen'])

            if visual_mode == 'imagen' and stype == 'video':
                # Convert video scene to AI-generated image
                out_path = str(job_dir / f'still_{idx:02d}.png')
                prompt = scene.get('visualDescription', '') or scene.get('searchQuery', 'cinematic historical scene')
                try:
                    run_script('gen_image_imagen.py',
                        ['--prompt', prompt, '--output', out_path],
                        f'Imagen 4.0 s{idx}')
                    scene['type'] = 'image'
                    scene['src'] = f'still_{idx:02d}.png'
                    scene['visual_source'] = 'imagen'
                    return
                except RuntimeError as e:
                    print(f"[pipeline] Imagen s{idx} failed, falling back to stock: {e}", file=sys.stderr, flush=True)
                    # Fall through to stock video path below

            if stype == 'video':
                out_path = str(job_dir / f'clip_{idx:02d}.mp4')
                use_stock = (args.provider == 'hybrid' and vmode == 'stock') or args.skip_ai_video
                if use_stock:
                    q = scene.get('searchQuery') or scene.get('visualDescription', 'historical battle cinematic')[:60]
                    r = run_script('gen_stock_video.py',
                        ['--query', q, '--output', out_path, '--duration-min', str(scene.get('durationSeconds', 5)), '--duration-max', str(scene.get('durationSeconds', 5))],
                        f'Stock video s{idx}')
                else:
                    try:
                        r = run_script('gen_video.py',
                            ['--prompt', scene.get('visualDescription', ''), '--output', out_path,
                             '--duration', str(scene.get('durationSeconds', 5)), '--provider', video_provider],
                            f'AI video ({video_provider}) s{idx}')
                        video_cost += r.get('cost_usd', 0)
                    except RuntimeError as e:
                        print(f"[pipeline] AI video s{idx} blocked/failed, falling back to stock: {e}", file=sys.stderr, flush=True)
                        q = scene.get('searchQuery') or scene.get('visualDescription', 'historical battle cinematic')[:60]
                        r = run_script('gen_stock_video.py',
                            ['--query', q, '--output', out_path,
                             '--duration-min', str(scene.get('durationSeconds', 5)),
                             '--duration-max', str(scene.get('durationSeconds', 5))],
                            f'Stock fallback s{idx}')
                scene['src'] = f'clip_{idx:02d}.mp4'

            elif stype == 'image':
                out_path = str(job_dir / f'still_{idx:02d}.png')
                run_script('gen_image.py',
                    ['--prompt', scene.get('visualDescription', ''), '--output', out_path],
                    f'Image s{idx}')
                scene['src'] = f'still_{idx:02d}.png'

        def gen_music():
            # Try music library first (pre-generated themed tracks — $0 vs $0.05)
            if args.theme:
                try:
                    lib_out = run_script('gen_music_library.py',
                        ['--pick', '--theme', args.theme],
                        f'Music library ({args.theme})')
                    lib_path = lib_out.get('path', '')
                    if lib_path and os.path.exists(lib_path):
                        import shutil
                        shutil.copy2(lib_path, str(job_dir / 'music.mp3'))
                        total_cost['music'] = 0.0
                        return
                except Exception as e:
                    print(f"[pipeline] Music library failed, falling back to generation: {e}", file=sys.stderr, flush=True)
            # Fallback: generate fresh music via API
            prompt = script.get('music', {}).get('prompt', 'Epic orchestral dramatic dark battle music 30 seconds')
            run_script('gen_music.py',
                ['--prompt', prompt, '--output', str(job_dir / 'music.mp3'), '--duration', '30'],
                'Music (ElevenLabs)')

        def gen_captions():
            """Generate platform captions (IG, Twitter, FB text) from script."""
            caption_path = job_dir / 'caption.json'
            if not caption_path.exists():
                try:
                    run_script('gen_caption.py', ['--job-dir', str(job_dir)], 'Platform captions (Gemini)')
                except Exception as e:
                    print(f"[pipeline] Caption generation failed (non-fatal): {e}", file=sys.stderr, flush=True)

        print(f"[pipeline] Starting parallel asset generation ({len(scenes)} scenes + music + captions)...", file=sys.stderr, flush=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            futs = [ex.submit(process_scene, s) for s in scenes] + [ex.submit(gen_music), ex.submit(gen_captions)]
            for f in concurrent.futures.as_completed(futs):
                try:
                    f.result()
                except Exception as e:
                    print(f"[pipeline] Warning: {e}", file=sys.stderr, flush=True)
                    errors.append(str(e))

        total_cost['video'] = round(video_cost, 3)
        total_cost['image'] = 0.0
        total_cost['music'] = 0.05

        # Update script.json with final scene srcs, file refs, variant + watchNext
        script.setdefault('voiceover', {})['file'] = 'voiceover.wav'
        script.setdefault('music', {})['file'] = 'music.mp3'
        if args.variant:
            script['variant'] = args.variant
        # Add watchNext from previous best performer
        watch_next = get_previous_best_topic()
        if watch_next:
            script.setdefault('outro', {})['watchNext'] = watch_next
        with open(job_dir / 'script.json', 'w') as f:
            json.dump(script, f, indent=2)

        # Update Notion: rendering
        notion_update(notion_page_id, {'Status': {'select': {'name': 'rendering'}}})

        # Step 8: Render (with retry)
        render_out = None
        for attempt in range(1, 3):
            try:
                render_out = run_script('trigger_render.py', ['--job-id', job_id], f'Remotion render (attempt {attempt})')
                break
            except RuntimeError as e:
                if attempt == 1:
                    print(f"[pipeline] Render failed, retrying in 30s...", file=sys.stderr, flush=True)
                    time.sleep(30)
                else:
                    raise

        render_url = render_out.get('render_url', '')
        render_filename = render_url.lstrip('/').split('/')[-1] if render_url else ''
        # Upload to R2 for public access (IPv4 inbound broken → IG can't fetch from VPS)
        if render_filename and os.environ.get('R2_ACCESS_KEY_ID'):
            render_file_path = f'/renders/{render_filename}'
            if os.path.exists(render_file_path):
                try:
                    r2_out = run_script('upload_to_r2.py', [
                        '--file', render_file_path,
                        '--key', f'renders/{render_filename}',
                    ], 'R2 upload (video)')
                    render_url = r2_out.get('url', '')
                    print(f"[pipeline] R2 URL: {render_url}", file=sys.stderr, flush=True)
                except Exception as e:
                    print(f"[pipeline] R2 upload failed, falling back to VPS URL: {e}", file=sys.stderr, flush=True)
                    render_url = 'http://${VPS_IP:-localhost}/renders/' + render_filename
            else:
                render_url = 'http://${VPS_IP:-localhost}' + render_url if render_url.startswith('/') else render_url
        elif render_url and render_url.startswith('/'):
            render_url = 'http://${VPS_IP:-localhost}' + render_url
        render_time = render_out.get('render_time_seconds', 0)

        # Duration gate: verify render is under 59s (YouTube Shorts limit = 60s)
        render_file = f'/renders/{render_filename}' if render_filename else ''
        if render_file and os.path.exists(render_file):
            try:
                probe = subprocess.run(
                    ['ffprobe', '-v', 'quiet', '-show_entries', 'format=duration',
                     '-of', 'csv=p=0', render_file],
                    capture_output=True, text=True, timeout=10)
                duration_s = float(probe.stdout.strip())
                if duration_s > 59.0:
                    print(f"[pipeline] DURATION GATE: render is {duration_s:.1f}s (max 59s). Skipping uploads.", file=sys.stderr, flush=True)
                    errors.append(f"Duration {duration_s:.1f}s exceeds 59s limit")
                    args.skip_upload = True
                else:
                    print(f"[pipeline] Duration check: {duration_s:.1f}s (under 59s limit)", file=sys.stderr, flush=True)
            except Exception as e:
                print(f"[pipeline] Duration check failed (non-fatal): {e}", file=sys.stderr, flush=True)

        # Update Notion: uploading
        notion_update(notion_page_id, {
            'Status': {'select': {'name': 'uploading'}},
            'Render URL': {'url': render_url if render_url else None},
        })

        # Load platform captions for all platforms
        ig_caption_text = ""
        caption_path_pre = job_dir / 'caption.json'
        if caption_path_pre.exists():
            try:
                with open(caption_path_pre) as _cf:
                    _pre_cap = json.load(_cf)
                ig_caption_text = (_pre_cap.get('instagram_caption', '') or '').replace('**', '')
            except Exception:
                pass

        # === PARALLEL UPLOADS ===
        # Batch 1: YouTube + IG + Facebook run concurrently (no dependencies between them)
        # Batch 2: Twitter (needs youtube_url) + Carousel (needs IG result) run after batch 1

        def upload_youtube():
            """Upload to YouTube + post-upload tasks (comment, thumbnail, playlist)."""
            nonlocal youtube_url
            if args.skip_upload or not os.environ.get('YOUTUBE_REFRESH_TOKEN'):
                return
            try:
                yt_out = run_script('upload_youtube.py', ['--job-id', job_id], 'YouTube upload')
                youtube_url = yt_out.get('url')
                print(f"[pipeline] YouTube: {youtube_url}", file=sys.stderr, flush=True)

                if youtube_url:
                    video_id = youtube_url.rstrip('/').split('/')[-1]
                    # Sub-tasks run sequentially within this thread
                    try:
                        run_script('post_comment.py', ['--video-id', video_id, '--topic', args.topic], 'YouTube comment')
                    except Exception as e:
                        print(f"[pipeline] YouTube comment failed (non-fatal): {e}", file=sys.stderr, flush=True)
                    try:
                        run_script('gen_thumbnail.py', [
                            '--job-id', job_id, '--upload', '--video-id', video_id
                        ], 'Thumbnail gen + upload')
                    except Exception as e:
                        print(f"[pipeline] Thumbnail failed (non-fatal): {e}", file=sys.stderr, flush=True)
                    if args.theme:
                        try:
                            run_script('manage_playlists.py', [
                                '--add', '--video-id', video_id, '--theme', args.theme
                            ], f'Playlist add ({args.theme})')
                        except Exception as e:
                            print(f"[pipeline] Playlist add failed (non-fatal): {e}", file=sys.stderr, flush=True)
            except Exception as e:
                print(f"[pipeline] YouTube upload failed (non-fatal): {e}", file=sys.stderr, flush=True)
                errors.append(f"YouTube upload: {e}")

        def upload_instagram():
            """Upload reel to Instagram."""
            nonlocal ig_media_id, instagram_url, ig_caption_text
            if args.skip_upload or args.skip_ig or not os.environ.get('IG_ACCESS_TOKEN'):
                return
            try:
                caption_path = job_dir / 'caption.json'
                if not caption_path.exists():
                    run_script('gen_caption.py', ['--job-dir', str(job_dir)], 'IG caption (for upload)')

                with open(caption_path) as f:
                    cap_data = json.load(f)
                ig_caption_text = cap_data.get('instagram_caption', '') or script.get('instagram_caption', '')
                ig_caption_text = ig_caption_text.replace('**', '')
                ig_hashtags = ' '.join(cap_data.get('hashtags', script.get('hashtags', [])))
                full_caption = f"{ig_caption_text}\n\n{ig_hashtags}".strip()

                ig_out = run_script('upload_instagram.py', [
                    '--job-id', job_id, '--caption', full_caption, '--render-url', render_url,
                ], 'Instagram upload')
                ig_media_id = ig_out.get('media_id')
                instagram_url = ig_out.get("permalink", "")
                print(f"[pipeline] Instagram: {ig_out.get('permalink', ig_media_id)}", file=sys.stderr, flush=True)
                if ig_media_id:
                    try:
                        reshare_to_story(ig_media_id, ig_out.get('permalink', ''))
                    except Exception as e:
                        print(f"[pipeline] IG Story reshare failed (non-fatal): {e}", file=sys.stderr, flush=True)
            except Exception as e:
                print(f"[pipeline] Instagram upload failed (non-fatal): {e}", file=sys.stderr, flush=True)
                errors.append(f"Instagram upload: {e}")

        def upload_facebook():
            """Upload reel to Facebook."""
            nonlocal facebook_url
            if args.skip_upload or args.skip_fb or not os.environ.get("FB_PAGE_ACCESS_TOKEN"):
                return
            try:
                _hook_fb = script.get("hook", "")
                fb_caption = ig_caption_text if ig_caption_text else (_hook_fb.get("text", args.topic) if isinstance(_hook_fb, dict) else (_hook_fb or args.topic))
                fb_caption = str(fb_caption) if not isinstance(fb_caption, str) else fb_caption
                fb_caption = fb_caption.replace('**', '')
                try:
                    _fb_cap_path = job_dir / 'caption.json'
                    if _fb_cap_path.exists():
                        with open(_fb_cap_path) as _fcf:
                            _fb_cap_data = json.load(_fcf)
                        _fb_tags = ' '.join(_fb_cap_data.get('hashtags', []))
                        if _fb_tags:
                            fb_caption = fb_caption + "\n\nFollow @PhantomLegacies for daily alt-history\n\n" + _fb_tags
                except Exception:
                    pass
                fb_out = run_script("upload_facebook.py", [
                    "--job-id", job_id, "--caption", fb_caption, "--render-url", render_url,
                ], "Facebook Reel upload")
                facebook_url = fb_out.get("permalink", "")
                if facebook_url:
                    print(f"[pipeline] Facebook: {facebook_url}", file=sys.stderr, flush=True)
            except Exception as e:
                print(f"[pipeline] Facebook upload failed (non-fatal): {e}", file=sys.stderr, flush=True)
                errors.append(f"Facebook upload: {e}")

        # Batch 1: YouTube, IG, Facebook in parallel
        print(f"[pipeline] Starting parallel uploads (YT + IG + FB)...", file=sys.stderr, flush=True)
        upload_t0 = time.time()
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
            upload_futs = [ex.submit(upload_youtube), ex.submit(upload_instagram), ex.submit(upload_facebook)]
            for f in concurrent.futures.as_completed(upload_futs):
                try:
                    f.result()
                except Exception as e:
                    print(f"[pipeline] Upload warning: {e}", file=sys.stderr, flush=True)
                    errors.append(str(e))

        # Batch 2: Twitter (needs youtube_url) + Carousel (needs IG) — in parallel
        def upload_twitter():
            """Upload to Twitter/X (needs youtube_url from batch 1)."""
            nonlocal twitter_url
            if args.skip_upload or not os.environ.get('X_API_KEY'):
                return
            try:
                caption_path_tw = job_dir / 'caption.json'
                _hook_tw = script.get('hook', '')
                tw_text = _hook_tw.get('text', args.topic) if isinstance(_hook_tw, dict) else (_hook_tw or args.topic)
                if caption_path_tw.exists():
                    try:
                        with open(caption_path_tw) as f:
                            tw_cap = json.load(f)
                        tw_text = tw_cap.get('twitter_text', tw_text)
                    except Exception:
                        pass
                tw_text = str(tw_text) if not isinstance(tw_text, str) else tw_text
                tw_args = ["--text", tw_text]
                _tw_hashtags = None
                if caption_path_tw.exists():
                    try:
                        with open(caption_path_tw) as _thf:
                            _tw_tags = json.load(_thf).get('hashtags', [])
                        if _tw_tags:
                            _tw_hashtags = ' '.join(_tw_tags[:3])
                    except Exception:
                        pass
                if _tw_hashtags:
                    tw_args += ['--hashtags', _tw_hashtags]
                if render_file and os.path.exists(render_file):
                    tw_args += ['--video', str(render_file)]
                if youtube_url:
                    tw_args += ['--youtube-url', youtube_url]
                tw_out = run_script('upload_twitter.py', tw_args, 'Twitter upload')
                twitter_url = tw_out.get('url', '')
                if twitter_url:
                    print(f"[pipeline] Twitter: {twitter_url}", file=sys.stderr, flush=True)
            except Exception as e:
                print(f"[pipeline] Twitter upload failed (non-fatal): {e}", file=sys.stderr, flush=True)
                errors.append(f"Twitter upload: {e}")

        def upload_carousel():
            """Generate and upload IG carousel (needs IG result from batch 1)."""
            nonlocal carousel_permalink, instagram_url
            if args.skip_upload or args.skip_ig or not args.carousel or not os.environ.get('IG_ACCESS_TOKEN') or not os.environ.get('R2_ACCESS_KEY_ID'):
                return
            try:
                script_json_path = str(job_dir / 'script.json')
                carousel_out = run_script('gen_carousel.py', [
                    '--job-id', job_id, '--topic', args.topic, '--script-json', script_json_path,
                ], 'Carousel generation')

                slide_count = carousel_out.get('slide_count', 0)
                if slide_count >= 2:
                    slide_urls = []
                    slide_files = sorted(glob(str(job_dir / 'slides' / 'slide_*.jpg')))
                    for sf in slide_files:
                        try:
                            fname = os.path.basename(sf)
                            r2_slide = run_script('upload_to_r2.py', [
                                '--file', sf, '--key', f'carousel/{job_id}/{fname}',
                            ], f'R2 slide ({fname})')
                            url = r2_slide.get('url', '')
                            if url:
                                slide_urls.append(url)
                        except Exception as e:
                            print(f"[pipeline] R2 slide upload failed: {e}", file=sys.stderr, flush=True)

                    if len(slide_urls) >= 2:
                        carousel_caption_parts = []
                        hook_raw = script.get('hook', args.topic)
                        hook_text = hook_raw.get('text', str(hook_raw)) if isinstance(hook_raw, dict) else str(hook_raw)
                        carousel_caption_parts.append(hook_text)
                        carousel_caption_parts.append('')
                        carousel_caption_parts.append('Swipe to explore this alternate timeline \u2192')
                        carousel_caption_parts.append('')
                        ig_hashtags = ' '.join(script.get('hashtags', ['#AlternateHistory', '#WhatIf', '#History']))
                        carousel_caption_parts.append(ig_hashtags)
                        carousel_caption = '\n'.join(carousel_caption_parts)

                        c_out = run_script('upload_instagram.py', [
                            '--job-id', job_id, '--caption', carousel_caption,
                            '--carousel-urls', ','.join(slide_urls),
                        ], 'IG carousel upload')
                        carousel_permalink = c_out.get('permalink')
                        instagram_url = instagram_url or c_out.get("permalink", "")
                        print(f"[pipeline] Carousel: {carousel_permalink}", file=sys.stderr, flush=True)
                    else:
                        print(f"[pipeline] Not enough slides uploaded ({len(slide_urls)}), skipping carousel", file=sys.stderr, flush=True)
                else:
                    print(f"[pipeline] Not enough slides generated ({slide_count}), skipping carousel", file=sys.stderr, flush=True)
            except Exception as e:
                print(f"[pipeline] Carousel failed (non-fatal): {e}", file=sys.stderr, flush=True)
                errors.append(f"Carousel: {e}")

        def upload_tiktok():
            """Upload to TikTok."""
            if args.skip_upload or not os.environ.get("TIKTOK_ACCESS_TOKEN"):
                return
            try:
                tk_args = ["--job-id", job_id]
                if render_file:
                    tk_args += ["--render-url", render_url]
                tk_out = run_script("upload_tiktok.py", tk_args, "TikTok upload")
                tiktok_status = tk_out.get("status", "")
                if tiktok_status in ("published", "processing"):
                    print(f"[pipeline] TikTok: {tiktok_status} (publish_id: {tk_out.get('publish_id', '?')})", file=sys.stderr, flush=True)
            except Exception as e:
                print(f"[pipeline] TikTok upload failed (non-fatal): {e}", file=sys.stderr, flush=True)
                errors.append(f"TikTok upload: {e}")

        # Batch 2: Twitter + Carousel + TikTok in parallel
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
            batch2_futs = [ex.submit(upload_twitter), ex.submit(upload_carousel), ex.submit(upload_tiktok)]
            for f in concurrent.futures.as_completed(batch2_futs):
                try:
                    f.result()
                except Exception as e:
                    print(f"[pipeline] Upload warning: {e}", file=sys.stderr, flush=True)
                    errors.append(str(e))

        upload_elapsed = round(time.time() - upload_t0, 1)
        print(f"[pipeline] All uploads complete ({upload_elapsed}s)", file=sys.stderr, flush=True)

        # Step 13: Caption (if not already generated for IG)
        caption_path = job_dir / 'caption.json'
        if not caption_path.exists():
            caption_out = run_script('gen_caption.py', ['--job-dir', str(job_dir)], 'IG caption')
        else:
            with open(caption_path) as f:
                caption_out = json.load(f)

        # Summary
        total = round(sum(total_cost.values()), 3)
        caption = caption_out.get('caption') or caption_out.get('instagram_caption') or script.get('instagram_caption', '')
        hashtags = ' '.join(script.get('hashtags', []))

        upload_lines = []
        if youtube_url:
            upload_lines.append(f"YouTube: {youtube_url}")
        if ig_media_id:
            upload_lines.append(f"Instagram: published")
        if twitter_url:
            upload_lines.append(f"Twitter: {twitter_url}")
        if facebook_url:
            upload_lines.append(f"Facebook: {facebook_url}")
        uploads_str = '\n'.join(upload_lines) if upload_lines else 'Uploads: skipped'

        theme_label = f" | Theme: {args.theme}" if args.theme else ""
        hook_label = f" | Hook: {args.hook_style}" if args.hook_style else ""

        delivery = f"""Reel ready: "{script.get('topic', args.topic)}"

Preview: {render_url}
{uploads_str}
Caption: {caption}
{hashtags}
Cost: ${total:.2f} ({args.provider} stack{theme_label}{hook_label})
Render: {render_time}s
{"Warnings: " + str(len(errors)) if errors else ""}"""

        print(delivery, file=sys.stderr, flush=True)

        # Update Notion: final status
        notion_props = {
            'Status': {'select': {'name': 'published' if not errors else 'review'}},
            'Cost': {'number': total},
        }
        if youtube_url:
            notion_props['YouTube URL'] = {'url': youtube_url}
        notion_update(notion_page_id, notion_props)

        # Discord success notification
        discord_msg = (
            f"Reel Published -- {script.get('topic', args.topic)}\n"
            f"Render: {render_url}\n"
        )
        if youtube_url:
            discord_msg += f"YT: {youtube_url}\n"
        if twitter_url:
            discord_msg += f"X: {twitter_url}\n"
        if carousel_permalink:
            discord_msg += f"Carousel: {carousel_permalink}\n"
        if facebook_url:
            discord_msg += f"FB: {facebook_url}\n"
        discord_msg += f"Cost: ${total:.2f} | Render: {render_time}s"
        if args.theme:
            discord_msg += f" | Theme: {args.theme}"
        if args.hook_style:
            discord_msg += f" | Hook: {args.hook_style}"
        if errors:
            discord_msg += f"\n{len(errors)} warning(s): {'; '.join(errors[:3])}"
        discord_notify('DISCORD_PHANTOM_RENDERS_WEBHOOK', discord_msg)

        # Print timing breakdown for performance analysis
        print_timing_summary()

        print(json.dumps({
            'status': 'ok', 'job_id': job_id, 'render_url': render_url,
            'render_time_seconds': render_time, 'cost': total_cost,
            'total_cost_usd': total, 'caption': caption,
            'hashtags': script.get('hashtags', []),
            'youtube_url': youtube_url, 'twitter_url': twitter_url,
            'ig_media_id': ig_media_id,
            'carousel_permalink': carousel_permalink,
            'facebook_url': facebook_url,
            'instagram_url': instagram_url,
            'theme': args.theme,
            'hook_style': args.hook_style,
            'delivery_message': delivery.strip(),
            'warnings': errors,
        }))

    except Exception as e:
        # Pipeline failed — notify Discord and update Notion
        error_msg = str(e)
        print(f"\n[pipeline] PIPELINE FAILED: {error_msg}", file=sys.stderr, flush=True)

        notion_update(notion_page_id, {
            'Status': {'select': {'name': 'failed'}},
        })

        discord_notify('DISCORD_PHANTOM_PLANNING_WEBHOOK',
            f"Pipeline Failed -- {args.topic}\n"
            f"Job: {job_id}\n"
            f"Error: {error_msg[:500]}"
        )

        print(json.dumps({'status': 'error', 'job_id': job_id, 'error': error_msg}))
        sys.exit(1)


if __name__ == '__main__':
    main()
