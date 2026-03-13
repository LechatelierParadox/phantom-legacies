#!/usr/bin/env python3
"""gen_video.py — Generate AI video clip via Sora 2 or Veo 3.1
Usage: python3 gen_video.py --prompt "description" --output /path/clip.mp4 --duration 8 [--provider sora|veo]
Only called for video_mode=ai scenes (alternate-history world visuals).
"""
import os, sys, json, argparse, time, urllib.request

OPENAI_KEY = os.environ.get('OPENAI_API_KEY')
GEMINI_KEY = os.environ.get('GEMINI_API_KEY')

# Sora only supports 4, 8, or 12 second durations
SORA_ALLOWED_SECONDS = [4, 8, 12]


def snap_sora_duration(requested):
    """Snap requested duration to nearest allowed Sora value (4, 8, or 12)."""
    return str(min(SORA_ALLOWED_SECONDS, key=lambda x: abs(x - requested)))


def gen_sora(prompt, out_path, duration):
    from openai import OpenAI
    client = OpenAI(api_key=OPENAI_KEY)
    full_prompt = f"Cinematic, dramatic, vertical 9:16 format, no text overlays, photorealistic. {prompt}"
    sora_seconds = snap_sora_duration(duration)
    print(f"[gen_video] Sora 2: requested {duration}s → snapped to {sora_seconds}s", file=sys.stderr, flush=True)

    # OpenAI SDK >=2.20: client.videos.create() replaces client.videos.generate()
    # seconds must be a string: '4', '8', or '12'
    response = client.videos.create(
        model='sora-2', prompt=full_prompt, size='720x1280', seconds=sora_seconds,
    )
    video_id = response.id
    print(f"[gen_video] Polling job {video_id}...", file=sys.stderr, flush=True)

    for attempt in range(72):
        time.sleep(10)
        status = client.videos.retrieve(video_id)
        if status.status == 'completed':
            break
        if status.status == 'failed':
            err_msg = getattr(status, 'error', status)
            print(json.dumps({'error': f'Sora failed: {err_msg}'}))
            sys.exit(1)
        if attempt % 6 == 0:
            print(f"[gen_video] {status.status} ({attempt*10}s elapsed)", file=sys.stderr, flush=True)

    # Download video via SDK (2.24+: Video response has no URL, must use download_content)
    try:
        content = client.videos.download_content(video_id)
        content.write_to_file(out_path)
    except Exception as e:
        print(json.dumps({'error': f'Sora download failed: {e}'}))
        sys.exit(1)

    actual_secs = int(sora_seconds)
    cost = round(actual_secs * 0.10, 2)
    size_mb = os.path.getsize(out_path) // (1024 * 1024)
    print(f"[gen_video] Sora done: {size_mb}MB ~${cost}", file=sys.stderr, flush=True)
    return cost


def gen_veo(prompt, out_path, duration):
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=GEMINI_KEY)
    full_prompt = f"Cinematic, dramatic, vertical 9:16 portrait, no text, photorealistic. {prompt}"
    print(f"[gen_video] Veo 3.1 Fast: {duration}s", file=sys.stderr, flush=True)
    operation = client.models.generate_videos(
        model='veo-3.1-fast-generate-001',
        prompt=full_prompt,
        config={'duration_seconds': duration, 'aspect_ratio': '9:16', 'number_of_videos': 1},
    )
    print("[gen_video] Veo polling...", file=sys.stderr, flush=True)
    while not operation.done:
        time.sleep(15)
        operation = client.operations.get(operation)

    if operation.error:
        print(json.dumps({'error': f'Veo failed: {operation.error}'}))
        sys.exit(1)

    video_uri = operation.response.generated_videos[0].video.uri
    req = urllib.request.Request(video_uri, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=120) as resp:
        with open(out_path, 'wb') as f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                f.write(chunk)

    cost = round(duration * 0.375, 2)
    size_mb = os.path.getsize(out_path) // (1024 * 1024)
    print(f"[gen_video] Veo done: {size_mb}MB ~${cost}", file=sys.stderr, flush=True)
    return cost


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--prompt', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--duration', type=int, default=5)
    parser.add_argument('--provider', default='sora', choices=['sora', 'veo'])
    args = parser.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)

    if args.provider == 'sora':
        if not OPENAI_KEY:
            print(json.dumps({'error': 'OPENAI_API_KEY not set'}))
            sys.exit(1)
        cost = gen_sora(args.prompt, args.output, args.duration)
    else:
        if not GEMINI_KEY:
            print(json.dumps({'error': 'GEMINI_API_KEY not set'}))
            sys.exit(1)
        cost = gen_veo(args.prompt, args.output, args.duration)

    size_kb = os.path.getsize(args.output) // 1024
    print(json.dumps({'status': 'ok', 'output': args.output, 'size_kb': size_kb,
                      'cost_usd': cost, 'provider': args.provider}))


if __name__ == '__main__':
    main()
