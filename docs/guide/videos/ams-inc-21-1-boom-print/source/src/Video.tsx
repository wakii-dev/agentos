import React from 'react';
import {
  AbsoluteFill, Audio, OffthreadVideo, Sequence, interpolate, spring, staticFile,
  useCurrentFrame, useVideoConfig, Easing, random,
} from 'remotion';
import { FPS, INTRO, ITEMS, OUTRO, COPY, VO_DIR, Seg, Card, segDur } from './data';
import { Cover, COVER_DUR } from './Cover';

const FONT = '-apple-system, "SF Pro Display", "Helvetica Neue", Arial, sans-serif';
const PURPLE = '#7c3aed';
const ORANGE = '#f97316';
const BG = 'radial-gradient(1200px 700px at 15% 10%, #ede9fe 0%, #f5f3ff 40%, #fdf4ff 100%)';

// Clip card geometry. Landscape 1920x1080: whole recording in the card.
// Portrait 1080x1920: card fits the recording's height and crops sideways around `vx`.
const SRC_W = 1600, SRC_H = 900;
const layout = (w: number, h: number) => h > w
  ? { vertical: true, CW: 1000, CH: 1160, CX: 40, CY: 330 }
  : { vertical: false, CW: 1472, CH: 828, CX: (1920 - 1472) / 2, CY: 78 };

const Pill: React.FC<{ text: string; color?: string }> = ({ text, color = PURPLE }) => (
  <div style={{ background: color, color: '#fff', borderRadius: 999, padding: '10px 26px', fontSize: 30, fontWeight: 700, boxShadow: '0 8px 24px rgba(124,58,237,.3)' }}>{text}</div>
);

const ClipSeg: React.FC<{ s: Seg; dur: number }> = ({ s, dur }) => {
  const { width, height } = useVideoConfig();
  return height > width ? <VerticalClip s={s} dur={dur} /> : <LandscapeClip s={s} dur={dur} />;
};

