#!/usr/bin/env python3
"""gen_trailer.py — Generate a 15-second channel trailer for PhantomLegacies.

Builds a script.json with 3 scenes (hook + setup + CTA) plus auto-outro,
downloads stock video, generates voiceover via Gemini TTS, picks background
music from the library, and triggers a Remotion render.

Usage:
    python3 gen_trailer.py                     # full render
    python3 gen_trailer.py --dry-run           # write script.json only
    python3 gen_trailer.py --variant cinematic # alternate visual style

Output: /renders/PhantomLegacies_trailer-XXXXXXXX.mp4
"""
import os
import sys
import json
import argparse
import shutil
import subprocess
import uuid
from pathlib import Path

# ---------------------------------------------------------------------------
# Env loader — same pattern as pipeline.py
# ---------------------------------------------------------------------------
ENV_PATH = Path(os.environ.get("ENV_FILE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")))

def load_env():
    if not ENV_PATH.exists():
        return
    for line in ENV_PATH.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

load_env()

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
SCRIPTS_DIR = Path(__file__).parent
JOBS_BASE = Path(os.environ.get('JOBS_DIR', 'public/jobs'))
MUSIC_LIBRARY = Path(os.environ.get("MUSIC_LIBRARY_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "music-library")))

# ---------------------------------------------------------------------------
# Trailer content — hardcoded (this is a one-off channel trailer)
# ---------------------------------------------------------------------------
SCENES = [
    {
        "index": 0,
        "type": "video",
        "video_mode": "stock",
        "durationSeconds": 3,
        "src": "scene_0.mp4",
        "searchQuery": "ancient dramatic ruins cinematic aerial",
        "overlayText": "WHAT IF?",
        "textPosition": "center",
        "overlayDarkness": 0.6,
        "showCaptions": False,
    },
    {
        "index": 1,
        "type": "video",
        "video_mode": "stock",
        "durationSeconds": 5,
        "src": "scene_1.mp4",
        "searchQuery": "ancient roman colosseum dramatic sunset",
        "overlayText": "",
        "textPosition": "bottom-center",
        "overlayDarkness": 0.45,
        "showCaptions": True,
    },
    {
        "index": 2,
        "type": "video",
        "video_mode": "stock",
        "durationSeconds": 4,
        "src": "scene_2.mp4",
        "searchQuery": "hourglass sand time cinematic close up",
        "overlayText": "",
        "textPosition": "bottom-center",
        "overlayDarkness": 0.45,
        "showCaptions": True,
    },
]

VOICEOVER_TEXT = (
    "What if the Roman Empire never fell? "
    "What if the Library of Alexandria survived? "
    "This is Phantom Legacies. A new what-if, every single day."
)


def log(msg: str) -> None:
    print(f"[gen_trailer] {msg}", file=sys.stderr, flush=True)


def run_script(name: str, args: list[str]) -> dict:
    """Run a sibling script via subprocess, return parsed JSON stdout."""
    script_path = SCRIPTS_DIR / name
    cmd = [sys.executable, str(script_path)] + args
    log(f"Running: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)

    if result.stderr:
        for line in result.stderr.strip().splitlines():
            log(f"  {line}")

    if result.returncode != 0:
        raise RuntimeError(
            f"{name} failed (exit {result.returncode}): "
            f"{result.stderr.strip()[-200:]}"
        )

    # Parse the last JSON line from stdout (scripts may print progress first)
    for line in reversed(result.stdout.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            return json.loads(line)

    raise RuntimeError(f"{name} produced no JSON output: {result.stdout[:200]}")


def build_script_json(job_id: str, job_dir: Path, variant: str) -> dict:
    """Build and write the script.json for the trailer."""
    script = {
        "job_id": job_id,
        "topic": "Channel Trailer",
        "hook": {"text": "WHAT IF?", "fontSize": 64},
        "scenes": SCENES,
        "voiceover": {
            "src": "voiceover.wav",
            "script": VOICEOVER_TEXT,
        },
        "music": {"src": "music.mp3", "volume": 0.25},
        "captions": {
            "words": [],
            "highlightColor": "#C9A227",
            "startAtScene": 1,
        },
        "branding": {
            "username": "@PhantomLegacies",
            "accentColor": "#C9A227",
            "bgColor": "#0d0d1a",
        },
        "outro": {
            "followText": "Subscribe for daily alt-history",
            "ctaText": "New what-if every day",
        },
        "variant": variant,
    }

    with open(job_dir / "script.json", "w") as f:
        json.dump(script, f, indent=2)

    log(f"Wrote script.json ({len(SCENES)} scenes, {len(VOICEOVER_TEXT.split())} VO words)")
    return script


def download_stock_clips(job_dir: Path, scenes: list[dict]) -> None:
    """Download stock video for each scene."""
    for scene in scenes:
        idx = scene["index"]
        output = str(job_dir / scene["src"])
        query = scene["searchQuery"]
        dur = scene["durationSeconds"]

        log(f"Scene {idx}: fetching stock video for '{query}'")
        try:
            result = run_script("gen_stock_video.py", [
                "--query", query,
                "--output", output,
                "--duration-min", str(dur),
                "--duration-max", str(dur),
            ])
            if result.get("error"):
                log(f"  WARNING: stock video failed for scene {idx}: {result['error']}")
            else:
                log(f"  OK: {result.get('size_kb', '?')}KB")
        except Exception as e:
            log(f"  ERROR downloading scene {idx}: {e}")
            log("  Continuing — render may use fallback/blank for this scene")


def generate_voiceover(job_dir: Path) -> None:
    """Generate voiceover via Gemini TTS."""
    log("Generating voiceover (Gemini TTS)...")
    try:
        result = run_script("gen_tts.py", [
            "--job-dir", str(job_dir),
            "--provider", "gemini",
        ])
        if result.get("error"):
            raise RuntimeError(result["error"])
        log(f"  OK: voiceover.wav ({result.get('size_kb', '?')}KB)")
    except Exception as e:
        log(f"  ERROR generating voiceover: {e}")
        raise


def generate_captions(job_dir: Path) -> None:
    """Run Whisper transcription for word-level karaoke captions."""
    log("Generating word-level captions (Whisper)...")
    try:
        result = run_script("gen_whisper.py", [
            "--job-dir", str(job_dir),
        ])
        if result.get("error"):
            log(f"  WARNING: Whisper failed: {result['error']}")
            log("  Continuing without captions")
        else:
            word_count = result.get("word_count", "?")
            log(f"  OK: {word_count} words timestamped")
    except Exception as e:
        log(f"  WARNING: Whisper error: {e}")
        log("  Continuing without captions")


def pick_music(job_dir: Path) -> bool:
    """Pick a music track from the library. Returns True if music was found."""
    log("Picking background music from library...")
    try:
        result = run_script("gen_music_library.py", [
            "--pick",
            "--theme", "Empire",
        ])
        if result.get("error"):
            log(f"  Music pick failed: {result['error']}")
            return False

        src_path = result.get("path") or result.get("track")
        if not src_path or not Path(src_path).exists():
            log(f"  Music file not found: {src_path}")
            return False

        dst = job_dir / "music.mp3"
        shutil.copy2(src_path, dst)
        log(f"  OK: copied {Path(src_path).name} ({Path(src_path).stat().st_size // 1024}KB)")
        return True

    except Exception as e:
        log(f"  ERROR picking music: {e}")
        return False


def clear_music_from_script(job_dir: Path) -> None:
    """Remove music reference from script.json if no music available."""
    script_path = job_dir / "script.json"
    with open(script_path) as f:
        script = json.load(f)
    script["music"] = {"src": "", "volume": 0}
    with open(script_path, "w") as f:
        json.dump(script, f, indent=2)
    log("Cleared music from script.json (no track available)")


def trigger_render(job_id: str) -> dict:
    """Trigger Remotion render and wait for completion."""
    log("Triggering render...")
    result = run_script("trigger_render.py", [
        "--job-id", job_id,
        "--composition", "GenericReel",
    ])
    if result.get("error"):
        raise RuntimeError(f"Render failed: {result['error']}")
    return result


def main():
    parser = argparse.ArgumentParser(
        description="Generate a 15-second PhantomLegacies channel trailer"
    )
    parser.add_argument(
        "--variant", default="classic",
        help="Visual style variant (default: classic)"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Write script.json and exit without rendering"
    )
    args = parser.parse_args()

    # -- Create job directory --
    job_id = f"trailer-{uuid.uuid4().hex[:8]}"
    job_dir = JOBS_BASE / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    log(f"Job: {job_id}")
    log(f"Dir: {job_dir}")

    # -- Step 1: Write script.json --
    script = build_script_json(job_id, job_dir, args.variant)

    if args.dry_run:
        log("DRY RUN — script.json written, skipping render")
        print(json.dumps({
            "status": "dry_run",
            "job_id": job_id,
            "job_dir": str(job_dir),
            "script_json": str(job_dir / "script.json"),
        }))
        return

    # -- Step 2: Download stock video clips --
    try:
        download_stock_clips(job_dir, script["scenes"])
    except Exception as e:
        log(f"Stock video step had errors: {e}")
        log("Continuing — partial clips may still render")

    # -- Step 3: Generate voiceover --
    try:
        generate_voiceover(job_dir)
    except Exception as e:
        log(f"FATAL: voiceover generation failed: {e}")
        sys.exit(1)

    # -- Step 4: Whisper captions (word-level timestamps for karaoke) --
    generate_captions(job_dir)

    # -- Step 5: Pick background music --
    has_music = pick_music(job_dir)
    if not has_music:
        clear_music_from_script(job_dir)

    # -- Step 6: Trigger render --
    try:
        result = trigger_render(job_id)
    except Exception as e:
        log(f"FATAL: render failed: {e}")
        sys.exit(1)

    render_url = result.get("render_url", "")
    render_time = result.get("render_time_seconds", 0)

    log(f"Render complete in {render_time}s")
    log(f"Output: {render_url}")
    log("")
    log("Trailer ready. Upload manually to YouTube as a channel trailer.")

    print(json.dumps({
        "status": "ok",
        "job_id": job_id,
        "render_url": render_url,
        "render_time_seconds": render_time,
    }))


if __name__ == "__main__":
    main()
