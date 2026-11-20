import React from 'react';
import { Composition, Still } from 'remotion';
import { Main } from './Video';
import { Cover, COVER_DUR } from './Cover';
import { FPS, totalDur } from './data';
export const RemotionRoot: React.FC = () => (
  <>
    <Composition id="Landscape" component={Main} durationInFrames={Math.round((COVER_DUR + totalDur()) * FPS)} fps={FPS} width={1920} height={1080} />
    <Composition id="Portrait" component={Main} durationInFrames={Math.round((COVER_DUR + totalDur()) * FPS)} fps={FPS} width={1080} height={1920} />
    <Still id="Thumbnail" component={Cover} width={1920} height={1080} />
    <Still id="ThumbnailVertical" component={Cover} width={1080} height={1920} />
  </>
);
