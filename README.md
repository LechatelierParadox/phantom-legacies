# Phantom Legacies

Automated short-form video pipeline that generates, renders, and publishes AI-powered reels to YouTube Shorts, Instagram Reels, Facebook Reels, and Twitter/X. Built for faceless content channels.

Currently running the [@PhantomLegaciesHQ](https://youtube.com/@PhantomLegaciesHQ) alternate-history channel — 3 reels/day, fully automated.

## Architecture

```
morning_topics.py          Generate 3 ranked topics (Wikipedia + Gemini)
        │
        ▼
auto_generate.py           Pick topic, orchestrate full pipeline
        │
        ▼
┌───────────────────────────────────────────────────┐
│  pipeline.py — Main Orchestrator                  │
│                                                   │
│  gen_script.py      → Script (6 scenes, VO, CTA) │
│  gen_tts.py         → Voiceover audio             │
│  gen_whisper.py     → Word-level captions         │
│  gen_stock_video.py → Pexels/Pixabay footage      │
│  gen_video.py       → AI video (Sora/Veo)         │
│  gen_music.py       → Background music            │
│  trigger_render.py  → Remotion API call           │
│                                                   │
│  upload_youtube.py  → YouTube Shorts              │
│  upload_instagram.py→ IG Reels + Carousels        │
│  upload_facebook.py → Facebook Reels              │
│  upload_twitter.py  → Twitter/X posts             │
└───────────────────────────────────────────────────┘
        │
        ▼
   Discord notification
```

## Quick Start

```bash
# 1. Clone
git clone https://github.com/LechatelierParadox/phantom-legacies.git
cd phantom-legacies

# 2. Configure
cp .env.example .env
# Edit .env with your API keys (see "API Keys" section below)

# 3. Install
chmod +x setup.sh && ./setup.sh

# 4. Start render server
cd renderer && docker compose up -d && cd ..

# 5. Generate a reel
source venv/bin/activate
python3 scripts/pipeline.py --topic "What if Rome never fell?"
```

## API Keys Required

| Service | Used For | Free Tier | Link |
|---------|----------|-----------|------|
| Google Gemini | Script generation | 1500 req/day | [aistudio.google.com](https://aistudio.google.com/apikey) |
| OpenAI | TTS, Sora video | Pay-as-you-go | [platform.openai.com](https://platform.openai.com/api-keys) |
| ElevenLabs | Background music | 10k chars/mo | [elevenlabs.io](https://elevenlabs.io) |
| YouTube Data API | Upload Shorts | Free (quota) | [console.cloud.google.com](https://console.cloud.google.com) |
| Meta Graph API | IG + FB posting | Free | [developers.facebook.com](https://developers.facebook.com) |
| Twitter/X API | Post tweets | Free (limited) | [developer.x.com](https://developer.x.com) |
| Cloudflare R2 | CDN for videos | 10GB free | [cloudflare.com](https://dash.cloudflare.com) |
| Pexels | Stock footage | Free | [pexels.com/api](https://www.pexels.com/api/) |

## Cron Schedule (Daily Autopilot)

```
0  3 * * *   cleanup_renders.sh          # Cleanup old renders
0  9 * * *   morning_topics.py           # Generate 3 topics → Discord
0 10 * * *   auto_generate.py --pick 1   # Reel #1 → All platforms
0 13 * * *   auto_generate.py --pick 2   # Reel #2 → YouTube only
0 18 * * *   auto_generate.py --pick 3   # Reel #3 → YouTube only
0 20 * * *   reply_comments.py           # Auto-reply YT comments
0 15 * * 3   post_poll.py                # Weekly YT poll (Wednesdays)
0  8 * * 0   check_insights.py           # Weekly analytics digest
```

All scripts are wrapped with `cron_wrapper.sh` which loads the venv and `.env`.

## Adapting to Your Topic

The pipeline is topic-agnostic. To run a different niche:

1. **Edit `gen_script.py`** — Change the `SYSTEM_PROMPT` to match your niche (cooking, science, finance, etc.)
2. **Edit `.env`** — Point to your own social media accounts
3. **Edit `morning_topics.py`** — Change the Wikipedia categories and topic generation prompt
4. **Edit `gen_caption.py`** — Update description templates and hashtags
5. **Brand assets** — Replace `brand-assets/` with your own profile pics and banners

The Remotion renderer (`GenericReel.jsx`) is fully parameterized — it takes scenes, captions, voiceover, and branding as input props. No code changes needed for different topics.

## Cost Estimate (Per Reel)

| Component | Cost |
|-----------|------|
| Gemini script generation | ~$0.001 |
| OpenAI TTS (onyx voice) | ~$0.03 |
| Pexels stock video | Free |
| ElevenLabs music (if not cached) | ~$0.05 |
| Remotion render (self-hosted) | Free |
| **Total per reel** | **~$0.08** |
| **Daily (3 reels)** | **~$0.24** |
| **Monthly** | **~$7** |

Optional: Sora AI video generation adds ~$0.40/reel but stock footage works great for most topics.

## Project Structure

```
phantom-legacies/
├── scripts/           # 38 Python scripts (pipeline, generation, uploads)
├── renderer/          # Remotion video renderer (Docker)
│   ├── server.js      # Express API (port 3001)
│   ├── Dockerfile
│   └── src/compositions/GenericReel.jsx
├── brand-assets/      # Profile pics, banners
├── docs/              # Operations runbook
├── .env.example       # All required env vars
├── requirements.txt   # Python dependencies
└── setup.sh           # One-command setup
```

## License

MIT
