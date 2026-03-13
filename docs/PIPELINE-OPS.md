# Phantom Legacies Pipeline — Operations Guide

> Reference for Sagira to understand, monitor, troubleshoot, and operate the full content pipeline.

---

## Architecture Overview

```
morning_topics.py (6:00 UTC)
  → /tmp/phantom-topics-YYYY-MM-DD.json
  → Discord #phantom-planning

auto_generate.py (7:00 / 9:00 / 11:00 UTC — picks 1/2/3)
  → pipeline.py --topic "..." --provider hybrid
      → gen_script.py      (Gemini 2.5 Flash → 6-scene script)
      → gen_tts.py          (OpenAI TTS, voice: onyx)
      → gen_whisper.py      (word-level timestamps)
      → gen_stock_video.py  (Pexels/Pixabay → ffmpeg resize)
      → gen_video.py        (Sora 2 / Veo 3.1, fallback: stock)
      → gen_music.py        (ElevenLabs or pre-gen library)
      → trigger_render.py   (Remotion API → poll completion)
      → upload_youtube.py   (YouTube Shorts via OAuth)
      → upload_instagram.py (IG Reel via Graph API)
      → Notion update + Discord #phantom-renders notification

Engagement (daily):
  reply_comments.py   (20:00 UTC — auto-reply YT comments via GPT-4)
  post_comment.py     (pinned comment on new videos)
  daily_engagement.py (cross-platform metrics)

Weekly:
  post_poll.py        (Wed 15:00 UTC — YT community poll)
  check_insights.py   (Sun 18:00 UTC — analytics → Discord)

Maintenance:
  cleanup_renders.sh  (daily 3:00 UTC — delete renders >14 days)
  manage_playlists.py (daily 13:00 UTC — organize by theme)
  refresh_ig_cron.py  (monthly — IG token refresh)
```

---

## Cron Schedule

| Time (UTC) | Script | Purpose |
|---|---|---|
| 03:00 | `cleanup_renders.sh` | Delete old renders/jobs/R2 objects >14 days |
| 06:00 | `morning_topics.py` | Generate 3 ranked topics → Discord + cache |
| 07:00 | `auto_generate.py --pick 1` | Produce reel #1 (top topic) |
| 09:00 | `auto_generate.py --pick 2` | Produce reel #2 (second topic) |
| 11:00 | `auto_generate.py --pick 3` | Produce reel #3 (third topic) |
| 13:00 | `manage_playlists.py` | Organize YT videos into themed playlists |
| 15:00 Wed | `post_poll.py` | Post YT community poll |
| 18:00 Sun | `check_insights.py` | Weekly analytics digest → Discord |
| 20:00 | `reply_comments.py` | Auto-reply to YT comments |
| Monthly | `refresh_ig_cron.py` | Refresh IG long-lived token |

All crons use `cron_wrapper.sh` which activates the venv and loads `.env`.

---

## Content Calendar

| Day | Theme | Example Topics |
|---|---|---|
| Monday | Military History | Battles, wars, military tech |
| Tuesday | Science & Discovery | Inventions, scientific breakthroughs |
| Wednesday | Empires & Civilizations | Rise/fall of empires |
| Thursday | Culture & Society | Art, religion, social movements |
| Friday | Wildcard | Any compelling topic |
| Saturday | Technology & Innovation | Engineering, industrial revolution |
| Sunday | Revolution & Change | Political upheaval, revolutions |

### A/B Hook Testing
- **Even days**: Detail hook style (specific facts, numbers, dates)
- **Odd days**: Dramatic hook style (emotional, tension-building)
- Results tracked in Notion for performance comparison.

---

## Script Reference

### Content Generation

| Script | Input | Output | API |
|---|---|---|---|
| `gen_script.py` | Topic + hook style | 6-scene JSON script | Gemini 2.5 Flash |
| `gen_tts.py` | Script text | MP3 narration | OpenAI TTS (onyx) / Gemini TTS |
| `gen_whisper.py` | MP3 audio | Word-level timestamps JSON | OpenAI Whisper |
| `gen_stock_video.py` | Scene descriptions | MP4 clips (1080x1920) | Pexels / Pixabay |
| `gen_video.py` | Scene descriptions | AI-generated MP4 clips | Sora 2 / Veo 3.1 |
| `gen_image.py` | Scene descriptions | Scene images | Gemini / DALL-E 3 |
| `gen_music.py` | Theme/mood | 30s background track | ElevenLabs Sound Gen |
| `gen_music_library.py` | --generate / --pick | Pre-gen 25 tracks or pick random | ElevenLabs |
| `gen_caption.py` | Script content | IG/TikTok caption + hashtags | Gemini |
| `gen_thumbnail.py` | Script + topic | YouTube thumbnail | Gemini + Pillow |
| `gen_carousel.py` | Script content | 7 IG carousel slides (1080x1350) | Gemini |
| `gen_trailer.py` | Channel config | Channel trailer | Orchestrator |

