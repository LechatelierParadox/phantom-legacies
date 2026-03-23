#!/root/.openclaw/workspace/skills/phantom-legacies/venv/bin/python3
"""gen_script.py — Generate PhantomLegacies reel script via Gemini 2.5 Flash
Usage: python3 gen_script.py --topic "What if Genghis Khan was defeated?" [--job-id auto] [--hook-style detail|dramatic] [--hook-text "..."]
Output: script.json in /root/remotion/public/jobs/<job-id>/
"""
import os, sys, json, argparse, re
from json_repair import repair_json as _lib_repair_json
from datetime import datetime

GEMINI_KEY = os.environ.get('GEMINI_API_KEY')
if not GEMINI_KEY:
    print(json.dumps({'error': 'GEMINI_API_KEY not set'}))
    sys.exit(1)

try:
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=GEMINI_KEY)
except ImportError:
    print(json.dumps({'error': 'Run: pip install google-genai'}))
    sys.exit(1)

SYSTEM_PROMPT = """You are the content strategist for @PhantomLegacies, a faceless alt-history YouTube Shorts / Instagram Reels channel.

CRITICAL: Total video MUST be under 55 seconds (scenes + 4s outro = under 59s). YouTube Shorts max is 60s.

REEL STRUCTURE (6 scenes, ~34s content + 4s auto-outro = ~38s total):
- Scene 0 (Hook, 3s): video, video_mode=stock. Bold hook text overlay. NO voiceover, NO captions. Must grab in first 2 seconds.
- Scene 1 (Setup, 6s): video, video_mode=stock. Historical context. VO + captions begin.
- Scene 2 (Pivot, 5s): video, video_mode=stock. The turning point — pivots to alt-history. VO continues.
- Scene 3 (World 1, 7s): video, video_mode=stock. First alt-history consequence. Stock footage. VO continues.
- Scene 4 (World 2, 7s): video, video_mode=stock. Second consequence. Stock footage. VO continues.
- Scene 5 (Reveal, 6s): video, video_mode=stock. Punchline / emotional closer + CTA. VO ends.

For ALL scenes: write a 4-6 word Pexels portrait video search query (searchQuery field).
For ai scenes: write a cinematic visual description for Sora (alternate-history world that doesn't exist).

HOOK TEXT (scene 0 overlayText): Must be SPECIFIC and provocative, not just the topic as a question.
BAD: "What if Napoleon Won at Waterloo?" (boring, generic)
GOOD: "Napoleon had 72,000 men. He needed 10 more minutes."
GOOD: "One bullet satisfies. Caesar lives. Rome never falls."
GOOD: "The Library burns. 400,000 scrolls. Gone. But what if it didn't?"
Use a specific detail, number, or dramatic statement that creates instant tension.

OVERLAY TEXT: Each scene's overlayText MUST be unique and specific to the topic.
- Scene 0: Specific hook (see above)
- Scene 2: A unique pivoting statement for THIS topic (NEVER use "But what if history flipped?" — that's banned)
- Scene 5: A unique, thought-provoking closer for THIS topic (NEVER use "History changed forever." — that's banned)
Every overlay must feel like it was written specifically for this topic, not copied from a template.

VOICEOVER: Write a punchy, dramatic narration of EXACTLY 60-80 words. Must fit in ~20 seconds of speech. Count carefully — NEVER exceed 80 words.
- Starts at scene 1 (NOT the hook).
- Use short sentences. Create urgency. Vary rhythm — mix punchy fragments with one longer sentence.
- The SECOND-TO-LAST sentence should include a natural subscribe nudge woven into the narrative. NOT a robotic "please subscribe" — something ominous and thematic.
  PERFECT: "Subscribe — because the past was never set in stone." / "Hit subscribe before this timeline closes." / "Subscribe. History rewrites itself daily."
  GOOD: "If you want to see what else history got wrong, subscribe." / "Subscribe — more buried timelines are coming."
  BAD: "Please subscribe to our channel for more content." (robotic, kills the mood)
  The subscribe line must feel like part of the story, not an interruption.
- The LAST sentence MUST be a punchy call-to-action that compels viewers to comment. ALTERNATE between two styles:
  STYLE A — Topic opinion (use ~60% of the time): Pose a binary choice or demand a one-word answer about the topic.
    PERFECT: "Rome survives or crumbles — pick one." / "Would you have pulled the trigger? Yes or no." / "One side wins. Tell me which."
    GOOD: "Could they have won? Drop your answer." / "Which empire falls first? Comment now."
  STYLE B — What to cover next (use ~40% of the time): Ask viewers what alt-history scenario they want to see next. Must feel specific and exciting, not generic.
    PERFECT: "What empire should I rewrite next? Drop it below." / "Name a war you want me to flip. Best comment gets a reel."
    GOOD: "What moment in history should have gone differently? Tell me." / "You pick the next timeline. Comment the era."
    BAD: "What do you want to see next?" (too generic — needs a specific framing)
  Both styles must feel natural and dramatic, not like a podcast ad read.
  The CTA must reference the SPECIFIC topic or a specific historical framing, not be lazy or generic.
- Do NOT pad with filler. Every sentence must advance the story.

MUSIC: The music prompt MUST match the topic era and mood. DO NOT use a generic prompt.
- Military/war topics: "Intense cinematic war drums and brass, building tension, 30 seconds"
- Ancient empires: "Epic orchestral with ancient instruments, grand and sweeping, 30 seconds"
- Modern history (1900s+): "Dark ambient electronic with tense strings, documentary style, 30 seconds"
- Science/discovery: "Wonder-filled orchestral with ethereal synths, discovery mood, 30 seconds"
- Revolution: "Rising revolutionary drums and choir, building to climax, 30 seconds"
- Culture/society: "Emotional cinematic strings with cultural instruments, reflective, 30 seconds"
Choose the closest match. Never default to "dark medieval atmosphere" for non-medieval topics.

HASHTAGS: Generate topic-specific hashtags. Include:
- 3 topic-specific tags (e.g., #RomanEmpire, #AncientRome, #JuliusCaesar for a Rome topic)
- 2 niche tags: #AlternateHistory #WhatIf (always include these)
- 3 discovery tags chosen from: #HistoryShorts #DidYouKnow #MindBlown #HistoryFacts #HistoryNerd #KnowledgeBomb
Total: 8 hashtags. NEVER use the same 5 generic tags for every reel.

SHORT TITLE (for YouTube):
Generate a punchy, curiosity-driven title under 55 characters. This is what viewers see.
RULES:
- REQUIRED FIELD — every script MUST include a short_title
- Max 55 characters (hard limit — YouTube truncates beyond this in Shorts feed)
- Use "vs." for matchups: "Roman Legion vs. Modern Insurgency"
- Use dramatic framing: "The Day Rome Almost Died" / "Napoleon's Biggest Mistake"
- Use curiosity gaps: "The Battle That Changed Everything"
- 1 emoji MAX at the end (optional): ⚔️ 🏛️ 💀 🌍 🔥
- NEVER start with "What If" (save that for the hook/description)
- NEVER use #Shorts or #AlternateHistory in the title
BAD: "What if the Roman Empire never fell and continued to dominate the world?" (too long, boring)
GOOD: "Rome Never Falls ⚔️" / "Napoleon vs. Modern Military 💀" / "The Library That Could've Changed Everything"

OUTPUT: Return ONLY valid JSON, no markdown."""

