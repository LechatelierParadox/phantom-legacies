#!/usr/bin/env python3
"""gen_carousel.py — Generate branded carousel slides from a topic/script.

Usage:
    python3 gen_carousel.py --job-id abc123 --topic "What if..." --script-json /path/to/script.json

Outputs 6-8 JPEG slides (1080x1350) to {job_dir}/slides/slide_01.jpg ... slide_08.jpg
Uses Gemini to extract slide texts from existing script.json, Pillow for rendering.
"""
import os, sys, json, argparse, io, textwrap, math
from pathlib import Path

# Load .env
env_file = Path(os.environ.get("ENV_FILE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")))
if env_file.exists():
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

GEMINI_KEY = os.environ.get("GEMINI_API_KEY")
JOBS_BASE = Path(os.environ.get('JOBS_DIR', 'public/jobs'))

# Slide dimensions (IG portrait carousel)
WIDTH = 1080
HEIGHT = 1350

# Brand colors
GOLD = (201, 162, 39)       # #C9A227
DARK_BG = (13, 13, 26)     # #0d0d1a
LIGHTER_BG = (22, 22, 44)  # subtle gradient target
WHITE = (255, 255, 255)
GRAY = (140, 140, 160)
DOT_ACTIVE = GOLD
DOT_INACTIVE = (60, 60, 80)

# Font paths
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_REGULAR = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"


def generate_slide_texts(topic, script):
    """Use Gemini to distill script.json into 6-8 carousel slide texts."""
    from google import genai

    client = genai.Client(api_key=GEMINI_KEY)

    # Extract voiceover text for context
    scenes = script.get("scenes", [])
    vo_texts = []
    for s in scenes:
        vo = s.get("voiceover", s.get("voiceOver", ""))
        if vo:
            vo_texts.append(vo)
    script_content = " ".join(vo_texts)

    hook = script.get("hook", {})
    hook_text = hook.get("text", str(hook)) if isinstance(hook, dict) else str(hook)

    prompt = f"""You are creating Instagram carousel slide content for an alternate history channel called "Phantom Legacies".

Topic: {topic}
Hook: {hook_text}
Script content: {script_content[:2000]}

Create exactly 7 slides for an Instagram carousel. Return ONLY valid JSON array, no markdown.

Slide structure:
1. HOOK slide: A dramatic question or statement that grabs attention (similar to: {hook_text}). Max 15 words.
2-5. STORY slides: Key moments from the alternate history. Each slide: 2-3 sentences, max 40 words. Focus on vivid, specific details.
6. TWIST slide: The surprising consequence or revelation. Max 30 words. Start with "But here's what changes..."
7. CTA slide: "Follow @PhantomLegacies for more alternate histories" (exactly this text)

Format: [{{"type": "hook", "text": "..."}}, {{"type": "story", "text": "..."}}, ...]

Rules:
- No generic phrases like "history changed forever" or "everything was different"
- Each slide must be self-contained and readable independently
- Use present tense for immediacy
- Be specific with dates, names, places
- The CTA slide text must be exactly: "Follow @PhantomLegacies for more alternate histories"
"""

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )

    text = response.text.strip()
    # Strip markdown code fences if present
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text[3:]
    if text.endswith("```"):
        text = text.rsplit("```", 1)[0]
    text = text.strip()

    slides = json.loads(text)
    if not isinstance(slides, list) or len(slides) < 5:
        raise RuntimeError(f"Expected 5-8 slides, got {len(slides) if isinstance(slides, list) else 'non-list'}")

    return slides[:8]  # cap at 8


def draw_gradient_bg(draw, width, height):
    """Draw a vertical gradient from DARK_BG to LIGHTER_BG."""
    for y in range(height):
        ratio = y / height
        r = int(DARK_BG[0] + (LIGHTER_BG[0] - DARK_BG[0]) * ratio)
        g = int(DARK_BG[1] + (LIGHTER_BG[1] - DARK_BG[1]) * ratio)
        b = int(DARK_BG[2] + (LIGHTER_BG[2] - DARK_BG[2]) * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))


def draw_dots(draw, current, total, y_pos):
    """Draw pagination dots at the bottom of the slide."""
    dot_radius = 6
    dot_spacing = 24
    total_width = (total - 1) * dot_spacing
    start_x = (WIDTH - total_width) // 2

    for i in range(total):
        x = start_x + i * dot_spacing
        color = DOT_ACTIVE if i == current else DOT_INACTIVE
        r = dot_radius if i == current else dot_radius - 1
        draw.ellipse([x - r, y_pos - r, x + r, y_pos + r], fill=color)


def word_wrap(draw, text, font, max_width):
    """Wrap text to fit within max_width, returning list of lines."""
    words = text.split()
    lines = []
    current = []
    for word in words:
        test = ' '.join(current + [word])
        bbox = draw.textbbox((0, 0), test, font=font)
        if bbox[2] - bbox[0] > max_width:
            if current:
                lines.append(' '.join(current))
                current = [word]
            else:
                lines.append(word)
                current = []
        else:
            current.append(word)
    if current:
        lines.append(' '.join(current))
    return lines


def draw_text_outlined(draw, x, y, text, font, fill=GOLD, outline=(0, 0, 0), outline_width=2):
    """Draw text with outline for readability."""
    for dx in range(-outline_width, outline_width + 1):
        for dy in range(-outline_width, outline_width + 1):
            if dx != 0 or dy != 0:
                draw.text((x + dx, y + dy), text, fill=outline, font=font)
    draw.text((x, y), text, fill=fill, font=font)


