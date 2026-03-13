#!/usr/bin/env python3
"""gen_thumbnail.py — Generate eye-catching thumbnails for YouTube Shorts
Usage: python3 gen_thumbnail.py --job-id <id> [--upload]
Generates a 1280x720 thumbnail using Gemini image gen + Pillow text overlay.
Optionally uploads to YouTube via thumbnails.set API.
"""
import os, sys, json, argparse, urllib.request, urllib.parse, urllib.error, base64, io
from pathlib import Path

GEMINI_KEY = os.environ.get("GEMINI_API_KEY")
YT_CLIENT_ID = os.environ.get("YOUTUBE_CLIENT_ID")
YT_CLIENT_SECRET = os.environ.get("YOUTUBE_CLIENT_SECRET")
YT_REFRESH_TOKEN = os.environ.get("YOUTUBE_REFRESH_TOKEN")
JOBS_BASE = Path(os.environ.get('JOBS_DIR', 'public/jobs'))

# Load .env
env_file = Path(os.environ.get("ENV_FILE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")))
if env_file.exists():
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())
    GEMINI_KEY = os.environ.get("GEMINI_API_KEY")
    YT_CLIENT_ID = os.environ.get("YOUTUBE_CLIENT_ID")
    YT_CLIENT_SECRET = os.environ.get("YOUTUBE_CLIENT_SECRET")
    YT_REFRESH_TOKEN = os.environ.get("YOUTUBE_REFRESH_TOKEN")

# Models to try in order (newer first, then fallback)
IMAGE_MODELS = [
    "gemini-3.1-flash-image-preview",
    "gemini-2.5-flash-image",
]

def generate_thumbnail_image(topic, hook_text):
    """Generate a dramatic thumbnail background using Gemini image gen.
    Tries multiple models and prompt variants to handle safety filters."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=GEMINI_KEY)

    # Primary prompt — specific and dramatic
    prompts = [
        f"""Create a dramatic, cinematic thumbnail image for an alternate history video.
Topic: {topic}
Style: Ultra-dramatic, high contrast, cinematic lighting, epic scale.
The image should show a dramatic historical scene or concept that represents this topic.
NO TEXT in the image. Just a visually striking scene.
Landscape orientation, 16:9 aspect ratio.
Color palette: rich golds, deep blues, dramatic shadows.""",
        # Toned-down fallback prompt if safety filter blocks the first
        f"""Create a dramatic cinematic landscape image with historical architecture and dramatic lighting.