SCHEMA = {
  "job_id": "what-if-topic-YYYYMMDD-HHMM",
  "topic": "What if ...?",
  "short_title": "Roman Legion vs. Modern Insurgency",
  "hook": {"text": "What if ...?", "fontSize": 58},
  "scenes": [
    {"index": 0, "type": "video", "video_mode": "stock", "durationSeconds": 3, "src": None,
     "searchQuery": "pexels search query", "visualDescription": "...",
     "overlayText": "What if ...?", "textPosition": "center", "overlayDarkness": 0.55, "showCaptions": False},
    {"index": 1, "type": "video", "video_mode": "stock", "durationSeconds": 6, "src": None,
     "searchQuery": "pexels search query", "visualDescription": "...",
     "overlayText": None, "textPosition": "bottom", "overlayDarkness": 0.4, "showCaptions": True},
    {"index": 2, "type": "video", "video_mode": "stock", "durationSeconds": 5, "src": None,
     "searchQuery": "pexels search query", "visualDescription": "...",
     "overlayText": "UNIQUE pivot statement for this topic (never generic)", "textPosition": "center", "overlayDarkness": 0.35, "showCaptions": True},
    {"index": 3, "type": "video", "video_mode": "stock", "durationSeconds": 7, "src": None,
     "searchQuery": "pexels search query", "visualDescription": "...",
     "overlayText": None, "textPosition": "bottom", "overlayDarkness": 0.4, "showCaptions": True},
    {"index": 4, "type": "video", "video_mode": "stock", "durationSeconds": 7, "src": None,
     "searchQuery": "pexels search query", "visualDescription": "...",
     "overlayText": None, "textPosition": "bottom", "overlayDarkness": 0.4, "showCaptions": True},
    {"index": 5, "type": "video", "video_mode": "stock", "durationSeconds": 6, "src": None,
     "searchQuery": "pexels search query", "visualDescription": "...",
     "overlayText": "UNIQUE thought-provoking closer for this topic (never generic)", "textPosition": "center", "overlayDarkness": 0.3, "showCaptions": True}
  ],
  "voiceover": {"file": None, "startAtScene": 1, "volume": 0.92,
                "script": "Punchy 60-80 word narration starting at scene 1..."},
  "captions": {"words": [], "highlightColor": "#C9A227", "startAtScene": 1},
  "music": {"file": None, "volume": 0.18, "fadeInFrames": 45, "fadeOutFrames": 60,
            "prompt": "TOPIC-APPROPRIATE music prompt matching era and mood, 30 seconds"},
  "branding": {"username": "@PhantomLegacies", "accentColor": "#C9A227", "bgColor": "#0d0d1a"},
  "outro": {"followText": "Subscribe — the past was never set in stone", "ctaText": "Drop your answer below 👇"},
  "instagram_caption": "Engaging 2-3 sentence caption with emoji...",
  "hashtags": ["#AlternateHistory", "#WhatIf", "#TopicSpecificTag1", "#TopicSpecificTag2", "#TopicSpecificTag3", "#HistoryShorts", "#DidYouKnow", "#MindBlown"],
  "cost_estimate": {"gemini_stack": 9.82, "openai_stack": 2.74, "hybrid_stack": 0.42}
}


