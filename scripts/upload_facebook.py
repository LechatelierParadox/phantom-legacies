#!/usr/bin/env python3
"""upload_facebook.py — Upload video as Facebook Reel via Graph API

Usage: python3 upload_facebook.py --job-id <id> --caption "..." --render-url "https://..."

Requires env: FB_PAGE_ACCESS_TOKEN, FB_PAGE_ID

Flow (3-step Reels Publishing API):
  1. Initialize upload  → POST /{page-id}/video_reels?upload_phase=start
  2. Upload video via CDN → POST rupload.facebook.com with file_url header
  3. Publish reel        → POST /{page-id}/video_reels?upload_phase=finish
"""
import os, sys, json, argparse, time, urllib.request, urllib.parse, urllib.error

FB_ACCESS_TOKEN = os.environ.get('FB_PAGE_ACCESS_TOKEN', '')
FB_PAGE_ID = os.environ.get('FB_PAGE_ID', '')
GRAPH_API = 'https://graph.facebook.com/v25.0'
RUPLOAD_API = 'https://rupload.facebook.com/video-upload/v25.0'

HEADERS = {'User-Agent': 'PhantomLegacies/1.0'}


def log(msg):
    print(f'[upload_facebook] {msg}', file=sys.stderr, flush=True)


def graph_post(endpoint, params):
    """POST to Graph API, return parsed JSON."""
    params['access_token'] = FB_ACCESS_TOKEN
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(
        f'{GRAPH_API}/{endpoint}',
        data=data,
        headers=HEADERS,
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        err = e.read().decode()
        raise RuntimeError(f'Graph API POST {endpoint}: {e.code} {err[:400]}')


def graph_get(endpoint, params=None):
    """GET from Graph API, return parsed JSON."""
    params = params or {}
    params['access_token'] = FB_ACCESS_TOKEN
    qs = urllib.parse.urlencode(params)
    url = f'{GRAPH_API}/{endpoint}?{qs}'
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        err = e.read().decode()
        raise RuntimeError(f'Graph API GET {endpoint}: {e.code} {err[:400]}')


# === STEP 1: Initialize upload ===

def init_upload():
    """Start a Reels upload session. Returns video_id."""
    log('Initializing upload...')
    result = graph_post(f'{FB_PAGE_ID}/video_reels', {
        'upload_phase': 'start',
    })
    video_id = result.get('video_id')
    if not video_id:
        raise RuntimeError(f'No video_id in init response: {result}')
    log(f'Video ID: {video_id}')
    return video_id


# === STEP 2: Upload video via CDN URL ===

def upload_video(video_id, video_url):
    """Upload video from CDN URL using rupload endpoint."""
    log(f'Uploading via CDN: {video_url[:100]}...')
    url = f'{RUPLOAD_API}/{video_id}'
    req = urllib.request.Request(url, data=b'', method='POST', headers={
        'Authorization': f'OAuth {FB_ACCESS_TOKEN}',
        'file_url': video_url,
    })
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            result = json.loads(resp.read())
            log(f'Upload response: {json.dumps(result)[:200]}')
            success = result.get('success', result.get('h264_720p_mp4'))
            if not success and 'error' in result:
                raise RuntimeError(f'Upload failed: {result}')
            return result
    except urllib.error.HTTPError as e:
        err = e.read().decode()
        raise RuntimeError(f'rupload {video_id}: {e.code} {err[:400]}')


# === STEP 3: Publish the Reel ===

def publish_reel(video_id, description):
    """Finish upload and publish as Reel."""
    log('Publishing reel...')
    result = graph_post(f'{FB_PAGE_ID}/video_reels', {
        'upload_phase': 'finish',
        'video_id': video_id,
        'video_state': 'PUBLISHED',
        'description': description[:2200],
    })
    log(f'Publish response: {json.dumps(result)[:200]}')
    success = result.get('success', False)
    if not success and 'error' in result:
        raise RuntimeError(f'Publish failed: {result}')
    return result


# === Status polling ===

def wait_for_processing(video_id, timeout=300):
    """Poll video status until ready or error."""
    log('Waiting for processing...')
    start = time.time()
    while time.time() - start < timeout:
        try:
            result = graph_get(video_id, {'fields': 'status'})
            status = result.get('status', {})
            phase = status.get('video_status', status.get('uploading_phase', {}).get('status', ''))
            log(f'Status: {json.dumps(status)[:200]}')

            if phase in ('ready', 'complete', 'published'):
                return True
            if phase == 'error':
                raise RuntimeError(f'Video processing error: {status}')
        except RuntimeError:
            raise
        except Exception as e:
            log(f'Status check error (retrying): {e}')

        time.sleep(10)

    # Timeout isn't necessarily fatal — FB may still be processing
    log(f'Status polling timed out after {timeout}s (may still succeed)')
    return False


# === Get permalink ===

def get_permalink(video_id):
    """Get the permalink for a published video."""
    try:
        result = graph_get(video_id, {'fields': 'permalink_url'})
        return result.get('permalink_url')
    except Exception:
        return None


# === Main flow ===

def upload_reel(video_url, caption):
    """Full Facebook Reel upload: init → upload → publish → permalink."""
    video_id = init_upload()
    upload_video(video_id, video_url)

    # Brief pause before publishing — FB needs time to process
    time.sleep(5)

    publish_reel(video_id, caption)
    wait_for_processing(video_id, timeout=300)

    permalink = get_permalink(video_id)
    log(f'Published: {permalink or video_id}')
    return video_id, permalink


def main():
    parser = argparse.ArgumentParser(description='Upload Facebook Reel')
    parser.add_argument('--job-id', required=True, help='Job ID for logging')
    parser.add_argument('--caption', default='', help='Reel description text')
    parser.add_argument('--render-url', required=True, help='Public CDN URL for the video (R2)')
    args = parser.parse_args()

    if not FB_ACCESS_TOKEN or not FB_PAGE_ID:
        print(json.dumps({'error': 'FB_PAGE_ACCESS_TOKEN and FB_PAGE_ID not set in env'}))
        sys.exit(1)

    log(f'Job: {args.job_id}')
    log(f'Video URL: {args.render_url}')

    try:
        video_id, permalink = upload_reel(args.render_url, args.caption)

        print(json.dumps({
            'status': 'ok',
            'video_id': video_id,
            'permalink': permalink,
            'type': 'reel',
        }))

    except Exception as e:
        log(f'Failed: {e}')
        print(json.dumps({'error': str(e)}))
        sys.exit(1)


if __name__ == '__main__':
    main()
