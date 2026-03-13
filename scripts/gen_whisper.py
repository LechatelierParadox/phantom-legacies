#!/usr/bin/env python3
"""gen_whisper.py — Transcribe voiceover.wav with word-level timestamps
Primary: OpenAI Whisper API. Fallback: estimate from VO text + audio duration.
Usage: python3 gen_whisper.py --job-dir public/jobs/<id>
Writes: transcript.json [{word, startMs, endMs}], updates script.json captions.words
"""
import os, sys, json, argparse, subprocess
from pathlib import Path

OPENAI_KEY = os.environ.get('OPENAI_API_KEY')


def get_audio_duration_ms(wav_path):
    """Get audio duration in milliseconds using ffprobe."""
    try:
        result = subprocess.run(
            ['ffprobe', '-v', 'quiet', '-show_entries', 'format=duration',
             '-of', 'csv=p=0', str(wav_path)],
            capture_output=True, text=True, timeout=10
        )
        return int(float(result.stdout.strip()) * 1000)
    except Exception:
        return 30000  # fallback 30s


def estimate_word_timestamps(vo_text, duration_ms):
    """Estimate word-level timestamps by distributing words evenly across audio duration."""
    raw_words = vo_text.strip().split()
    if not raw_words:
        return []

    # Leave a small buffer at start (200ms) and end (300ms)
    start_offset = 200
    end_offset = 300
    usable_ms = duration_ms - start_offset - end_offset
    if usable_ms < 1000:
        usable_ms = duration_ms

    ms_per_word = usable_ms / len(raw_words)

    words = []
    for i, w in enumerate(raw_words):
        word_start = int(start_offset + i * ms_per_word)
        word_end = int(start_offset + (i + 1) * ms_per_word)
        words.append({
            'word': w,
            'startMs': word_start,
            'endMs': word_end,
        })
    return words


def transcribe_openai(wav_path):
    """Transcribe with OpenAI Whisper API — returns word list or raises."""
    if not OPENAI_KEY:
        raise RuntimeError('OPENAI_API_KEY not set')

    from openai import OpenAI
    client = OpenAI(api_key=OPENAI_KEY)

    with open(wav_path, 'rb') as f:
        result = client.audio.transcriptions.create(
            model='whisper-1',
            file=f,
            response_format='verbose_json',
            timestamp_granularities=['word'],
        )

    words = []
    if hasattr(result, 'words') and result.words:
        for w in result.words:
            words.append({
                'word': w.word.strip(),
                'startMs': int(w.start * 1000),
                'endMs': int(w.end * 1000),
            })
    elif hasattr(result, 'segments') and result.segments:
        print("[gen_whisper] No word-timestamps, estimating from segments", file=sys.stderr)
        for seg in result.segments:
            seg_words = seg.text.strip().split()
            if not seg_words:
                continue
            dur_per_word = (seg.end - seg.start) / len(seg_words)
            for i, w in enumerate(seg_words):
                words.append({
                    'word': w,
                    'startMs': int((seg.start + i * dur_per_word) * 1000),
                    'endMs': int((seg.start + (i + 1) * dur_per_word) * 1000),
                })
    return words


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--job-dir', required=True)
    args = parser.parse_args()

    job_dir = Path(args.job_dir)
    wav_path = job_dir / 'voiceover.wav'
    if not wav_path.exists():
        print(json.dumps({'error': f'voiceover.wav not found at {wav_path}'}))
        sys.exit(1)

    print(f"[gen_whisper] Transcribing {wav_path}...", file=sys.stderr, flush=True)

    method = 'whisper'
    try:
        words = transcribe_openai(wav_path)
    except Exception as e:
        err_str = str(e)
        print(f"[gen_whisper] OpenAI Whisper failed: {err_str[:120]}", file=sys.stderr, flush=True)
        print(f"[gen_whisper] Falling back to estimated timestamps from VO text", file=sys.stderr, flush=True)
        method = 'estimated'

        # Read VO text from script.json
        script_path = job_dir / 'script.json'
        vo_text = ''
        if script_path.exists():
            with open(script_path) as f:
                script = json.load(f)
            vo_text = script.get('voiceover', {}).get('script', '')

        if not vo_text:
            print(json.dumps({'error': 'No VO text for fallback estimation'}))
            sys.exit(1)

        duration_ms = get_audio_duration_ms(wav_path)
        words = estimate_word_timestamps(vo_text, duration_ms)
        print(f"[gen_whisper] Estimated {len(words)} words over {duration_ms}ms", file=sys.stderr, flush=True)

    # Save transcript
    transcript_path = job_dir / 'transcript.json'
    with open(transcript_path, 'w') as f:
        json.dump(words, f, indent=2)

    # Update script.json
    script_path = job_dir / 'script.json'
    if script_path.exists():
        with open(script_path) as f:
            script = json.load(f)
        script.setdefault('captions', {})['words'] = words
        with open(script_path, 'w') as f:
            json.dump(script, f, indent=2)

    print(f"[gen_whisper] {len(words)} words transcribed ({method})", file=sys.stderr, flush=True)
    print(json.dumps({'status': 'ok', 'words': len(words), 'method': method,
                      'transcript_path': str(transcript_path)}))


if __name__ == '__main__':
    main()