def slugify(text):
    text = text.lower().strip()
    text = re.sub(r'[^a-z0-9]+', '-', text)
    return text[:45].strip('-')


def repair_json(raw):
    """Fix malformed Gemini JSON using json-repair library."""
    try:
        json.loads(raw)
        return raw
    except json.JSONDecodeError:
        repaired = _lib_repair_json(raw)
        return repaired


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--topic', required=True)
    parser.add_argument('--job-id', default='auto')
    parser.add_argument('--output-dir', default=None)
    parser.add_argument('--hook-style', choices=['detail', 'dramatic'], default=None,
                        help='Hook style being used (saved to script.json)')
    parser.add_argument('--hook-text', default=None,
                        help='Pre-generated hook text to use for scene 0 overlay')
    args = parser.parse_args()

    topic = args.topic
    timestamp = datetime.now().strftime('%Y%m%d-%H%M')
    job_id = args.job_id if args.job_id != 'auto' else f"{slugify(topic)}-{timestamp}"

    out_dir = args.output_dir or f'/root/remotion/public/jobs/{job_id}'
    os.makedirs(out_dir, exist_ok=True)

    print(f"[gen_script] Topic: {topic}", file=sys.stderr, flush=True)
    print(f"[gen_script] Job ID: {job_id}", file=sys.stderr, flush=True)
    if args.hook_style:
        print(f"[gen_script] Hook style: {args.hook_style}", file=sys.stderr, flush=True)
    if args.hook_text:
        print(f"[gen_script] Hook text: {args.hook_text[:80]}", file=sys.stderr, flush=True)

    # Build hook instruction if pre-generated hook was provided
    hook_instruction = ''
    if args.hook_text:
        hook_instruction = f'\nIMPORTANT: Use this exact text as the hook for scene 0 overlayText: "{args.hook_text}"'

    prompt = f"""Topic: {topic}
Job ID: {job_id}
{hook_instruction}
Generate a complete reel script following this exact JSON schema:
{json.dumps(SCHEMA, indent=2)}

REMEMBER: Voiceover must be 60-80 words max (NOT 100, NOT 150). Keep it SHORT. All scenes are video type (no image scenes). Total scene time ~34s.
CRITICAL: All overlay text must be UNIQUE to this topic. Never use generic phrases like "But what if history flipped?" or "History changed forever?"
Hook must use a specific detail/number/dramatic statement, not just the topic as a question.
End voiceover with a question or CTA that invites comments.
Fill in all fields with content for the topic above. Return ONLY valid JSON."""

    response = client.models.generate_content(
        model='gemini-2.5-flash',
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type='application/json',
            temperature=0.8,
            max_output_tokens=4096,
        ),
    )

    # Clean up response - Gemini sometimes returns slightly malformed JSON
    def clean_raw(text):
        text = text.strip()
        if text.startswith('```'):
            text = re.sub(r'^```(?:json)?\n?', '', text)
            text = re.sub(r'\n?```$', '', text)
        return text

    def try_parse(text):
        text = clean_raw(text)
        text = repair_json(text)
        parsed = json.loads(text)
        # Structural validation — incomplete scripts should trigger retry
        scenes = parsed.get("scenes", [])
        vo = parsed.get("voiceover", {}).get("script", "")
        if len(scenes) < 5:
            raise ValueError(f"Only {len(scenes)} scenes (need 6)")
        if len(vo.split()) < 20:
            raise ValueError(f"Voiceover too short: {len(vo.split())} words (need 60+)")
        # Validate short_title exists and is reasonable
        st = parsed.get("short_title", "")
        if not st or len(st) < 5:
            raise ValueError(f"Missing or too short short_title: '{st}'")
        if len(st) > 60:
            parsed["short_title"] = st[:57].rsplit(' ', 1)[0] + '...'
        return parsed

    script = None
    for attempt, temp in enumerate([0.8, 0.5, 0.2], 1):
        try:
            if attempt == 1:
                script = try_parse(response.text)
            else:
                print(f'[gen_script] JSON parse attempt {attempt} (temp={temp})...', file=sys.stderr, flush=True)
                extra = ""
                if attempt == 3:
                    extra = "\n\nCRITICAL: Return ONLY valid JSON. No trailing commas. Ensure all strings are properly closed."
                retry_resp = client.models.generate_content(
                    model='gemini-2.5-flash',
                    contents=prompt + extra,
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_PROMPT,
                        response_mime_type='application/json',
                        temperature=temp,
                        max_output_tokens=4096,
                    ),
                )
                script = try_parse(retry_resp.text)
            break
        except (json.JSONDecodeError, Exception) as e:
            print(f'[gen_script] Attempt {attempt} failed: {e}', file=sys.stderr, flush=True)
            if attempt == 3:
                print(json.dumps({"error": f"JSON parse failed after 3 attempts: {e}"}))
                sys.exit(1)

    script['job_id'] = job_id

    # Ensure short_title exists — generate from topic if Gemini skipped it
    if not script.get('short_title') or len(script.get('short_title', '')) < 5:
        # Extract a usable title from the topic
        raw_topic = topic
        # Remove "What if" prefix for punchier title
        for prefix in ['What if ', 'What If ', 'Imagine if ', 'Imagine a ']:
            if raw_topic.startswith(prefix):
                raw_topic = raw_topic[len(prefix):]
                break
        # Remove trailing question mark
        raw_topic = raw_topic.rstrip('?').strip()
        # Capitalize first letter
        if raw_topic:
            raw_topic = raw_topic[0].upper() + raw_topic[1:]
        # Truncate to 55 chars
        if len(raw_topic) > 55:
            raw_topic = raw_topic[:52].rsplit(' ', 1)[0] + '...'
        script['short_title'] = raw_topic
        print(f"[gen_script] AUTO-GENERATED short_title: {script['short_title']}", file=sys.stderr, flush=True)

    # Save hook_style metadata if provided
    if args.hook_style:
        script['hook_style'] = args.hook_style

    # Validate voiceover word count — with retry on overflow
    vo_script = script.get('voiceover', {}).get('script', '')
    word_count = len(vo_script.split())
    if word_count > 110:
        print(f"[gen_script] RETRY: voiceover is {word_count} words (max 110), regenerating...", file=sys.stderr, flush=True)
        retry_prompt = prompt + "\n\nCRITICAL RETRY: Your previous voiceover was " + str(word_count) + " words which EXCEEDS the 110 word maximum. You MUST keep the voiceover under 75 words this time. Cut AGGRESSIVELY. Use sentence fragments. Maximum 4 sentences total."
        retry_resp = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=retry_prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type='application/json',
                temperature=0.1,
                max_output_tokens=4096,
            ),
        )
        raw2 = retry_resp.text.strip()
        if raw2.startswith('```'):
            raw2 = re.sub(r'^```(?:json)?\n?', '', raw2)
            raw2 = re.sub(r'\n?```$', '', raw2)
        try:
            script = json.loads(raw2)
        except json.JSONDecodeError:
            print("[gen_script] ERROR: retry JSON parse failed, using original", file=sys.stderr, flush=True)
        else:
            script['job_id'] = job_id
            if args.hook_style:
                script['hook_style'] = args.hook_style
            vo_script = script.get('voiceover', {}).get('script', '')
            word_count = len(vo_script.split())
            print(f"[gen_script] Retry result: {word_count} words", file=sys.stderr, flush=True)
        if word_count > 100:
            # Always auto-truncate rather than hard fail (lesson #20)
            words = vo_script.split()
            truncated = ' '.join(words[:95])
            # Try to end at a sentence boundary
            for i in range(len(truncated) - 1, max(len(truncated) - 60, 0), -1):
                if truncated[i] in '.!?':
                    truncated = truncated[:i + 1]
                    break
            script['voiceover']['script'] = truncated
            old_count = word_count
            word_count = len(truncated.split())
            vo_script = truncated
            print(f"[gen_script] AUTO-TRUNCATED to {word_count} words (was {old_count})", file=sys.stderr, flush=True)
    if word_count > 100:
        print(f"[gen_script] WARNING: voiceover is {word_count} words (target 80-100)", file=sys.stderr, flush=True)

    # Validate total scene duration
    total_scene_seconds = sum(s.get('durationSeconds', 0) for s in script.get('scenes', []))
    total_with_outro = total_scene_seconds + 4
    if total_with_outro > 55:
        print(f"[gen_script] WARNING: scene total {total_scene_seconds}s + 4s outro = {total_with_outro}s (target <55s)", file=sys.stderr, flush=True)

    script_path = os.path.join(out_dir, 'script.json')
    with open(script_path, 'w') as f:
        json.dump(script, f, indent=2)

    print(f"[gen_script] Saved: {script_path} ({word_count} words, {total_scene_seconds}s scenes)", file=sys.stderr, flush=True)
    print(json.dumps({'status': 'ok', 'job_id': job_id, 'script_path': script_path,
                      'topic': script.get('topic'), 'scenes': len(script.get('scenes', [])),
                      'vo_words': word_count, 'scene_seconds': total_scene_seconds,
                      'hook_style': args.hook_style}))


if __name__ == '__main__':
    main()