### Rendering & Upload

| Script | Purpose | Target |
|---|---|---|
| `trigger_render.py` | Submit to Remotion API, poll completion | Remotion renderer container |
| `manual_render.py` | Re-render from existing job assets | Remotion renderer container |
| `upload_youtube.py` | Upload YouTube Short | YouTube Data API v3 |
| `upload_instagram.py` | Upload IG Reel | Instagram Graph API |
| `upload_tiktok.py` | Upload to TikTok | TikTok Content Publishing API |
| `upload_twitter.py` | Post to X/Twitter | Twitter OAuth 1.0a |
| `upload_facebook.py` | Post to Facebook | Facebook Graph API v21.0 |
| `upload_to_r2.py` | Archive to Cloudflare R2 | boto3 / S3-compatible |

### Analytics & Engagement

| Script | Purpose | Schedule |
|---|---|---|
| `reply_comments.py` | GPT-4 generated replies to YT comments | Daily 20:00 |
| `post_poll.py` | YT community poll | Wed 15:00 |
| `post_comment.py` | Pinned comment on new videos | After upload |
| `check_insights.py` | Weekly YT/IG analytics → Gemini analysis → Discord | Sun 18:00 |
| `evergreen_detect.py` | Top performer detection (saves x5, likes x3, views x1) | In analytics |
| `daily_engagement.py` | Cross-platform metrics aggregator | Daily |

---

## File Paths

```
/root/.openclaw/workspace/skills/phantom-legacies/
  SKILL.md              # Agent skill definition
  PIPELINE-OPS.md       # This file
  pipeline.py           # Main orchestrator
  auto_generate.py      # Cron-triggered pipeline runner
  morning_topics.py     # Topic generation
  cron_wrapper.sh       # Cron job wrapper (venv + .env)
  gen_*.py              # Content generation scripts
  upload_*.py           # Platform upload scripts
  trigger_render.py     # Remotion render submission
  manual_render.py      # Re-render from existing assets
  reply_comments.py     # YT comment auto-reply
  post_poll.py          # YT community polls
  post_comment.py       # Pinned comments
  check_insights.py     # Weekly analytics
  evergreen_detect.py   # Top performer detection
  daily_engagement.py   # Cross-platform metrics
  cleanup_renders.sh    # Old render cleanup
  cleanup_r2.py         # R2 object cleanup
  manage_playlists.py   # YT playlist management
  refresh_ig_cron.py    # IG token refresh (monthly)
  refresh_ig_token.py   # IG token exchange (has bug)
  music_library/        # Pre-generated background tracks
  .env                  # API keys and secrets (NEVER expose)

/renders/               # Remotion render output
  jobs/                 # Per-job directories
    <job-id>/
      input-props.json  # Render input
      out.mp4           # Final rendered video

/tmp/phantom-topics-YYYY-MM-DD.json  # Daily topic cache
```

---

## Job Directory Structure

Each pipeline run creates a job directory:

```
/renders/jobs/<uuid>/
  input-props.json      # Remotion composition props
  script.json           # 6-scene script
  narration.mp3         # TTS audio
  timestamps.json       # Whisper word-level timestamps
  scene_1.mp4 ... scene_6.mp4  # Video clips (stock or AI)
  music.mp3             # Background music
  thumbnail.png         # YouTube thumbnail
  caption.txt           # IG/TikTok caption
  out.mp4               # Final rendered video
```

---

## Cost Reference

| Component | Cost | Provider |
|---|---|---|
| Script generation | ~$0.01 | Gemini 2.5 Flash |
| TTS narration | ~$0.03 | OpenAI TTS |
| Whisper transcription | ~$0.01 | OpenAI Whisper |
| Stock video | Free | Pexels/Pixabay |
| AI video (when used) | ~$0.30 | Sora 2 / Veo 3.1 |
| Music generation | ~$0.05 | ElevenLabs |
| Rendering | Free (self-hosted) | Remotion on VPS |
| **Total per reel (hybrid)** | **~$0.40** | |
| **Daily (3 reels)** | **~$1.20** | |
| **Monthly estimate** | **~$36** | |

---

## Troubleshooting Playbook