def render_slide(slide_data, index, total, topic):
    """Render a single carousel slide as a Pillow Image."""
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new('RGB', (WIDTH, HEIGHT), DARK_BG)
    draw = ImageDraw.Draw(img)

    # Draw gradient background
    draw_gradient_bg(draw, WIDTH, HEIGHT)

    slide_type = slide_data.get("type", "story")
    text = slide_data.get("text", "")

    # Load fonts
    try:
        if slide_type == "hook":
            main_font = ImageFont.truetype(FONT_SERIF, 54)
        elif slide_type == "cta":
            main_font = ImageFont.truetype(FONT_BOLD, 44)
        elif slide_type == "twist":
            main_font = ImageFont.truetype(FONT_BOLD, 42)
        else:
            main_font = ImageFont.truetype(FONT_REGULAR, 38)
    except (OSError, IOError):
        main_font = ImageFont.load_default()

    try:
        small_font = ImageFont.truetype(FONT_REGULAR, 22)
        brand_font = ImageFont.truetype(FONT_BOLD, 24)
        label_font = ImageFont.truetype(FONT_BOLD, 18)
    except (OSError, IOError):
        small_font = brand_font = label_font = ImageFont.load_default()

    # -- Decorative elements --

    # Top gold accent line
    draw.rectangle([(80, 100), (WIDTH - 80, 103)], fill=(*GOLD, 80))

    # Slide type label
    if slide_type == "hook":
        label = "WHAT IF..."
    elif slide_type == "twist":
        label = "THE TWIST"
    elif slide_type == "cta":
        label = "FOLLOW US"
    else:
        label = f"PART {index}"
    draw.text((80, 120), label, fill=GRAY, font=label_font)

    # Main text area
    max_text_width = WIDTH - 160  # 80px padding each side
    lines = word_wrap(draw, text, main_font, max_text_width)

    # Calculate vertical centering
    line_height = main_font.size + 16
    total_text_height = len(lines) * line_height
    y_start = (HEIGHT - total_text_height) // 2 - 40

    # Ensure text doesn't overflow
    y_start = max(y_start, 180)

    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, main_font)
        text_width = bbox[2] - bbox[0]

        if slide_type == "hook":
            # Center-aligned for hook
            x = (WIDTH - text_width) // 2
            draw_text_outlined(draw, x, y_start + i * line_height, line, main_font, fill=GOLD)
        elif slide_type == "cta":
            # Center-aligned for CTA
            x = (WIDTH - text_width) // 2
            draw_text_outlined(draw, x, y_start + i * line_height, line, main_font, fill=GOLD)
        elif slide_type == "twist":
            # Left-aligned with gold
            draw_text_outlined(draw, 80, y_start + i * line_height, line, main_font, fill=GOLD)
        else:
            # Left-aligned white for story slides
            draw_text_outlined(draw, 80, y_start + i * line_height, line, main_font, fill=WHITE)

    # Bottom gold accent line
    draw.rectangle([(80, HEIGHT - 160), (WIDTH - 80, HEIGHT - 157)], fill=(*GOLD, 80))

    # Pagination dots
    draw_dots(draw, index, total, HEIGHT - 120)

    # Watermark
    draw.text((WIDTH - 250, HEIGHT - 70), "@PhantomLegacies", fill=(*GOLD,), font=brand_font)

    # CTA slide: add handles
    if slide_type == "cta":
        handles = [
            "YouTube: @PhantomLegacies",
            "TikTok: @PhantomLegacies",
        ]
        handle_y = y_start + total_text_height + 60
        for handle in handles:
            bbox = draw.textbbox((0, 0), handle, small_font)
            hx = (WIDTH - (bbox[2] - bbox[0])) // 2
            draw.text((hx, handle_y), handle, fill=GRAY, font=small_font)
            handle_y += 40

    return img


def main():
    parser = argparse.ArgumentParser(description="Generate carousel slides from script")
    parser.add_argument("--job-id", required=True, help="Job directory name")
    parser.add_argument("--topic", required=True, help="Topic text")
    parser.add_argument("--script-json", required=True, help="Path to script.json")
    args = parser.parse_args()

    # Find job directory
    job_dir = JOBS_BASE / args.job_id
    if not job_dir.exists():
        print(json.dumps({"error": f"Job dir not found: {job_dir}"}))
        sys.exit(1)

    # Load script
    with open(args.script_json) as f:
        script = json.load(f)

    print(f"[gen_carousel] Generating slides for: {args.topic[:60]}...", file=sys.stderr, flush=True)

    # Generate slide texts via Gemini
    slides = generate_slide_texts(args.topic, script)
    total = len(slides)
    print(f"[gen_carousel] Got {total} slide texts from Gemini", file=sys.stderr, flush=True)

    # Create slides directory
    slides_dir = job_dir / "slides"
    slides_dir.mkdir(exist_ok=True)

    # Render each slide
    output_files = []
    for i, slide in enumerate(slides):
        img = render_slide(slide, i, total, args.topic)
        filename = f"slide_{i+1:02d}.jpg"
        filepath = slides_dir / filename
        img.save(filepath, "JPEG", quality=92)
        output_files.append(str(filepath))
        print(f"[gen_carousel] Saved {filename} ({slide.get('type', '?')})", file=sys.stderr, flush=True)

    # Save slide texts for reference
    with open(slides_dir / "slides.json", "w") as f:
        json.dump(slides, f, indent=2)

    print(json.dumps({
        "status": "ok",
        "slide_count": total,
        "slides_dir": str(slides_dir),
        "files": output_files,
    }))


if __name__ == "__main__":
    main()
