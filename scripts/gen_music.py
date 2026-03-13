#!/usr/bin/env python3
"""gen_music.py — Generate background music via ElevenLabs Sound Generation API
Usage: python3 gen_music.py --prompt "epic orchestral battle" --output /path/music.mp3 [--duration 45]
Free tier: 10,000 chars/month at elevenlabs.io
"""
import os, sys, json, argparse, urllib.request, urllib.error

ELEVENLABS_KEY = os.environ.get('ELEVENLABS_API_KEY')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--prompt', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--duration', type=int, default=45)
    args = parser.parse_args()

    if not ELEVENLABS_KEY:
        print(json.dumps({'error': 'ELEVENLABS_API_KEY not set. Get free key at elevenlabs.io'}))
        sys.exit(1)

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    duration = min(args.duration, 60)  # ElevenLabs max 60s

    print(f"[gen_music] Generating {duration}s: {args.prompt[:60]}...", file=sys.stderr, flush=True)

    payload = json.dumps({
        'text': args.prompt,
        'duration_seconds': duration,
    }).encode()

    req = urllib.request.Request(
        'https://api.elevenlabs.io/v1/sound-generation',
        data=payload,
        headers={
            'xi-api-key': ELEVENLABS_KEY,
            'Content-Type': 'application/json',
            'Accept': 'audio/mpeg',
        },
        method='POST',
    )

    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            audio_data = resp.read()
    except urllib.error.HTTPError as e:
        err_body = e.read().decode()
        print(json.dumps({'error': f'ElevenLabs {e.code}: {err_body[:300]}'}))
        sys.exit(1)

    with open(args.output, 'wb') as f:
        f.write(audio_data)

    size_kb = os.path.getsize(args.output) // 1024
    print(f"[gen_music] Saved {args.output} ({size_kb}KB)", file=sys.stderr, flush=True)
    print(json.dumps({'status': 'ok', 'output': args.output, 'size_kb': size_kb, 'duration': duration}))


if __name__ == '__main__':
    main()
