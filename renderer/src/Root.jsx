import { Composition } from 'remotion';
import { HannibalRome } from './compositions/HannibalRome.jsx';
import { GenericReel, calculateMetadata } from './compositions/GenericReel.jsx';

const DEFAULT_REEL_PROPS = {
  jobId: 'test',
  scenes: [
    {
      index: 0,
      type: 'solid',
      src: null,
      durationSeconds: 5,
      overlayText: null,
      textPosition: 'center',
      overlayDarkness: 0.8,
      showCaptions: false,
    },
  ],
  captions: { words: [], highlightColor: '#C9A227', startAtScene: 1 },
  voiceover: { file: null, startAtScene: 1, volume: 0.92 },
  music: { file: null, volume: 0.18, fadeInFrames: 45, fadeOutFrames: 60 },
  branding: { username: '@PhantomLegacies', accentColor: '#C9A227', bgColor: '#0d0d1a' },
  hook: { text: 'What if history changed forever?', fontSize: 58 },
  outro: { followText: 'Follow for more alt-history', ctaText: 'Drop your take below 👇' },
};

export const RemotionRoot = () => {
  return (
    <>
      {/* 75 seconds @ 30fps = 2250 frames, 1080×1920 Instagram Reels */}
      <Composition
        id="HannibalRome"
        component={HannibalRome}
        durationInFrames={2250}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{
          accentColor: '#C9A227',
          bgColor: '#0d0d1a',
          username: '@PhantomLegacies',
        }}
      />

      {/* Dynamic GenericReel — 42s default, overridden by calculateMetadata */}
      <Composition
        id="GenericReel"
        component={GenericReel}
        durationInFrames={1380}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={DEFAULT_REEL_PROPS}
        calculateMetadata={calculateMetadata}
      />
    </>
  );
};
