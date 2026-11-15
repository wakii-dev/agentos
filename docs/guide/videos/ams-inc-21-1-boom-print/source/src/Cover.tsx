import React from 'react';
import { AbsoluteFill, useVideoConfig } from 'remotion';
import { COPY } from './data';

// Thumbnail = first frames of the video (players show frame 0) + stills "Thumbnail" / "ThumbnailVertical".
export const COVER_DUR = 0.6;

const FONT = '-apple-system, "SF Pro Display", "Helvetica Neue", Arial, sans-serif';
const PURPLE = '#7c3aed';

export const Cover: React.FC = () => {
  const { width, height } = useVideoConfig();
  const v = height > width;
  const bal = { textWrap: 'balance' } as React.CSSProperties;
  return (
    <AbsoluteFill style={{ background: `linear-gradient(135deg, ${PURPLE} 0%, #a855f7 55%, #ec4899 100%)`, fontFamily: FONT, color: '#fff', alignItems: 'center', justifyContent: 'center', padding: v ? '0 70px' : '0 120px', textAlign: 'center', textWrap: 'balance' } as React.CSSProperties}>
      <div style={{ position: 'absolute', top: v ? 120 : 60, display: 'flex', alignItems: 'center', gap: 18, background: 'rgba(255,255,255,.18)', border: '2px solid rgba(255,255,255,.6)', borderRadius: 999, padding: '12px 34px', fontSize: v ? 40 : 36, fontWeight: 800, letterSpacing: 2 }}>
        <span style={{ fontSize: v ? 34 : 30 }}>▶</span> VIDEO HƯỚNG DẪN · AgentOS
      </div>
      <div style={{ fontSize: v ? 190 : 150, lineHeight: 1 }}>{COPY.introEmoji}</div>
      <div style={{ fontSize: v ? 104 : 100, fontWeight: 900, lineHeight: 1.08, marginTop: v ? 40 : 24, textShadow: '0 6px 30px rgba(30,0,60,.35)', ...bal }}>{COPY.shortTitle}</div>
      <div style={{ fontSize: v ? 52 : 48, fontWeight: 600, lineHeight: 1.25, marginTop: v ? 44 : 28, opacity: 0.95, ...bal }}>{COPY.introTitle}</div>
      <div style={{ fontSize: v ? 60 : 56, fontWeight: 800, marginTop: v ? 60 : 40 }}>
        {COPY.introLead} <span style={{ background: '#fff', color: PURPLE, padding: '2px 22px', borderRadius: 18 }}>{COPY.introHighlight}</span>
      </div>
    </AbsoluteFill>
  );
};
