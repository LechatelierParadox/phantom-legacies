#!/usr/bin/env python3
"""gen_music_library.py — Pre-generate a library of background music tracks.
Usage:
  python3 gen_music_library.py [--count 25] [--duration 30]
  python3 gen_music_library.py --pick --theme Military   (random track for theme)
One-time cost: ~$1.50 for 25 tracks. Saves $0.06/reel ongoing.
"""
import os, sys, json, argparse, random, time
from pathlib import Path

# Load .env
env_file = Path(os.environ.get("ENV_FILE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")))
if env_file.exists():
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

ELEVENLABS_KEY = os.environ.get("ELEVENLABS_API_KEY")
LIBRARY_DIR = Path(os.environ.get("MUSIC_LIBRARY_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "music-library")))

# Theme-specific music prompts
TRACK_PROMPTS = {
    "Military": [
        "Epic war drums and brass fanfare, cinematic battle march, 30 seconds",
        "Intense military percussion with heroic trumpets, dramatic buildup, 30 seconds",
        "Dark orchestral war theme with deep drums and tension strings, 30 seconds",
        "Triumphant brass victory march with snare drums and timpani, 30 seconds",
    ],
    "Science": [
        "Ethereal synth pads with wonder and discovery feeling, ambient cinematic, 30 seconds",
        "Mysterious piano melody with soft strings, sense of revelation, 30 seconds",
        "Futuristic ambient soundscape with gentle pulses, scientific wonder, 30 seconds",
        "Contemplative orchestra with harp and flute, age of enlightenment feeling, 30 seconds",
    ],
    "Empire": [
        "Grand orchestral theme with full strings and horns, royal and majestic, 30 seconds",
        "Ancient empire theme with deep brass and choir, epic scale, 30 seconds",
        "Regal palace music with harpsichord and strings, power and grandeur, 30 seconds",
        "Sweeping cinematic orchestra, rise and fall of civilizations, 30 seconds",
    ],
    "Culture": [
        "World music fusion with diverse instruments, cultural celebration, 30 seconds",
        "Middle Eastern oud and percussion with cinematic strings overlay, 30 seconds",
        "Asian-inspired pentatonic melody with dramatic orchestral backing, 30 seconds",
        "African drums and chanting with cinematic buildup, tribal energy, 30 seconds",
    ],
    "Technology": [
        "Electronic synth with pulsing bass and futuristic arpeggios, 30 seconds",
        "Cyberpunk synthwave with dramatic drops and digital textures, 30 seconds",
        "Industrial revolution era mechanical sounds blended with orchestra, 30 seconds",
    ],
    "Revolution": [
        "Intense rising tension with dramatic string crescendo, uprising feeling, 30 seconds",
        "Dark cello and violin duet building to explosive climax, rebellion theme, 30 seconds",
        "French revolution inspired fife and drum with cinematic orchestra, 30 seconds",
    ],
    "Wildcard": [
        "Dark cinematic trailer music with deep bass and tension, 30 seconds",
        "Epic hybrid orchestral with electronic elements, dramatic and intense, 30 seconds",
        "Haunting choir with deep strings, mysterious and foreboding, 30 seconds",
    ],
}


def generate_track(prompt, output_path, duration=30):
    """Generate a single track via ElevenLabs Sound Generation API."""
    import urllib.request, urllib.error
    payload = json.dumps({
        "text": prompt,
        "duration_seconds": min(duration, 60),
    }).encode()
    req = urllib.request.Request(
        "https://api.elevenlabs.io/v1/sound-generation",
        data=payload,
        headers={
            "xi-api-key": ELEVENLABS_KEY,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        audio = resp.read()
    with open(output_path, "wb") as f:
        f.write(audio)
    return os.path.getsize(output_path)


def pick_track(theme):
    """Pick a random track from the library for a given theme."""
    theme_dir = LIBRARY_DIR / theme.lower()
    tracks = list(theme_dir.glob("*.mp3")) if theme_dir.exists() else []
    if tracks:
        pick = random.choice(tracks)
        print(json.dumps({"status": "ok", "path": str(pick), "track": str(pick), "theme": theme}))
        return
    # Theme dir missing or empty — try fallbacks
    if True:
        # Fallback: try wildcard, then any theme
        for fallback in ["wildcard", "military", "empire"]:
            fb_dir = LIBRARY_DIR / fallback
            if fb_dir.exists():
                tracks = list(fb_dir.glob("*.mp3"))
                if tracks:
                    pick = random.choice(tracks)
                    print(json.dumps({"status": "ok", "path": str(pick), "track": str(pick), "theme": fallback, "fallback": True}))
                    return
        print(json.dumps({"error": f"No tracks found for {theme} or any fallback"}))
        sys.exit(1)

    tracks = list(theme_dir.glob("*.mp3"))
    if not tracks:
        print(json.dumps({"error": f"No tracks in {theme_dir}"}))
        sys.exit(1)

    pick = random.choice(tracks)
    print(json.dumps({"status": "ok", "track": str(pick), "theme": theme}))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=25, help="Total tracks to generate")
    parser.add_argument("--duration", type=int, default=30, help="Duration per track (seconds)")
    parser.add_argument("--pick", action="store_true", help="Pick a random track for a theme")
    parser.add_argument("--theme", default="Wildcard", help="Theme for --pick mode")
    parser.add_argument("--themes", default=None, help="Comma-separated themes to generate (default: all)")
    args = parser.parse_args()

    if args.pick:
        pick_track(args.theme)
        return

    if not ELEVENLABS_KEY:
        print(json.dumps({"error": "ELEVENLABS_API_KEY not set"}))
        sys.exit(1)

    LIBRARY_DIR.mkdir(parents=True, exist_ok=True)

    # Filter themes if specified
    themes = TRACK_PROMPTS
    if args.themes:
        selected = [t.strip() for t in args.themes.split(",")]
        themes = {k: v for k, v in TRACK_PROMPTS.items() if k in selected}

    generated = 0
    failed = 0
    total_prompts = sum(len(v) for v in themes.values())

    print(f"[music-library] Generating {total_prompts} tracks across {len(themes)} themes...",
          file=sys.stderr, flush=True)

    for theme, prompts in themes.items():
        theme_dir = LIBRARY_DIR / theme.lower()
        theme_dir.mkdir(exist_ok=True)

        for i, prompt in enumerate(prompts):
            track_name = f"{theme.lower()}-{i+1:02d}.mp3"
            track_path = theme_dir / track_name

            # Skip if already exists
            if track_path.exists() and track_path.stat().st_size > 1000:
                print(f"[music-library] Skip (exists): {track_name}", file=sys.stderr, flush=True)
                generated += 1
                continue

            try:
                print(f"[music-library] [{generated+failed+1}/{total_prompts}] {track_name}: {prompt[:50]}...",
                      file=sys.stderr, flush=True)
                size = generate_track(prompt, str(track_path), args.duration)
                print(f"[music-library] ✅ {track_name} ({size // 1024}KB)", file=sys.stderr, flush=True)
                generated += 1
                time.sleep(2)  # Rate limit courtesy
            except Exception as e:
                print(f"[music-library] ❌ {track_name}: {e}", file=sys.stderr, flush=True)
                failed += 1

    print(f"\n[music-library] Done: {generated} generated, {failed} failed", file=sys.stderr, flush=True)
    print(json.dumps({"status": "ok", "generated": generated, "failed": failed, "library": str(LIBRARY_DIR)}))


if __name__ == "__main__":
    main()
