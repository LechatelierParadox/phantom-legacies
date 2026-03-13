#!/usr/bin/env python3
"""upload_instagram.py — Upload rendered reel or carousel to Instagram via Graph API
Usage (reel):     python3 upload_instagram.py --job-id <id> --caption "..." --render-url "http://..."
Usage (carousel): python3 upload_instagram.py --job-id <id> --caption "..." --carousel-urls "url1,url2,..."
Requires: IG_ACCESS_TOKEN, IG_USER_ID in env
"""
import os, sys, json, argparse, time, urllib.request, urllib.parse, urllib.error

IG_ACCESS_TOKEN = os.environ.get('IG_ACCESS_TOKEN')
IG_USER_ID = os.environ.get('IG_USER_ID')
GRAPH_API = 'https://graph.instagram.com/v21.0'


def graph_post(endpoint, params):
    """POST to Graph API, return parsed JSON."""
    params['access_token'] = IG_ACCESS_TOKEN
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(
        f'{GRAPH_API}/{endpoint}',
        data=data,
        headers={'User-Agent': 'PhantomLegacies/1.0'},
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        err = e.read().decode()
        raise RuntimeError(f'Graph API {endpoint}: {e.code} {err[:300]}')


def graph_get(endpoint, params=None):
    """GET from Graph API, return parsed JSON."""
    params = params or {}
    params['access_token'] = IG_ACCESS_TOKEN
    qs = urllib.parse.urlencode(params)
    url = f'{GRAPH_API}/{endpoint}?{qs}'
    req = urllib.request.Request(url, headers={'User-Agent': 'PhantomLegacies/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        err = e.read().decode()
        raise RuntimeError(f'Graph API GET {endpoint}: {e.code} {err[:300]}')


# === REEL UPLOAD ===

def create_reel_container(video_url, caption):
    """Create a Reels media container. Returns container ID."""
    print(f"[upload_instagram] Creating reel container...", file=sys.stderr, flush=True)
    result = graph_post(f'{IG_USER_ID}/media', {
        'media_type': 'REELS',
        'video_url': video_url,
        'caption': caption[:2200],  # IG caption limit
        'share_to_feed': 'true',
        'thumb_offset': '1000',
    })
    container_id = result.get('id')
    if not container_id:
        raise RuntimeError(f'No container ID: {result}')
    print(f"[upload_instagram] Container: {container_id}", file=sys.stderr, flush=True)
    return container_id


# === CAROUSEL UPLOAD ===

def create_image_container(image_url):
    """Create a single image sub-container for carousel. Returns container ID."""
    print(f"[upload_instagram] Creating image sub-container: {image_url[:80]}...", file=sys.stderr, flush=True)
    result = graph_post(f'{IG_USER_ID}/media', {
        'image_url': image_url,
        'is_carousel_item': 'true',
    })
    container_id = result.get('id')
    if not container_id:
        raise RuntimeError(f'No sub-container ID: {result}')
    return container_id


def create_carousel_container(children_ids, caption):
    """Create carousel container referencing sub-containers. Returns container ID."""
    print(f"[upload_instagram] Creating carousel container ({len(children_ids)} items)...", file=sys.stderr, flush=True)
    result = graph_post(f'{IG_USER_ID}/media', {
        'media_type': 'CAROUSEL',
        'children': ','.join(children_ids),
        'caption': caption[:2200],
    })
    container_id = result.get('id')
    if not container_id:
        raise RuntimeError(f'No carousel container ID: {result}')
    print(f"[upload_instagram] Carousel container: {container_id}", file=sys.stderr, flush=True)
    return container_id


# === SHARED ===

def wait_for_container(container_id, timeout=300):
    """Poll container status until FINISHED or error. IG processes the media server-side."""
    print(f"[upload_instagram] Waiting for processing...", file=sys.stderr, flush=True)
    start = time.time()
    while time.time() - start < timeout:
        result = graph_get(container_id, {'fields': 'status_code,status'})
        status = result.get('status_code', '')
        print(f"[upload_instagram] Status: {status}", file=sys.stderr, flush=True)

        if status == 'FINISHED':
            return True
        elif status == 'ERROR':
            error_msg = result.get('status', 'Unknown error')
            raise RuntimeError(f'Container processing failed: {error_msg}')
        elif status == 'EXPIRED':
            raise RuntimeError('Container expired before publishing')

        time.sleep(10)

    raise RuntimeError(f'Container processing timed out after {timeout}s')


def publish_container(container_id):
    """Publish the processed container. Returns media ID."""
    print(f"[upload_instagram] Publishing...", file=sys.stderr, flush=True)
    result = graph_post(f'{IG_USER_ID}/media_publish', {
        'creation_id': container_id,
    })
    media_id = result.get('id')
    if not media_id:
        raise RuntimeError(f'No media ID in publish response: {result}')
    return media_id


def get_permalink(media_id):
    """Get the permalink for a published media."""
    try:
        result = graph_get(media_id, {'fields': 'permalink'})
        return result.get('permalink')
    except Exception:
        return None


# === UPLOAD FLOWS ===

def upload_reel(video_url, caption):
    """Full reel upload: create container → wait → publish → permalink."""
    container_id = create_reel_container(video_url, caption)
    wait_for_container(container_id, timeout=300)
    media_id = publish_container(container_id)
    permalink = get_permalink(media_id)
    return media_id, permalink, container_id


def upload_carousel(image_urls, caption):
    """Full carousel upload: create sub-containers → carousel → wait → publish → permalink."""
    # Step 1: Create sub-containers for each image
    children_ids = []
    for url in image_urls:
        cid = create_image_container(url)
        children_ids.append(cid)
        time.sleep(1)  # small delay to avoid rate limiting

    # Step 2: Create carousel container
    carousel_id = create_carousel_container(children_ids, caption)

    # Step 3: Wait for processing
    wait_for_container(carousel_id, timeout=300)

    # Step 4: Publish
    media_id = publish_container(carousel_id)
    permalink = get_permalink(media_id)

    print(f"[upload_instagram] Carousel published: {permalink or media_id}", file=sys.stderr, flush=True)
    return media_id, permalink, carousel_id


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--job-id', required=True, help='Job ID')
    parser.add_argument('--caption', default='', help='Instagram caption text')
    parser.add_argument('--render-url', default=None, help='Publicly accessible render MP4 URL (for reels)')
    parser.add_argument('--carousel-urls', default=None, help='Comma-separated public image URLs (for carousels)')
    args = parser.parse_args()

    if not IG_ACCESS_TOKEN or not IG_USER_ID:
        print(json.dumps({'error': 'IG_ACCESS_TOKEN and IG_USER_ID not set'}))
        sys.exit(1)

    is_carousel = bool(args.carousel_urls)
    is_reel = bool(args.render_url)

    if not is_carousel and not is_reel:
        print(json.dumps({'error': 'Must provide --render-url (reel) or --carousel-urls (carousel)'}))
        sys.exit(1)

    print(f"[upload_instagram] Job: {args.job_id}", file=sys.stderr, flush=True)
    print(f"[upload_instagram] Mode: {'carousel' if is_carousel else 'reel'}", file=sys.stderr, flush=True)

    try:
        if is_carousel:
            urls = [u.strip() for u in args.carousel_urls.split(',') if u.strip()]
            print(f"[upload_instagram] Carousel images: {len(urls)}", file=sys.stderr, flush=True)
            if len(urls) < 2:
                raise RuntimeError(f'Carousel needs at least 2 images, got {len(urls)}')
            if len(urls) > 10:
                raise RuntimeError(f'Carousel max 10 images, got {len(urls)}')
            media_id, permalink, container_id = upload_carousel(urls, args.caption)
        else:
            print(f"[upload_instagram] Video URL: {args.render_url}", file=sys.stderr, flush=True)
            media_id, permalink, container_id = upload_reel(args.render_url, args.caption)

        print(f"[upload_instagram] Published: {permalink or media_id}", file=sys.stderr, flush=True)
        print(json.dumps({
            'status': 'ok',
            'media_id': media_id,
            'permalink': permalink,
            'container_id': container_id,
            'type': 'carousel' if is_carousel else 'reel',
        }))

    except Exception as e:
        print(f"[upload_instagram] Failed: {e}", file=sys.stderr, flush=True)
        print(json.dumps({'error': str(e)}))
        sys.exit(1)


if __name__ == '__main__':
    main()
