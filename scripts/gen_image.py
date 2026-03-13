#!/usr/bin/env python3
"""gen_image.py — Generate portrait still image via Gemini or DALL-E 3
Usage: python3 gen_image.py --prompt "description" --output /path/still_00.png [--provider gemini|openai]
"""
import os, sys, json, argparse, base64, urllib.request

GEMINI_KEY = os.environ.get('GEMINI_API_KEY')
OPENAI_KEY = os.environ.get('OPENAI_API_KEY')


def gen_gemini_flash(prompt, out_path):
    """Gemini image generation via REST API."""
    full_prompt = (f"Generate a dramatic, cinematic, vertical portrait image (9:16 aspect ratio): {prompt}. "
                   "Dark moody atmosphere, high contrast, no text overlays, photorealistic or oil painting style.")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-image:generateContent"
    payload = json.dumps({
        "contents": [{"parts": [{"text": full_prompt}]}],
        "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]}
    }).encode()
    req = urllib.request.Request(url, data=payload, headers={
        "Content-Type": "application/json",
        "User-Agent": "PhantomLegacies/1.0",
        "x-goog-api-key": GEMINI_KEY
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read())
    except Exception as e:
        print(f"[gen_image] Gemini REST error: {e}", file=sys.stderr)
        return False
    for part in data.get("candidates", [{}])[0].get("content", {}).get("parts", []):
        if "inlineData" in part:
            raw = part["inlineData"]["data"]
            img_bytes = base64.b64decode(raw)
            with open(out_path, "wb") as f:
                f.write(img_bytes)
            return True
    print("[gen_image] No image data in Gemini response", file=sys.stderr)
    return False


def gen_dalle(prompt, out_path):
    """DALL-E 3 portrait image."""
    from openai import OpenAI
    client = OpenAI(api_key=OPENAI_KEY)
    full_prompt = f"Dramatic, cinematic, moody portrait composition: {prompt}. Dark atmosphere, high contrast, no text, 9:16 vertical."
    response = client.images.generate(
        model='dall-e-3', prompt=full_prompt, size='1024x1792', quality='standard', n=1,
    )
    img_url = response.data[0].url
    req = urllib.request.Request(img_url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=30) as resp:
        with open(out_path, 'wb') as f:
            f.write(resp.read())
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--prompt', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--provider', default='gemini', choices=['gemini', 'openai'])
    args = parser.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    print(f"[gen_image] {args.provider}: {args.prompt[:80]}...", file=sys.stderr, flush=True)

    if args.provider == 'gemini':
        if not GEMINI_KEY:
            print(json.dumps({'error': 'GEMINI_API_KEY not set'}))
            sys.exit(1)
        success = gen_gemini_flash(args.prompt, args.output)
    else:
        if not OPENAI_KEY:
            print(json.dumps({'error': 'OPENAI_API_KEY not set'}))
            sys.exit(1)
        success = gen_dalle(args.prompt, args.output)

    if not success:
        print(json.dumps({'error': 'Image generation failed — no image data returned'}))
        sys.exit(1)

    size_kb = os.path.getsize(args.output) // 1024
    print(f"[gen_image] Saved {args.output} ({size_kb}KB)", file=sys.stderr, flush=True)
    print(json.dumps({'status': 'ok', 'output': args.output, 'size_kb': size_kb, 'provider': args.provider}))


if __name__ == '__main__':
    main()
