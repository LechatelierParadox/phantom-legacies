#!/usr/bin/env python3
"""gen_tts.py — Generate voiceover from script.json via OpenAI or Gemini TTS
Usage: python3 gen_tts.py --job-dir public/jobs/<id> [--provider openai|gemini]
"""
import os, sys, json, argparse
from pathlib import Path

OPENAI_KEY = os.environ.get('OPENAI_API_KEY')
GEMINI_KEY = os.environ.get('GEMINI_API_KEY')
VOICE_ID = os.environ.get('PHANTOM_VOICE_ID', 'onyx')
OPENAI_VOICES = ['alloy', 'echo', 'fable', 'onyx', 'nova', 'shimmer', 'ash', 'coral', 'sage']
GEMINI_VOICES = ['Aoede', 'Charon', 'Fenrir', 'Kore', 'Puck']


def gen_openai(text, out_path):
    from openai import OpenAI
    client = OpenAI(api_key=OPENAI_KEY)
    voice = VOICE_ID if VOICE_ID in OPENAI_VOICES else 'onyx'
    print(f"[gen_tts] OpenAI TTS voice={voice} chars={len(text)}", file=sys.stderr, flush=True)
    response = client.audio.speech.create(
        model='gpt-4o-mini-tts', voice=voice, input=text, response_format='wav'
    )
    with open(out_path, 'wb') as f:
        f.write(response.content)


def gen_gemini(text, out_path):
    from google import genai
    from google.genai import types
    gclient = genai.Client(api_key=GEMINI_KEY)
    voice = VOICE_ID if VOICE_ID in GEMINI_VOICES else 'Charon'
    print(f"[gen_tts] Gemini TTS voice={voice} chars={len(text)}", file=sys.stderr, flush=True)
    response = gclient.models.generate_content(
        model='gemini-2.5-flash-preview-tts',
        contents=text,
        config=types.GenerateContentConfig(
            response_modalities=['AUDIO'],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
                )
            ),
        ),
    )
    audio_data = response.candidates[0].content.parts[0].inline_data.data
    # Gemini returns raw PCM (24kHz, 16-bit, mono) — wrap in WAV container
    import wave
    with wave.open(out_path, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(24000)
        wf.writeframes(audio_data)
    print(f"[gen_tts] Wrapped raw PCM in WAV header ({len(audio_data)} bytes)", file=sys.stderr, flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--job-dir', required=True)
    parser.add_argument('--provider', default='openai', choices=['openai', 'gemini'])
    args = parser.parse_args()

    job_dir = Path(args.job_dir)
    with open(job_dir / 'script.json') as f:
        script = json.load(f)

    vo_text = script.get('voiceover', {}).get('script', '')
    if not vo_text:
        print(json.dumps({'error': 'No voiceover.script in script.json'}))
        sys.exit(1)

    out_path = str(job_dir / 'voiceover.wav')

    if args.provider == 'openai':
        if not OPENAI_KEY:
            print(json.dumps({'error': 'OPENAI_API_KEY not set'}))
            sys.exit(1)
        gen_openai(vo_text, out_path)
    else:
        if not GEMINI_KEY:
            print(json.dumps({'error': 'GEMINI_API_KEY not set'}))
            sys.exit(1)
        gen_gemini(vo_text, out_path)

    script.setdefault('voiceover', {})['file'] = 'voiceover.wav'
    with open(job_dir / 'script.json', 'w') as f:
        json.dump(script, f, indent=2)

    size_kb = os.path.getsize(out_path) // 1024
    print(f"[gen_tts] Saved {out_path} ({size_kb}KB)", file=sys.stderr, flush=True)
    print(json.dumps({'status': 'ok', 'file': 'voiceover.wav', 'size_kb': size_kb, 'provider': args.provider}))


if __name__ == '__main__':
    main()
