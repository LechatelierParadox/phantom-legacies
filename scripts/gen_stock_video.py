#!/root/.openclaw/workspace/skills/phantom-legacies/venv/bin/python3
"""gen_stock_video.py — Download portrait stock video from Pexels (or Pixabay fallback)
Usage: python3 gen_stock_video.py --query "mongol cavalry battle" --output /path/clip_00.mp4 [--duration-min 5]
"""
import os, sys, json, argparse, subprocess, urllib.request, urllib.parse

PEXELS_KEY = os.environ.get('PEXELS_API_KEY')
PIXABAY_KEY = os.environ.get('PIXABAY_API_KEY')


def search_pexels(query, duration_min=5):
    if not PEXELS_KEY:
        return None
    params = urllib.parse.urlencode({
        'query': query, 'orientation': 'portrait', 'size': 'medium', 'per_page': 15,
    })
    req = urllib.request.Request(
        f'https://api.pexels.com/videos/search?{params}',
        headers={'Authorization': PEXELS_KEY, 'User-Agent': 'PhantomLegacies/1.0'}
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
    except Exception as e:
        print(f"[gen_stock] Pexels error: {e}", file=sys.stderr)
        return None

    for video in data.get('videos', []):
        if video.get('duration', 0) < duration_min:
            continue
        # Prefer 720p-1080p portrait files to avoid 4K downloads that OOM ffmpeg
        files = video.get('video_files', [])
        portrait = [vf for vf in files if vf.get('height', 0) > vf.get('width', 0) and vf.get('height', 0) >= 720]
        # Sort by closeness to 1080p (prefer smaller over larger)
        portrait.sort(key=lambda vf: abs(vf.get('height', 0) - 1080) + (0 if vf.get('height', 0) <= 1080 else 500))
        if portrait:
            return portrait[0].get('link')
    return None


def search_pixabay(query, duration_min=5):
    if not PIXABAY_KEY:
        return None
    params = urllib.parse.urlencode({'key': PIXABAY_KEY, 'q': query, 'per_page': 10})
    try:
        with urllib.request.urlopen(f'https://pixabay.com/api/videos/?{params}', timeout=10) as resp:
            data = json.loads(resp.read())
    except Exception as e:
        print(f"[gen_stock] Pixabay error: {e}", file=sys.stderr)
        return None

    for hit in data.get('hits', []):
        if hit.get('duration', 0) < duration_min:
            continue
        for quality in ['large', 'medium']:
            v = hit.get('videos', {}).get(quality, {})
            if v.get('height', 0) >= 720:
                return v.get('url')
    return None


def download_video(url, out_path):
    print(f"[gen_stock] Downloading: {url[:80]}...", file=sys.stderr, flush=True)
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=90) as resp:
        with open(out_path, 'wb') as f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                f.write(chunk)
    return os.path.getsize(out_path) // 1024


def trim_and_resize(src_path, duration, target_w=1080, target_h=1920):
    """Trim video to duration seconds and resize to portrait, strip audio."""
    tmp = src_path + '.tmp.mp4'
    cmd = [
        'ffmpeg', '-y', '-i', src_path,
        '-t', str(duration),
        '-vf', f'scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,'
               f'pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2',
        '-c:v', 'libx264', '-crf', '23', '-preset', 'fast', '-an', '-map_metadata', '-1', '-fflags', '+bitexact', tmp,
    ]
    try:
        subprocess.run(cmd, capture_output=True, timeout=120, check=True)
        os.replace(tmp, src_path)
        return True
    except subprocess.TimeoutExpired:
        print(f"[gen_stock] ffmpeg trim timed out (120s) — file too large for VPS", file=sys.stderr)
        if os.path.exists(tmp):
            os.remove(tmp)
        return False
    except Exception as e:
        print(f"[gen_stock] ffmpeg trim failed: {e}", file=sys.stderr)
        if os.path.exists(tmp):
            os.remove(tmp)
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--query', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--duration-min', type=int, default=5)
    parser.add_argument('--duration-max', type=int, default=0, help='Trim to this many seconds (0=no trim)')
    args = parser.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)

    print(f"[gen_stock] Searching Pexels: '{args.query}'", file=sys.stderr, flush=True)
    url = search_pexels(args.query, args.duration_min)

    if not url:
        print("[gen_stock] Pexels failed, trying Pixabay...", file=sys.stderr, flush=True)
        url = search_pixabay(args.query, args.duration_min)

    if not url:
        print(json.dumps({'error': f'No portrait video found for: "{args.query}". Ensure PEXELS_API_KEY is set.'}))
        sys.exit(1)

    size_kb = download_video(url, args.output)
    print(f"[gen_stock] Downloaded {args.output} ({size_kb}KB)", file=sys.stderr, flush=True)
    if args.duration_max > 0:
        print(f"[gen_stock] Trimming to {args.duration_max}s portrait...", file=sys.stderr, flush=True)
        ok = trim_and_resize(args.output, args.duration_max)
        size_kb = os.path.getsize(args.output) // 1024
        if not ok or size_kb > 10240:
            print(f"[gen_stock] FATAL: trim failed or file still too large ({size_kb}KB). Aborting.", file=sys.stderr, flush=True)
            print(json.dumps({"error": f"Stock clip trim failed or oversized ({size_kb}KB)"}))
            sys.exit(1)
    print(f"[gen_stock] Final: {args.output} ({size_kb}KB)", file=sys.stderr, flush=True)
    print(json.dumps({'status': 'ok', 'query': args.query, 'output': args.output, 'size_kb': size_kb}))


if __name__ == '__main__':
    main()
