import React from 'react';
import {
  AbsoluteFill,
  Audio,
  Img,
  Sequence,
  Video,
  interpolate,
  useCurrentFrame,
  useVideoConfig,
  staticFile,
} from 'remotion';

const FPS = 30;

// ─── Style Variants ────────────────────────────────────────────────────────────
const STYLE_VARIANTS = {
  classic: { accent: '#C9A227', bg: '#0d0d1a', highlightColor: '#C9A227', overlayDarkness: 0.45 },
  crimson: { accent: '#D4382C', bg: '#1a0a0a', highlightColor: '#FF4444', overlayDarkness: 0.5 },
  frost: { accent: '#4A9BD9', bg: '#0a0a1a', highlightColor: '#66BBFF', overlayDarkness: 0.4 },
  ember: { accent: '#E8731A', bg: '#1a0d0a', highlightColor: '#FF9933', overlayDarkness: 0.45 },
};

// ─── Karaoke Caption Component ─────────────────────────────────────────────────
// words: [{word, startMs, endMs}, ...] — absolute ms from start of composition
const KaraokeCaptions = ({ words = [], highlightColor = '#C9A227' }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const currentMs = (frame / fps) * 1000;

  if (!words || words.length === 0) return null;

  const WORDS_PER_LINE = 4;
  const lines = [];
  for (let i = 0; i < words.length; i += WORDS_PER_LINE) {
    lines.push(words.slice(i, i + WORDS_PER_LINE));
  }

  const activeLineIdx = lines.findIndex((line) => {
    const first = line[0];
    const last = line[line.length - 1];
    return currentMs >= first.startMs && currentMs <= last.endMs + 400;
  });

  if (activeLineIdx === -1) return null;
  const activeLine = lines[activeLineIdx];

  return (
    <div
      style={{
        position: 'absolute',
        bottom: 200,
        left: 30,
        right: 30,
        display: 'flex',
        justifyContent: 'center',
      }}
    >
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'center',
          alignItems: 'center',
          gap: '4px 10px',
          background: 'rgba(0,0,0,0.55)',
          padding: '12px 20px',
          borderRadius: 14,
        }}
      >
        {activeLine.map((w, i) => {
          const isActive = currentMs >= w.startMs && currentMs <= w.endMs;
          return (
            <span
              key={i}
              style={{
                color: isActive ? highlightColor : '#ffffff',
                fontSize: 56,
                fontWeight: 900,
                fontFamily: '"Arial Black", Arial, sans-serif',
                textShadow: isActive
                  ? `0 0 20px ${highlightColor}88, 0 2px 8px rgba(0,0,0,0.9)`
                  : '0 2px 8px rgba(0,0,0,0.9)',
                WebkitTextStroke: '1px rgba(0,0,0,0.4)',
                lineHeight: 1.2,
                display: 'inline-block',
                textTransform: 'uppercase',
                transform: isActive ? 'scale(1.15)' : 'scale(1)',
                transition: 'transform 0.1s ease-out',
              }}
            >
              {w.word}
            </span>
          );
        })}
      </div>
    </div>
  );
};

// ─── Dark Overlay ──────────────────────────────────────────────────────────────
const DarkOverlay = ({ darkness = 0.45 }) => (
  <AbsoluteFill style={{ backgroundColor: `rgba(0,0,0,${darkness})` }} />
);