### Pipeline fails mid-run
```bash
# Check the latest job directory
ls -lt /renders/jobs/ | head -5

# Check what stage it reached
ls /renders/jobs/<latest-uuid>/

# Re-run from that topic
cd /root/.openclaw/workspace/skills/phantom-legacies
source venv/bin/activate && source .env
python pipeline.py --topic "the topic" --provider hybrid
```

### Render fails
```bash
# Check Remotion renderer container
docker logs remotion-renderer --tail 50

# Check render input
cat /renders/jobs/<job-id>/input-props.json | head -20

# Re-render from existing assets
python manual_render.py --job-id <job-id>
```

### Upload fails
```bash
# YouTube — check OAuth token
python -c "from upload_youtube import *; print('OK')"

# Instagram — check token expiry
grep INSTAGRAM_ACCESS_TOKEN .env | head -c 20
python refresh_ig_token.py  # Refresh if expired

# TikTok — check token
grep TIKTOK .env
```

### No topics generated
```bash
# Check topic cache
cat /tmp/phantom-topics-$(date +%Y-%m-%d).json

# Regenerate topics manually
python morning_topics.py

# Check Gemini API
curl -s "https://generativelanguage.googleapis.com/v1beta/models" \
  -H "x-goog-api-key: $GEMINI_API_KEY" | head -5
```

### AI video blocked by moderation
- Sora/Veo may reject historical violence topics
- Pipeline automatically falls back to stock video
- Check logs for "moderation" or "content_policy" errors
- Override with `--skip-ai-video` flag

### Disk space issues
```bash
# Check disk usage
df -h /renders
du -sh /renders/jobs/* | sort -rh | head -10

# Run cleanup manually
bash cleanup_renders.sh

# Check R2 cleanup
python cleanup_r2.py --dry-run
```

### Comment reply issues
```bash
# Check YouTube API quota
# Daily quota resets at midnight Pacific
docker logs openclaw-openclaw-gateway-1 2>&1 | grep -i "quota"

# Test comment fetch
python reply_comments.py --dry-run
```

---

## Known Issues

1. **`refresh_ig_token.py`**: Bug — `ENV_FILE` variable referenced before assignment. Use `refresh_ig_cron.py` instead for token refresh.
2. **Twitter tokens expired**: `daily_engagement.py` Twitter metrics collection failing. Need to regenerate Twitter API tokens.
3. **Sora content moderation**: Some historical violence topics (battles, wars) get blocked. Pipeline falls back to stock video automatically.

---

## Environment Variables

The `.env` file contains credentials for all services. Key variables (DO NOT expose values):

```
# AI APIs
GEMINI_API_KEY          # Google Gemini
OPENAI_API_KEY          # OpenAI (TTS, Whisper, GPT-4)
ELEVENLABS_API_KEY      # ElevenLabs (music gen)
SORA_API_KEY            # OpenAI Sora
VEO_API_KEY             # Google Veo

# Video/Image APIs
PEXELS_API_KEY          # Stock video
PIXABAY_API_KEY         # Stock video (backup)

# Upload Platforms
YOUTUBE_CLIENT_ID       # YouTube OAuth
YOUTUBE_CLIENT_SECRET
YOUTUBE_REFRESH_TOKEN
INSTAGRAM_ACCESS_TOKEN  # IG Graph API (long-lived)
INSTAGRAM_USER_ID
TIKTOK_ACCESS_TOKEN     # TikTok Content Publishing
TWITTER_*               # Twitter OAuth 1.0a (4 keys)
FACEBOOK_*              # Facebook Graph API

# Infrastructure
REMOTION_API_URL        # Remotion renderer endpoint
R2_*                    # Cloudflare R2 credentials
NOTION_*                # Notion integration
DISCORD_WEBHOOK_*       # Discord channel webhooks
```

---

## Health Check Commands

```bash
# Full pipeline status
docker ps --format "table {{.Names}}\t{{.Status}}" | grep -E "openclaw|remotion|phantom"

# Check today's output
ls -la /renders/jobs/$(ls -t /renders/jobs/ | head -1)/

# Check topic cache
cat /tmp/phantom-topics-$(date +%Y-%m-%d).json 2>/dev/null || echo "No topics today"

# Check cron logs
grep phantom /var/log/syslog | tail -20

# Check render queue
curl -s http://localhost:8000/api/renders 2>/dev/null | python3 -m json.tool | head -20

# Disk usage
du -sh /renders/jobs/ /renders/out/ 2>/dev/null

# Recent uploads (check Discord for notifications)
docker logs openclaw-openclaw-gateway-1 --since 24h 2>&1 | grep -i "upload\|published"
```