const LandscapeClip: React.FC<{ s: Seg; dur: number }> = ({ s, dur }) => {
  const f = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const { vertical, CW, CH, CX, CY } = layout(width, height);
  // video box inside the card: landscape = card size; portrait = height-fit, wider than the card
  // `vw` = percent of the recording's width to keep visible (default: height-fit)
  const VW = vertical ? (s.vw ? CW / (s.vw / 100) : (CH / SRC_H) * SRC_W) : CW;
  const VH = vertical ? (VW * SRC_H) / SRC_W : CH;
  const fy = s.focus[1] / 100;
  const ty = !vertical ? 0 : VH >= CH ? Math.min(0, Math.max(CH - VH, CH / 2 - fy * VH)) : (CH - VH) / 2;
  const vx = (s.vx ?? s.box?.[0] ?? Math.min(s.focus[0], 66.8)) / 100;
  const tx = vertical ? Math.min(0, Math.max(CW - VW, CW / 2 - vx * VW)) : 0;
  const n = dur * fps;
  const rate = (s.to - s.from) / dur;
  const enter = spring({ frame: f, fps, config: { damping: 18, mass: 0.7 } });
  const exit = interpolate(f, [n - 8, n], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  // Ken Burns: ease in to target zoom over the first 40% then hold, ease out at end
  const zoom = vertical ? (s.vw ? 1 : 1 + (s.zoom - 1) * 0.5) : s.zoom;
  const z = interpolate(f, [0, n * 0.4, n * 0.85, n], [1, zoom, zoom, zoom * 0.97], {
    extrapolateRight: 'clamp', easing: Easing.inOut(Easing.cubic),
  });
  const ox = vertical ? CW / 2 : (s.focus[0] / 100) * CW, oy = (s.focus[1] / 100) * CH;
  const ring = s.box && f > (s.boxAt ?? 0.3) * n;
  const pulse = 1 + 0.06 * Math.sin(f / 4);
  const capIn = spring({ frame: f - 6, fps, config: { damping: 14 } });
  return (
    <AbsoluteFill style={{ background: BG, opacity: exit }}>
      {vertical && (
        <div style={{ position: 'absolute', top: 110, left: 0, right: 0, textAlign: 'center', fontSize: 50, fontWeight: 900, color: '#4c1d95', opacity: enter }}>
          {COPY.shortTitle}
        </div>
      )}
      <div style={{
        position: 'absolute', left: CX, top: CY, width: CW, height: CH, borderRadius: 28, overflow: 'hidden',
        boxShadow: '0 30px 80px rgba(76,29,149,.25), 0 0 0 1px rgba(124,58,237,.15)',
        transform: `translateY(${(1 - enter) * 60}px) scale(${0.94 + 0.06 * enter})`, background: '#fff',
      }}>
        <div style={{ width: CW, height: CH, transformOrigin: `${ox}px ${oy}px`, transform: `scale(${z})` }}>
          <div style={{ position: 'absolute', left: tx, top: ty, width: VW, height: VH }}>
            <OffthreadVideo src={staticFile(`clips/${s.clip}.webm`)} startFrom={Math.round(s.from * fps)} playbackRate={rate} muted
              style={{ width: VW, height: VH }} />
            {ring && s.box && (
              <div style={{
                position: 'absolute', left: (s.box[0] - s.box[2] / 2) / 100 * VW, top: (s.box[1] - s.box[3] / 2) / 100 * VH,
                width: s.box[2] / 100 * VW, height: s.box[3] / 100 * VH, borderRadius: 16,
                border: `5px solid ${ORANGE}`, transform: `scale(${pulse})`, boxShadow: `0 0 0 8px rgba(249,115,22,.18)`,
              }} />
            )}
          </div>
        </div>
      </div>
      <div style={{ position: 'absolute', left: CX, top: CY - 64, opacity: enter, transform: `translateX(${(1 - enter) * -40}px)` }}>
        <Pill text={s.badge} />
      </div>
      <div style={{
        position: 'absolute', left: vertical ? 50 : 0, right: vertical ? 50 : 0, top: CY + CH + (vertical ? 60 : 22), display: 'flex', justifyContent: 'center',
        opacity: capIn, transform: `translateY(${(1 - capIn) * 30}px)`,
      }}>
        <div style={{ display: 'flex', flexDirection: vertical ? 'column' : 'row', alignItems: 'center', gap: 22, fontFamily: FONT }}>
          <div style={{ width: 92, height: 92, borderRadius: 999, background: ORANGE, color: '#fff', fontSize: 50, fontWeight: 800, display: 'flex', alignItems: 'center', justifyContent: 'center', boxShadow: '0 10px 30px rgba(249,115,22,.35)' }}>{s.step}</div>
          <div style={{ fontSize: vertical ? 62 : 54, fontWeight: 800, color: '#1e1b4b', letterSpacing: -0.5, textAlign: 'center', lineHeight: 1.2 }}>{s.caption}</div>
        </div>
      </div>
    </AbsoluteFill>
  );
};


// Portrait: the whole recording on top (nothing cropped) + a magnified inset of the area in use.
const FULL = { X: 40, Y: 150, W: 1000, H: 562 };
const INSET = { X: 40, Y: 760, W: 1000, H: 680, SCALE: 1.05 };

const Ring: React.FC<{ box: [number, number, number, number]; w: number; h: number; f: number; stroke: number }> = ({ box, w, h, f, stroke }) => (
  <div style={{
    position: 'absolute', left: (box[0] - box[2] / 2) / 100 * w, top: (box[1] - box[3] / 2) / 100 * h,
    width: box[2] / 100 * w, height: box[3] / 100 * h, borderRadius: 12,
    border: `${stroke}px solid ${ORANGE}`, transform: `scale(${1 + 0.06 * Math.sin(f / 4)})`, boxShadow: '0 0 0 6px rgba(249,115,22,.18)',
  }} />
);

const VerticalClip: React.FC<{ s: Seg; dur: number }> = ({ s, dur }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const n = dur * fps;
  const rate = (s.to - s.from) / dur;
  const src = staticFile(`clips/${s.clip}.webm`);
  const startFrom = Math.round(s.from * fps);
  const enter = spring({ frame: f, fps, config: { damping: 18, mass: 0.7 } });
  const inset = spring({ frame: f - 8, fps, config: { damping: 16 } });
  const exit = interpolate(f, [n - 8, n], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const capIn = spring({ frame: f - 6, fps, config: { damping: 14 } });
  const ring = s.box && f > (s.boxAt ?? 0.3) * n;
  // inset window: magnified recording, centred on (vx, vy), clamped to the recording
  const z = interpolate(f, [0, n * 0.5, n], [1, 1.03, 1.04], { extrapolateRight: 'clamp', easing: Easing.inOut(Easing.cubic) });
  const IW = SRC_W * (s.vs ?? INSET.SCALE) * z, IH = SRC_H * (s.vs ?? INSET.SCALE) * z;
  const vx = (s.vx ?? s.box?.[0] ?? 50) / 100, vy = (s.vy ?? s.box?.[1] ?? s.focus[1]) / 100;
  const ix = Math.min(0, Math.max(INSET.W - IW, INSET.W / 2 - vx * IW));
  const iy = Math.min(0, Math.max(INSET.H - IH, INSET.H / 2 - vy * IH));
  // the same window drawn on the full view
  const k = FULL.W / IW;
  const win = { left: -ix * k, top: -iy * (FULL.H / IH), width: INSET.W * k, height: INSET.H * (FULL.H / IH) };
  const card: React.CSSProperties = { position: 'absolute', borderRadius: 24, overflow: 'hidden', background: '#fff', boxShadow: '0 24px 60px rgba(76,29,149,.22), 0 0 0 1px rgba(124,58,237,.15)' };
  return (
    <AbsoluteFill style={{ background: BG, opacity: exit }}>
      <div style={{ position: 'absolute', left: FULL.X, top: 70, opacity: enter, transform: `translateX(${(1 - enter) * -40}px)` }}>
        <Pill text={s.badge} />
      </div>
      <div style={{ ...card, left: FULL.X, top: FULL.Y, width: FULL.W, height: FULL.H, transform: `translateY(${(1 - enter) * 50}px)`, opacity: enter }}>
        <OffthreadVideo src={src} startFrom={startFrom} playbackRate={rate} muted style={{ width: FULL.W, height: FULL.H }} />
        {ring && s.box && <Ring box={s.box} w={FULL.W} h={FULL.H} f={f} stroke={3} />}
        <div style={{ position: 'absolute', ...win, border: `4px solid ${ORANGE}`, borderRadius: 10, boxShadow: '0 0 0 2000px rgba(30,27,75,.18)', opacity: inset }} />
      </div>
      <div style={{ position: 'absolute', left: FULL.X + FULL.W / 2 - 30, top: FULL.Y + FULL.H + 2, fontSize: 40, color: ORANGE, opacity: inset }}>▼</div>
      <div style={{ ...card, left: INSET.X, top: INSET.Y, width: INSET.W, height: INSET.H, border: `4px solid ${ORANGE}`, opacity: inset, transform: `scale(${0.92 + 0.08 * inset})` }}>
        <div style={{ position: 'absolute', left: ix, top: iy, width: IW, height: IH }}>
          <OffthreadVideo src={src} startFrom={startFrom} playbackRate={rate} muted style={{ width: IW, height: IH }} />
          {ring && s.box && <Ring box={s.box} w={IW} h={IH} f={f} stroke={5} />}
        </div>
      </div>
      <div style={{ position: 'absolute', left: 50, right: 50, top: INSET.Y + INSET.H + 40, display: 'flex', justifyContent: 'center', opacity: capIn, transform: `translateY(${(1 - capIn) * 30}px)` }}>
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 18, fontFamily: FONT }}>
          <div style={{ width: 88, height: 88, borderRadius: 999, background: ORANGE, color: '#fff', fontSize: 48, fontWeight: 800, display: 'flex', alignItems: 'center', justifyContent: 'center', boxShadow: '0 10px 30px rgba(249,115,22,.35)' }}>{s.step}</div>
          <div style={{ fontSize: 60, fontWeight: 800, color: '#1e1b4b', letterSpacing: -0.5, textAlign: 'center', lineHeight: 1.2 }}>{s.caption}</div>
        </div>
      </div>
    </AbsoluteFill>
  );
};