// ─── Pattern Interrupt (flash at ~3s to prevent scroll) ────────────────────
const PatternInterrupt = ({ triggerFrame = 15 }) => {
  const frame = useCurrentFrame();
  // Flash: quick white overlay that peaks and fades within 8 frames
  const relFrame = frame - triggerFrame;
  if (relFrame < 0 || relFrame > 8) return null;
  const opacity = interpolate(relFrame, [0, 3, 8], [0, 0.35, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  return (
    <AbsoluteFill
      style={{
        backgroundColor: '#ffffff',
        opacity,
        pointerEvents: 'none',
      }}
    />
  );
};

// ─── Hook Text (scene 0) ───────────────────────────────────────────────────────
const HookText = ({ text, fontSize = 72, accentColor = '#C9A227' }) => {
  const frame = useCurrentFrame();
  // Instant appear with punch-in scale (catches eye immediately)
  const scale = interpolate(frame, [0, 6, 12], [1.3, 0.95, 1.0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const opacity = interpolate(frame, [0, 3], [0.8, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill
      style={{
        justifyContent: 'center',
        alignItems: 'center',
        padding: '0 50px',
        opacity,
      }}
    >
      <div
        style={{
          color: '#ffffff',
          fontSize,
          fontWeight: 900,
          fontFamily: '"Arial Black", Arial, sans-serif',
          textAlign: 'center',
          lineHeight: 1.15,
          textShadow: `0 0 60px ${accentColor}aa, 0 0 120px ${accentColor}44, 0 4px 20px rgba(0,0,0,0.95)`,
          WebkitTextStroke: '2px rgba(0,0,0,0.6)',
          transform: `scale(${scale})`,
        }}
      >
        {text}
      </div>
    </AbsoluteFill>
  );
};

// ─── Scene Overlay Text ────────────────────────────────────────────────────────
const SceneOverlayText = ({ text, position = 'bottom' }) => {
  if (!text) return null;
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [0, 15], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const posStyle =
    position === 'top'
      ? { top: 120 }
      : position === 'center'
      ? { top: '45%', transform: 'translateY(-50%)' }
      : { bottom: 260 };

  return (
    <div
      style={{
        position: 'absolute',
        left: 40,
        right: 40,
        display: 'flex',
        justifyContent: 'center',
        opacity,
        ...posStyle,
      }}
    >
      <div
        style={{
          color: '#ffffff',
          fontSize: 44,
          fontWeight: 800,
          fontFamily: '"Arial Black", Arial, sans-serif',
          textAlign: 'center',
          lineHeight: 1.3,
          textShadow: '0 3px 12px rgba(0,0,0,0.9)',
          background: 'rgba(0,0,0,0.5)',
          padding: '16px 24px',
          borderRadius: 12,
        }}
      >
        {text}
      </div>
    </div>
  );
};

// ─── Branding Bar ──────────────────────────────────────────────────────────────
const BrandingBar = ({ username, accentColor, bgColor }) => (
  <div
    style={{
      position: 'absolute',
      bottom: 0,
      left: 0,
      right: 0,
      height: 160,
      background: `linear-gradient(to top, ${bgColor}f0 50%, transparent)`,
      display: 'flex',
      alignItems: 'flex-end',
      justifyContent: 'center',
      paddingBottom: 52,
    }}
  >
    <span
      style={{
        color: accentColor,
        fontSize: 38,
        fontWeight: 900,
        fontFamily: '"Arial Black", Arial, sans-serif',
        letterSpacing: '0.05em',
        textShadow: '0 2px 8px rgba(0,0,0,0.8)',
      }}
    >
      {username}
    </span>
  </div>
);

// ─── Outro Scene ───────────────────────────────────────────────────────────────
const OutroScene = ({ bgColor, accentColor, username, followText, ctaText, watchNext }) => {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [0, 20], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill
      style={{
        backgroundColor: bgColor,
        justifyContent: 'center',
        alignItems: 'center',
        flexDirection: 'column',
        gap: 32,
        opacity,
      }}
    >
      <div
        style={{
          color: accentColor,
          fontSize: 52,
          fontWeight: 900,
          fontFamily: '"Arial Black", Arial, sans-serif',
          letterSpacing: '0.08em',
        }}
      >
        {username}
      </div>
      <div
        style={{
          width: 120,
          height: 3,
          backgroundColor: accentColor,
          opacity: 0.6,
        }}
      />
      <div
        style={{
          color: '#ffffff',
          fontSize: 38,
          fontWeight: 700,
          fontFamily: 'Arial, sans-serif',
          textAlign: 'center',
          lineHeight: 1.4,
          padding: '0 80px',
        }}
      >
        {followText}
      </div>
      <div
        style={{
          color: '#ffffff',
          fontSize: 40,
          fontWeight: 800,
          fontFamily: 'Arial, sans-serif',
          textAlign: 'center',
          padding: '0 80px',
        }}
      >
        {ctaText}
      </div>
      {watchNext ? (
        <div
          style={{
            color: '#ffffffcc',
            fontSize: 28,
            fontWeight: 600,
            fontFamily: 'Arial, sans-serif',
            textAlign: 'center',
            padding: '0 80px',
            opacity: interpolate(frame, [15, 35], [0, 1], {
              extrapolateLeft: 'clamp',
              extrapolateRight: 'clamp',
            }),
          }}
        >
          {'\u25b6'} Watch next: {watchNext}
        </div>
      ) : null}
    </AbsoluteFill>
  );
};

// ─── Scene Background ──────────────────────────────────────────────────────────
const SceneBackground = ({ scene, jobId, bgColor }) => {
  const { type, src, overlayDarkness = 0.4 } = scene;
  const baseDir = `jobs/${jobId}/`;

  if (type === 'video' && src) {
    return (
      <AbsoluteFill>
        <Video
          src={staticFile(`${baseDir}${src}`)}
          style={{ width: '100%', height: '100%', objectFit: 'cover' }}
        />
        <DarkOverlay darkness={overlayDarkness} />
      </AbsoluteFill>
    );
  }

  if (type === 'image' && src) {
    return (
      <AbsoluteFill>
        <Img
          src={staticFile(`${baseDir}${src}`)}
          style={{ width: '100%', height: '100%', objectFit: 'cover' }}
        />
        <DarkOverlay darkness={overlayDarkness} />
      </AbsoluteFill>
    );
  }

  return <AbsoluteFill style={{ backgroundColor: bgColor || '#0d0d1a' }} />;
};

// ─── Subscribe CTA Pill (appears before outro to boost sub conversion) ──────
const SubscribePill = ({ accentColor = '#C9A227' }) => {
  const frame = useCurrentFrame();
  const slideUp = interpolate(frame, [0, 10], [40, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const opacity = interpolate(frame, [0, 8], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill
      style={{
        justifyContent: 'flex-end',
        alignItems: 'center',
        paddingBottom: 180,
        opacity,
      }}
    >
      <div
        style={{
          backgroundColor: 'rgba(0,0,0,0.75)',
          border: `2px solid ${accentColor}`,
          borderRadius: 30,
          padding: '12px 28px',
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          transform: `translateY(${slideUp}px)`,
        }}
      >
        <div
          style={{
            width: 0,
            height: 0,
            borderLeft: '10px solid #ff0000',
            borderTop: '6px solid transparent',
            borderBottom: '6px solid transparent',
          }}
        />
        <span
          style={{
            color: '#ffffff',
            fontSize: 26,
            fontWeight: 800,
            fontFamily: '"Arial Black", Arial, sans-serif',
            letterSpacing: '0.05em',
          }}
        >
          SUBSCRIBE
        </span>
      </div>
    </AbsoluteFill>
  );
};

// ─── Mid-Video Subscribe Flash (pattern interrupt at ~15s) ─────────────────
const MidSubscribeFlash = ({ accentColor = '#C9A227' }) => {
  const frame = useCurrentFrame();
  // Quick 1-second flash: fade in, hold, fade out
  const opacity = interpolate(frame, [0, 6, 18, 24], [0, 0.95, 0.95, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const scale = interpolate(frame, [0, 6, 18, 24], [0.8, 1.05, 1.0, 0.9], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill
      style={{
        justifyContent: 'center',
        alignItems: 'center',
        opacity,
        pointerEvents: 'none',
      }}
    >
      <div
        style={{
          backgroundColor: 'rgba(0,0,0,0.7)',
          border: `2px solid ${accentColor}`,
          borderRadius: 16,
          padding: '14px 36px',
          transform: `scale(${scale})`,
          display: 'flex',
          alignItems: 'center',
          gap: 12,
        }}
      >
        <span
          style={{
            color: '#FF0000',
            fontSize: 36,
            lineHeight: 1,
          }}
        >
          {/* YouTube play button icon */}
          ▶
        </span>
        <span
          style={{
            color: '#ffffff',
            fontSize: 32,
            fontWeight: 900,
            fontFamily: '"Arial Black", Arial, sans-serif',
            letterSpacing: '0.1em',
            textTransform: 'uppercase',
          }}
        >
          SUBSCRIBE
        </span>
      </div>
    </AbsoluteFill>
  );
};

// ─── Ken Burns Zoom (slow zoom on scene 0 to create motion) ────────────────
const KenBurnsWrap = ({ children, durationFrames }) => {
  const frame = useCurrentFrame();
  const scale = interpolate(frame, [0, durationFrames], [1.0, 1.15], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  return (
    <AbsoluteFill style={{ transform: \`scale(\${scale})\`, transformOrigin: 'center center' }}>
      {children}
    </AbsoluteFill>
  );
};

// ─── Main Composition ──────────────────────────────────────────────────────────
export const GenericReel = ({
  jobId = 'test',
  scenes = [],
  captions = {},
  voiceover = {},
  music = {},
  branding = {},
  hook = {},
  outro = {},
  variant = 'classic',
}) => {
  const v = STYLE_VARIANTS[variant] || STYLE_VARIANTS.classic;
  const { username = '@PhantomLegacies', accentColor = v.accent, bgColor = v.bg } = branding;
  const {
    words = [],
    highlightColor = v.highlightColor,
    startAtScene = 1,
  } = captions;
  const {
    file: voFile = null,
    startAtScene: voStart = 1,
    volume: voVolume = 0.92,
  } = voiceover;
  const {
    file: musicFile = null,
    volume: musicVolume = 0.18,
    fadeInFrames = 45,
    fadeOutFrames = 60,
  } = music;
  const { followText = 'Subscribe — the past was never set in stone', ctaText = 'Comment your answer below \ud83d\udc47', watchNext = '' } = outro;

  // Build scene timings
  let cumFrames = 0;
  const sceneTimings = scenes.map((scene) => {
    const startFrame = cumFrames;
    const durationFrames = Math.round((scene.durationSeconds || 5) * FPS);
    cumFrames += durationFrames;
    return { ...scene, overlayDarkness: scene.overlayDarkness ?? v.overlayDarkness, startFrame, durationFrames };
  });

  // Ensure scenes cover voiceover — extend last scene if needed
  const lastWordEndMs = words.length > 0 ? words[words.length - 1].endMs : 0;
  const voStartScene = captions.startAtScene ?? voiceover.startAtScene ?? 0;
  const voStartFrames = sceneTimings[voStartScene] ? sceneTimings[voStartScene].startFrame : 0;
  const voEndFrame = voStartFrames + Math.round((lastWordEndMs / 1000) * FPS) + (2 * FPS);
  if (voEndFrame > cumFrames && sceneTimings.length > 0) {
    const last = sceneTimings[sceneTimings.length - 1];
    const extension = voEndFrame - cumFrames;
    last.durationFrames += extension;
    cumFrames = voEndFrame;
  }

  // Add outro
  const outroStart = cumFrames;
  const outroDuration = 3 * FPS;
  const totalFrames = outroStart + outroDuration;

  // Voiceover starts at the beginning of the specified scene
  const voiceoverStartFrame =
    sceneTimings[voStart] ? sceneTimings[voStart].startFrame : (sceneTimings[0]?.startFrame ?? 0);
  const captionsOffsetMs = (voiceoverStartFrame / FPS) * 1000;

  // Offset caption words so they are absolute from frame 0
  const absoluteWords = words.map((w) => ({
    word: w.word,
    startMs: (w.startMs !== undefined ? w.startMs : w.start * 1000) + captionsOffsetMs,
    endMs: (w.endMs !== undefined ? w.endMs : w.end * 1000) + captionsOffsetMs,
  }));

  return (
    <AbsoluteFill style={{ backgroundColor: bgColor, overflow: 'hidden' }}>
      {/* ── Content scenes ── */}
      {sceneTimings.map((scene, idx) => (
        <Sequence key={idx} from={scene.startFrame} durationInFrames={scene.durationFrames}>
          {/* Background: video, image, or solid — scene 0 gets Ken Burns zoom */}
          {idx === 0 ? (
            <KenBurnsWrap durationFrames={scene.durationFrames}>
              <SceneBackground scene={scene} jobId={jobId} bgColor={bgColor} />
            </KenBurnsWrap>
          ) : (
            <SceneBackground scene={scene} jobId={jobId} bgColor={bgColor} />
          )}

          {/* Hook text on scene 0 — reduced overlay for visual impact */}
          {idx === 0 && (
            <AbsoluteFill style={{ backgroundColor: 'rgba(0,0,0,0.15)' }} />
          )}
          {idx === 0 && hook.text && (
            <HookText text={hook.text} fontSize={hook.fontSize || 72} accentColor={accentColor} />
          )}

          {/* Overlay text on other scenes */}
          {idx > 0 && scene.overlayText && (
            <SceneOverlayText text={scene.overlayText} position={scene.textPosition || 'bottom'} />
          )}

          {/* Branding on all scenes */}
          <BrandingBar username={username} accentColor={accentColor} bgColor={bgColor} />
        </Sequence>
      ))}

      {/* ── Pattern interrupt at 3s ── */}
      <PatternInterrupt triggerFrame={15} />

      {/* ── Mid-video subscribe flash at ~15s (1 second duration) ── */}
      <Sequence from={15 * FPS} durationInFrames={Math.round(0.8 * FPS)}>
        <MidSubscribeFlash accentColor={accentColor} />
      </Sequence>

      {/* ── Subscribe CTA — last 2s before outro ── */}
      <Sequence from={outroStart - 2 * FPS} durationInFrames={2 * FPS}>
        <SubscribePill accentColor={accentColor} />
      </Sequence>

      {/* ── Outro ── */}
      <Sequence from={outroStart} durationInFrames={outroDuration}>
        <OutroScene
          bgColor={bgColor}
          accentColor={accentColor}
          username={username}
          followText={followText}
          ctaText={ctaText}
          watchNext={watchNext}
        />
      </Sequence>

      {/* ── Karaoke captions (global layer, above everything) ── */}
      {absoluteWords.length > 0 && (
        <KaraokeCaptions words={absoluteWords} highlightColor={highlightColor} />
      )}

      {/* ── Voiceover audio ── */}
      {voFile && (
        <Sequence from={voiceoverStartFrame}>
          <Audio
            src={staticFile(`jobs/${jobId}/${voFile}`)}
            volume={voVolume}
          />
        </Sequence>
      )}

      {/* ── Background music ── */}
      {musicFile && (
        <Audio
          src={staticFile(`jobs/${jobId}/${musicFile}`)}
          volume={(frame) => {
            const fi = interpolate(frame, [0, fadeInFrames], [0, musicVolume], {
              extrapolateLeft: 'clamp',
              extrapolateRight: 'clamp',
            });
            const fo = interpolate(
              frame,
              [totalFrames - fadeOutFrames, totalFrames],
              [musicVolume, 0],
              { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }
            );
            return Math.min(fi, fo);
          }}
        />
      )}
    </AbsoluteFill>
  );
};

// ─── calculateMetadata ─────────────────────────────────────────────────────────
export const calculateMetadata = async ({ props }) => {
  const contentSeconds = (props.scenes || []).reduce((sum, s) => sum + (s.durationSeconds || 5), 0);
  const scenesTotal = contentSeconds + 3; // + 3s outro

  // Ensure composition is long enough for voiceover (use transcript end time)
  const words = props.captions?.words || [];
  const lastWordEndMs = words.length > 0 ? words[words.length - 1].endMs : 0;
  const voStartScene = props.captions?.startAtScene ?? props.voiceover?.startAtScene ?? 0;
  const voStartSeconds = (props.scenes || []).slice(0, voStartScene).reduce((sum, s) => sum + (s.durationSeconds || 5), 0);
  const voiceTotalSeconds = voStartSeconds + (lastWordEndMs / 1000) + 2; // +2s breathing room

  const totalSeconds = Math.max(scenesTotal, voiceTotalSeconds);
  return {
    durationInFrames: Math.round(totalSeconds * FPS),
    fps: FPS,
    width: 1080,
    height: 1920,
  };
};
