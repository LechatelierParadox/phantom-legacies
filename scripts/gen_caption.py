#!/usr/bin/env python3
"""gen_caption.py — Generate multi-platform captions + hashtags via Gemini
Usage: python3 gen_caption.py --job-dir public/jobs/<id>
Writes caption.json (instagram, youtube, twitter), updates script.json
"""
import os, sys, json, argparse, re
try:
    from json_repair import repair_json as _lib_repair_json
except ImportError:
    _lib_repair_json = None
from pathlib import Path

GEMINI_KEY = os.environ.get('GEMINI_API_KEY')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--job-dir', required=True)
    args = parser.parse_args()

    if not GEMINI_KEY:
        print(json.dumps({'error': 'GEMINI_API_KEY not set'}))
        sys.exit(1)

    from google import genai
    from google.genai import types
    client = genai.Client(api_key=GEMINI_KEY)

    job_dir = Path(args.job_dir)
    with open(job_dir / 'script.json') as f:
        script = json.load(f)

    topic = script.get('topic', '')
    vo_excerpt = script.get('voiceover', {}).get('script', '')[:300]

    prompt = f"""You are writing social media copy for @PhantomLegacies, a faceless alt-history short-form video channel. Each platform has different requirements — tailor the tone and format precisely.

Topic: {topic}
Voiceover excerpt: {vo_excerpt}...

Generate copy for THREE platforms plus hashtags:

### Instagram caption
- 2-3 short sentences MAX. Brevity wins on IG.
- Line 1: Punchy hook statement (NOT all caps — normal case, conversational tone)
- Line 2: One dramatic detail or surprising fact
- Line 3: Short engagement question that demands a comment (binary choice or fill-in-the-blank)
- 1 emoji max. No forced "Follow @PhantomLegacies" CTA — let the content earn the follow.
- NO hashtags in the caption body (they go in the hashtags field)
- NO markdown formatting (no ** bold **, no # headers)
- Sound like a real person, not a brand. Casual, confident, slightly provocative.

### YouTube description
- FIRST LINE (most important — shows in search results): "The past was never set in stone. Subscribe for daily alt-history → @PhantomLegaciesHQ"
- Blank line
- Second line: 1-sentence compelling summary of THIS specific video
- "Comment which outcome YOU think would happen 👇"
- Blank line
- "📱 Follow Phantom Legacies everywhere:"
- "Instagram: instagram.com/phantomlegacies"
- "Facebook: facebook.com/{os.environ.get("FB_PAGE_ID", "YOUR_FB_PAGE_ID")}"
- "Twitter/X: x.com/PhantomLegacy0"
- Blank line
- "Topics: " followed by 5-8 relevant SEO keywords separated by commas
- Blank line
- Hashtags on final line joined with spaces

### Twitter/X text
- Single punchy sentence, provocative and designed for retweets
- Under 200 characters total (leave room for link + hashtags to be appended)
- Clickbait energy — make people NEED to click
- NO emojis, NO hashtags (those get appended separately)

### Hashtags
- Exactly 3-5 hashtags total. Less is more in 2026.
- Mix: 1 broad (#AlternateHistory), 1-2 niche (#WhatIfHistory), 1-2 topic-specific (e.g. #WhatIfRome)
- NO generic spam tags (#FYP #Viral #LearnOnInstagram) — these dilute discovery
- NO more than 5 hashtags. Quality over quantity.

Return ONLY valid JSON:
{{"instagram_caption": "...", "youtube_description": "...", "twitter_text": "...", "hashtags": ["#AlternateHistory", "#WhatIfRome", "#HistoryRewritten"]}}"""

    def _try_parse(text):
        text = text.strip()
        if text.startswith('```'):
            text = re.sub(r'^```(?:json)?\n?', '', text)
            text = re.sub(r'\n?```$', '', text)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            if _lib_repair_json:
                repaired = _lib_repair_json(text)
                if isinstance(repaired, str):
                    return json.loads(repaired)
                return repaired
            raise

    result = None
    for attempt, temp in enumerate([0.9, 0.5, 0.2], 1):
        try:
            resp = client.models.generate_content(
                model='gemini-2.5-flash',
                contents=prompt + ("\n\nCRITICAL: Return ONLY valid JSON." if attempt == 3 else ""),
                config=types.GenerateContentConfig(
                    response_mime_type='application/json',
                    temperature=temp,
                    max_output_tokens=2048,
                ),
            )
            result = _try_parse(resp.text)
            # Validate essential keys exist
            if not result.get('instagram_caption'):
                raise ValueError("Missing instagram_caption")
            break
        except Exception as e:
            print(f'[gen_caption] Attempt {attempt} failed: {e}', file=sys.stderr, flush=True)
            if attempt == 3:
                print(json.dumps({"error": f"Caption gen failed after 3 attempts: {e}"}))
                sys.exit(1)

    caption_path = job_dir / 'caption.json'
    with open(caption_path, 'w') as f:
        json.dump(result, f, indent=2)

    script['instagram_caption'] = result.get('instagram_caption', '')
    script['youtube_description'] = result.get('youtube_description', '')
    script['twitter_text'] = result.get('twitter_text', '')
    script['hashtags'] = result.get('hashtags', [])
    with open(job_dir / 'script.json', 'w') as f:
        json.dump(script, f, indent=2)

    print(f"[gen_caption] IG: {result.get('instagram_caption', '')[:60]}...", file=sys.stderr, flush=True)
    print(f"[gen_caption] TW: {result.get('twitter_text', '')[:60]}...", file=sys.stderr, flush=True)
    print(json.dumps({
        'status': 'ok',
        'caption_path': str(caption_path),
        'instagram_caption': result.get('instagram_caption'),
        'youtube_description': result.get('youtube_description'),
        'twitter_text': result.get('twitter_text'),
        'hashtags': result.get('hashtags'),
    }))


if __name__ == '__main__':
    main()