const TitleCard: React.FC<{ c: Card; dur: number }> = ({ c, dur }) => {
  const f = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const vertical = height > width;
  const n = dur * fps;
  const a = spring({ frame: f, fps, config: { damping: 12 } });
  const out = interpolate(f, [n - 8, n], [1, 0], { extrapolateLeft: 'clamp' });
  const wipe = interpolate(f, [0, 10], [-1920, 0], { extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic) });
  return (
    <AbsoluteFill style={{ background: BG, opacity: out, fontFamily: FONT }}>
      <div style={{ position: 'absolute', inset: 0, background: `linear-gradient(120deg, ${PURPLE}, #a855f7 60%, ${ORANGE})`, transform: `translateX(${wipe * 1.2}px)` }} />
      <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center', color: '#fff', transform: `scale(${0.8 + 0.2 * a})`, opacity: a }}>
        <div style={{ fontSize: 140 }}>{c.emoji}</div>
        <div style={{ fontSize: vertical ? 92 : 110, fontWeight: 900, textAlign: 'center', lineHeight: 1.1, padding: '0 60px' }}>{c.title}</div>
        <div style={{ fontSize: 56, fontWeight: 600, opacity: 0.95, textAlign: 'center', padding: '0 60px' }}>{c.sub}</div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

const Intro: React.FC = () => {
  const f = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const vertical = height > width;
  const n = INTRO.dur * fps;
  const a = spring({ frame: f, fps, config: { damping: 10 } });
  const b = spring({ frame: f - 14, fps, config: { damping: 12 } });
  const chips = COPY.introChips;
  const out = interpolate(f, [n - 8, n], [1, 0], { extrapolateLeft: 'clamp' });
  const bob = Math.sin(f / 6) * 10;
  return (
    <AbsoluteFill style={{ background: `linear-gradient(135deg, ${PURPLE} 0%, #a855f7 55%, #ec4899 100%)`, fontFamily: FONT, color: '#fff', alignItems: 'center', justifyContent: 'center', opacity: out }}>
      <div style={{ fontSize: 170, transform: `translateY(${bob}px) scale(${a})` }}>{COPY.introEmoji}</div>
      <div style={{ fontSize: vertical ? 104 : 96, fontWeight: 900, textAlign: 'center', lineHeight: 1.1, padding: '0 60px', transform: `scale(${a})` }}>{COPY.introTitle}</div>
      <div style={{ fontSize: 64, fontWeight: 700, marginTop: 20, opacity: b, transform: `translateY(${(1 - b) * 40}px)` }}>
        {COPY.introLead} <span style={{ background: '#fff', color: PURPLE, padding: '2px 22px', borderRadius: 18 }}>{COPY.introHighlight}</span>
      </div>
      <div style={{ display: 'flex', flexDirection: vertical ? 'column' : 'row', alignItems: 'center', gap: 24, marginTop: 70 }}>
        {chips.map((c, i) => {
          const s = spring({ frame: f - 30 - i * 8, fps, config: { damping: 12 } });
          return <div key={c} style={{ opacity: s, transform: `scale(${s})`, background: 'rgba(255,255,255,.18)', border: '2px solid rgba(255,255,255,.6)', borderRadius: 999, padding: '14px 34px', fontSize: 40, fontWeight: 700 }}>{i + 1}. {c}</div>;
        })}
      </div>
    </AbsoluteFill>
  );
};

const Outro: React.FC = () => {
  const f = useCurrentFrame();
  const { fps, width } = useVideoConfig();
  const a = spring({ frame: f, fps, config: { damping: 9 } });
  const b = spring({ frame: f - 18, fps, config: { damping: 14 } });
  const colors = [PURPLE, ORANGE, '#ec4899', '#22c55e', '#eab308', '#06b6d4'];
  return (
    <AbsoluteFill style={{ background: BG, fontFamily: FONT, alignItems: 'center', justifyContent: 'center' }}>
      {Array.from({ length: 90 }).map((_, i) => {
        const x = random(`x${i}`) * width, d = random(`d${i}`), sp = 6 + d * 10;
        const y = -60 + (f - random(`t${i}`) * 25) * sp;
        return <div key={i} style={{ position: 'absolute', left: x + Math.sin((f + i * 7) / 9) * 40, top: y, width: 16, height: 26, borderRadius: 4, background: colors[i % colors.length], transform: `rotate(${f * (4 + d * 8) + i * 30}deg)`, opacity: 0.9 }} />;
      })}
      <div style={{ width: 230, height: 230, borderRadius: 999, background: '#22c55e', color: '#fff', fontSize: 150, fontWeight: 900, display: 'flex', alignItems: 'center', justifyContent: 'center', transform: `scale(${a})`, boxShadow: '0 20px 60px rgba(34,197,94,.4)' }}>✓</div>
      <div style={{ fontSize: 110, fontWeight: 900, color: '#1e1b4b', marginTop: 40, textAlign: 'center', padding: '0 60px', transform: `scale(${a})` }}>{COPY.outroTitle}</div>
      <div style={{ fontSize: 46, fontWeight: 600, color: '#4c1d95', marginTop: 24, opacity: b, transform: `translateY(${(1 - b) * 30}px)`, textAlign: 'center', padding: '0 60px' }}>
        {COPY.outroSub}
      </div>
    </AbsoluteFill>
  );
};

export const Main: React.FC = () => {
  let t = 0;
  const seq: React.ReactNode[] = [];
  const add = (dur: number, node: React.ReactNode, vo?: string, key?: string) => {
    seq.push(
      <Sequence key={key ?? `s${t}`} from={Math.round(t * FPS)} durationInFrames={Math.round(dur * FPS)}>
        {node}
        {vo && <Sequence from={6}><Audio src={staticFile(`${VO_DIR}/${vo}.mp3`)} /></Sequence>}
      </Sequence>,
    );
    t += dur;
  };
  add(COVER_DUR, <Cover />, undefined, 'cover');
  add(INTRO.dur, <Intro />, INTRO.vo, 'intro');
  ITEMS.forEach((it, i) => {
    const d = segDur(it);
    if (it.kind === 'card') add(d, <TitleCard c={it} dur={d} />, it.vo, `c${i}`);
    else add(d, <ClipSeg s={it} dur={d} />, it.vo, `k${i}`);
  });
  add(OUTRO.dur, <Outro />, OUTRO.vo, 'outro');
  return <AbsoluteFill style={{ background: '#f5f3ff', fontFamily: FONT }}>{seq}</AbsoluteFill>;
};
