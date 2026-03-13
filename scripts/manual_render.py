#!/usr/bin/env python3
"""manual_render.py — Render from existing job assets (skip AI generation)
Usage: python3 manual_render.py --job-id <id>
Use when: you SCP'd clips manually, retrying a failed render, testing template.
"""
import os, sys, json, argparse, subprocess
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--job-id', required=True)
    args = parser.parse_args()

    job_dir = Path(f'public/jobs/{args.job_id}')
    if not job_dir.exists():
        print(json.dumps({'error': f'Job directory not found: {job_dir}'}))
        sys.exit(1)

    assets = [f.name for f in job_dir.iterdir()]
    print(f"[manual_render] Job: {args.job_id}", file=sys.stderr, flush=True)
    print(f"[manual_render] Assets: {assets}", file=sys.stderr, flush=True)

    if not (job_dir / 'script.json').exists():
        print(json.dumps({'error': 'script.json not found. Create it or run gen_script.py first.'}))
        sys.exit(1)

    with open(job_dir / 'script.json') as f:
        script = json.load(f)

    # Warn about missing assets
    for scene in script.get('scenes', []):
        src = scene.get('src')
        if src and not (job_dir / src).exists():
            print(f"[manual_render] Warning: missing {src} — scene {scene['index']} will be blank", file=sys.stderr)

    # Run trigger_render
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / 'trigger_render.py'), '--job-id', args.job_id],
        capture_output=True, text=True, env=os.environ.copy()
    )
    for line in (proc.stderr or '').strip().split('\n'):
        if line.strip():
            print(f"  {line}", file=sys.stderr, flush=True)
    if proc.returncode != 0:
        print(proc.stdout)
        sys.exit(1)

    output = json.loads(proc.stdout)
    print(json.dumps({'status': 'ok', 'job_id': args.job_id, **output}))


if __name__ == '__main__':
    main()