Style: Epic, high contrast, golden hour lighting, ancient monuments or battlefields.
NO TEXT in the image. Just a visually striking scene.
Landscape orientation, 16:9 aspect ratio.
Color palette: rich golds, deep blues, dramatic shadows.""",
    ]

    last_error = None
    for model in IMAGE_MODELS:
        for i, prompt in enumerate(prompts):
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_modalities=["IMAGE", "TEXT"],
                    ),
                )

                # Safety check: candidates or content may be None
                if not response.candidates:
                    print(f"[gen_thumbnail] Model {model} prompt {i}: no candidates (safety filter?)", file=sys.stderr, flush=True)
                    continue

                candidate = response.candidates[0]
                if not candidate.content or not candidate.content.parts:
                    print(f"[gen_thumbnail] Model {model} prompt {i}: empty content (safety filter?)", file=sys.stderr, flush=True)
                    continue

                for part in candidate.content.parts:
                    if hasattr(part, 'inline_data') and part.inline_data:
                        print(f"[gen_thumbnail] Image generated with {model} (prompt variant {i})", file=sys.stderr, flush=True)
                        return part.inline_data.data

                print(f"[gen_thumbnail] Model {model} prompt {i}: no image data in parts", file=sys.stderr, flush=True)

            except Exception as e:
                last_error = e
                print(f"[gen_thumbnail] Model {model} prompt {i} failed: {e}", file=sys.stderr, flush=True)

    raise RuntimeError(f"All image generation attempts failed. Last error: {last_error}")


def add_text_overlay(image_bytes, hook_text):
    """Add bold text overlay to thumbnail using Pillow."""
    from PIL import Image, ImageDraw, ImageFont

    img = Image.open(io.BytesIO(image_bytes))
    # Resize to 1280x720 (YouTube thumbnail standard)
    img = img.resize((1280, 720), Image.LANCZOS)

    draw = ImageDraw.Draw(img)

    # Semi-transparent gradient overlay at bottom for text readability
    for y in range(400, 720):
        alpha = int(180 * (y - 400) / 320)
        draw.rectangle([(0, y), (1280, y + 1)], fill=(0, 0, 0, min(alpha, 200)))

    # Try to load a bold font, fall back to default
    font_size = 64
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", font_size)
    except (OSError, IOError):
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", font_size)
        except (OSError, IOError):
            font = ImageFont.load_default()

    # Word wrap the hook text
    words = hook_text.split()
    lines = []
    current_line = []
    for word in words:
        test_line = ' '.join(current_line + [word])
        bbox = draw.textbbox((0, 0), test_line, font=font)
        if bbox[2] - bbox[0] > 1200:
            if current_line:
                lines.append(' '.join(current_line))
                current_line = [word]
            else:
                lines.append(word)
                current_line = []
        else:
            current_line.append(word)
    if current_line:
        lines.append(' '.join(current_line))

    # Draw text centered, bottom-aligned
    total_height = len(lines) * (font_size + 10)
    y_start = 720 - total_height - 40

    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=font)
        text_width = bbox[2] - bbox[0]
        x = (1280 - text_width) // 2
        y = y_start + i * (font_size + 10)

        # Black outline for readability
        for dx in range(-3, 4):
            for dy in range(-3, 4):
                draw.text((x + dx, y + dy), line, fill=(0, 0, 0), font=font)
        # Gold text
        draw.text((x, y), line, fill=(201, 162, 39), font=font)  # #C9A227

    # Brand watermark top-right
    try:
        small_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 28)
    except (OSError, IOError):
        small_font = font
    draw.text((1280 - 280, 20), "@PhantomLegacies", fill=(201, 162, 39), font=small_font)

    # Save to bytes
    output = io.BytesIO()
    img.save(output, format="JPEG", quality=92)
    return output.getvalue()


def upload_thumbnail(video_id, thumbnail_bytes):
    """Upload thumbnail to YouTube via Data API v3."""
    access_token = get_yt_access_token()
    
    url = f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={video_id}&uploadType=media"
    req = urllib.request.Request(url, data=thumbnail_bytes, headers={
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "image/jpeg",
    }, method="POST")
    
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def get_yt_access_token():
    data = urllib.parse.urlencode({
        "client_id": YT_CLIENT_ID,
        "client_secret": YT_CLIENT_SECRET,
        "refresh_token": YT_REFRESH_TOKEN,
        "grant_type": "refresh_token",
    }).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read())["access_token"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", required=True, help="Job ID for the reel")
    parser.add_argument("--upload", action="store_true", help="Upload thumbnail to YouTube")
    parser.add_argument("--video-id", default=None, help="YouTube video ID (required if --upload)")
    args = parser.parse_args()

    if not GEMINI_KEY:
        print(json.dumps({"error": "GEMINI_API_KEY not set"}))
        sys.exit(1)

    job_dir = JOBS_BASE / args.job_id
    script_path = job_dir / "script.json"
    if not script_path.exists():
        print(json.dumps({"error": f"script.json not found in {job_dir}"}))
        sys.exit(1)

    with open(script_path) as f:
        script = json.load(f)

    topic = script.get("topic", "Alternate History")
    hook_text = script.get("hook", topic)
    if isinstance(hook_text, dict):
        hook_text = hook_text.get("text", topic)

    print(f"[gen_thumbnail] Generating thumbnail for: {topic}", file=sys.stderr, flush=True)
    print(f"[gen_thumbnail] Hook text: {hook_text}", file=sys.stderr, flush=True)

    # Step 1: Generate background image
    try:
        raw_image = generate_thumbnail_image(topic, hook_text)
        print(f"[gen_thumbnail] Background image generated ({len(raw_image)} bytes)", file=sys.stderr, flush=True)
    except Exception as e:
        print(f"[gen_thumbnail] Image gen failed: {e}", file=sys.stderr, flush=True)
        print(json.dumps({"error": f"Image generation failed: {e}"}))
        sys.exit(1)

    # Step 2: Add text overlay
    try:
        thumbnail_bytes = add_text_overlay(raw_image, hook_text)
        print(f"[gen_thumbnail] Thumbnail with overlay: {len(thumbnail_bytes)} bytes", file=sys.stderr, flush=True)
    except Exception as e:
        print(f"[gen_thumbnail] Text overlay failed: {e}", file=sys.stderr, flush=True)
        # Fall back to raw image saved as JPEG
        from PIL import Image
        img = Image.open(io.BytesIO(raw_image)).resize((1280, 720), Image.LANCZOS)
        output = io.BytesIO()
        img.save(output, format="JPEG", quality=92)
        thumbnail_bytes = output.getvalue()

    # Step 3: Save thumbnail
    thumb_path = job_dir / "thumbnail.jpg"
    with open(thumb_path, "wb") as f:
        f.write(thumbnail_bytes)
    print(f"[gen_thumbnail] Saved: {thumb_path}", file=sys.stderr, flush=True)

    # Step 4: Upload to YouTube if requested
    yt_result = None
    if args.upload and args.video_id:
        try:
            yt_result = upload_thumbnail(args.video_id, thumbnail_bytes)
            print(f"[gen_thumbnail] Uploaded to YouTube: {args.video_id}", file=sys.stderr, flush=True)
        except Exception as e:
            print(f"[gen_thumbnail] YouTube upload failed: {e}", file=sys.stderr, flush=True)

    print(json.dumps({
        "status": "ok",
        "thumbnail_path": str(thumb_path),
        "size_bytes": len(thumbnail_bytes),
        "youtube_uploaded": bool(yt_result),
    }))


if __name__ == "__main__":
    main()
