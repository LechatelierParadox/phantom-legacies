#!/usr/bin/env python3
"""trigger_render.py — Submit job to Remotion render API and poll for completion
Usage: python3 trigger_render.py --job-id <id> [--composition GenericReel]
Reads script.json, builds props.json, POSTs to /render, polls, returns render URL.
"""
import os, sys, json, argparse, time, urllib.request, urllib.error
from pathlib import Path

RENDER_TOKEN = os.environ.get('RENDER_API_TOKEN', '')
RENDER_URL = os.environ.get('RENDER_API_URL', 'http://remotion-renderer:3001')


def api_call(method, path, data=None):
    url = f"{RENDER_URL}{path}"
    headers = {'Content-Type': 'application/json'}
    if RENDER_TOKEN:
        headers['Authorization'] = f'Bearer {RENDER_TOKEN}'
    body = json.dumps(data).encode() if data else None
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--job-id', required=True)
    parser.add_argument('--composition', default='GenericReel')
    args = parser.parse_args()

    job_dir = Path(f'public/jobs/{args.job_id}')
    script_path = job_dir / 'script.json'
    if not script_path.exists():
        print(json.dumps({'error': f'script.json not found: {script_path}'}))
        sys.exit(1)

    with open(script_path) as f:
        script = json.load(f)

    # Build Remotion props from script
    props = {
        'jobId': args.job_id,
        'scenes': script.get('scenes', []),
        'captions': script.get('captions', {'words': [], 'highlightColor': '#C9A227', 'startAtScene': 1}),
        'voiceover': script.get('voiceover', {}),
        'music': script.get('music', {}),
        'branding': script.get('branding', {'username': '@PhantomLegacies', 'accentColor': '#C9A227', 'bgColor': '#0d0d1a'}),
        'hook': script.get('hook', {}),
        'outro': script.get('outro', {'followText': 'Follow for more alt-history', 'ctaText': 'Drop your take below \U0001f447'}),
        'variant': script.get('variant', 'classic'),
    }

    # Save props.json for manual render reuse
    with open(job_dir / 'props.json', 'w') as f:
        json.dump(props, f, indent=2)

    output_filename = f"PhantomLegacies_{args.job_id}.mp4"
    print(f"[trigger_render] Submitting {args.composition} for job {args.job_id}...", file=sys.stderr, flush=True)

    result = api_call('POST', '/render', {
        'composition': args.composition,
        'outputFilename': output_filename,
        'props': props,
    })
    render_id = result.get('jobId') or result.get('renderId') or result.get('id') or args.job_id
    print(f"[trigger_render] Render ID: {render_id}", file=sys.stderr, flush=True)

    start_time = time.time()
    for attempt in range(90):  # max 15 min
        time.sleep(10)
        try:
            status = api_call('GET', f'/status/{render_id}')
        except Exception as e:
            print(f"[trigger_render] Poll error: {e}", file=sys.stderr, flush=True)
            continue

        st = status.get('status', 'unknown')
        progress = status.get('progress', 0)
        elapsed = int(time.time() - start_time)

        if attempt % 3 == 0:
            print(f"[trigger_render] {st} {progress}% ({elapsed}s)", file=sys.stderr, flush=True)

        if st == 'done':
            fname = status.get('filename', output_filename)
            render_url = status.get('url') or f"/renders/{fname}" 
            script['render_url'] = render_url
            script['render_time_seconds'] = elapsed
            with open(script_path, 'w') as f:
                json.dump(script, f, indent=2)
            print(f"[trigger_render] Done in {elapsed}s: {render_url}", file=sys.stderr, flush=True)
            print(json.dumps({'status': 'ok', 'render_url': render_url,
                              'render_time_seconds': elapsed, 'job_id': args.job_id}))
            return

        if st in ('error', 'failed'):
            print(json.dumps({'error': f"Render failed: {status.get('error', 'unknown')}"}))
            sys.exit(1)

    print(json.dumps({'error': 'Render timed out after 15 minutes'}))
    sys.exit(1)


if __name__ == '__main__':
    main()
