// Timeline data — the ONLY file to edit per use case (plus clips/ and vo/).
// Times are seconds of the source clip (1600x900 recordings from scripts/rec.mjs).
// focus/box are percent of the clip frame: focus = zoom origin [x, y]; box = ring [cx, cy, w, h].
export type Seg = {
  kind: 'clip';
  clip: string;      // public/clips/<clip>.webm
  from: number;      // source seconds
  to: number;
  vo: string;        // public/<VO_DIR>/<vo>.mp3
  voDur: number;     // seconds, from <VO_DIR>/durations.json
  step: string;      // text in the orange circle ('1', '✅', '⚠️')
  caption: string;   // big line under the clip
  badge: string;     // purple pill: scenario name
  focus: [number, number];
  zoom: number;      // landscape Ken Burns target (1.1–1.35)
  box?: [number, number, number, number];
  boxAt?: number;    // 0..1 of the segment when the ring appears
  vx?: number;       // portrait: inset centre x (percent of clip)
  vy?: number;       // portrait: inset centre y
  vs?: number;       // portrait: inset magnification (default 1.05; ~0.92 for wide modals)
};
export type Card = { kind: 'card'; title: string; sub: string; emoji: string; dur: number; vo?: string; voDur?: number };
export type Item = Seg | Card;

export const FPS = 30;
export const VO_DIR = 'vo';

export const COPY = {
  shortTitle: 'Không in được boom giá',
  introEmoji: '🏷️',
  introTitle: 'Không còn tra tay In\u00a0Bom, PIM, tồn\u00a0kho',
  introLead: 'Chỉ cần',
  introHighlight: '1 câu chat',
  introChips: ['Ticket đủ thông tin', 'Ticket thiếu thông tin'],
  outroTitle: 'Một câu chat → kết luận, không tra tay',
  outroSub: 'Chi tiết: tài liệu «HDSD AMS INC-21.1 — Không in được boom»',
};

export const INTRO = { vo: 'v00', voDur: 6.69, dur: 7.59 };
export const OUTRO = { vo: 'v99', voDur: 4.99, dur: 6.39 };

const K1 = 'Ticket đủ thông tin';
const K2 = 'Ticket thiếu thông tin';

export const ITEMS: Item[] = [
  { kind: 'clip', clip: 'k1', from: 4.0, to: 9.5, vo: 'v01', voDur: 3.16, step: '1', caption: 'Bấm «Câu hỏi mới»', badge: K1, focus: [30, 20], zoom: 1.25, box: [29.5, 19.4, 16, 4.2], boxAt: 0.2, vx: 35, vy: 25 },
  { kind: 'clip', clip: 'k1', from: 9.5, to: 14.0, vo: 'v02', voDur: 3.63, step: '2', caption: 'Gõ mã ticket + lỗi shop báo', badge: K1, focus: [62, 76], zoom: 1.08, box: [66.3, 76.7, 53, 10.5], boxAt: 0.1, vx: 62, vy: 72 },
  { kind: 'clip', clip: 'k1', from: 14.5, to: 20.5, vo: 'v03', voDur: 4.75, step: '3', caption: 'Tự đọc mã shop + SKU trong ticket', badge: K1, focus: [62, 60], zoom: 1.15, box: [66.1, 61.7, 52.5, 22.6], boxAt: 0.15, vx: 62, vy: 60 },
  { kind: 'clip', clip: 'k1', from: 20.5, to: 22.6, vo: 'v04', voDur: 2.85, step: '4', caption: 'Bấm «Đồng ý»', badge: K1, focus: [48, 66], zoom: 1.25, box: [44.4, 69.2, 7.5, 4.8], boxAt: 0.05, vx: 52, vy: 66 },
  { kind: 'clip', clip: 'k1', from: 26.0, to: 41.5, vo: 'v05', voDur: 4.6, step: '5', caption: '⏩ Tự tra In Bom · PIM · tồn kho', badge: K1, focus: [66, 65], zoom: 1.1, vx: 62, vy: 62 },
  { kind: 'clip', clip: 'k1', from: 42.0, to: 46.0, vo: 'v06', voDur: 3.79, step: '6', caption: 'Kết quả từng mã sản phẩm', badge: K1, focus: [62, 41], zoom: 1.05, box: [65.3, 41.3, 53.6, 41.4], boxAt: 0.1, vx: 64, vy: 40, vs: 0.92 },
  { kind: 'clip', clip: 'k1', from: 46.0, to: 53.0, vo: 'v07', voDur: 6.84, step: '✅', caption: 'Đã đủ boom → shop chỉ cần in lại', badge: K1, focus: [60, 33], zoom: 1.15, box: [65.3, 33.2, 53.4, 18.6], boxAt: 0.1, vx: 64, vy: 33, vs: 0.92 },
  { kind: 'clip', clip: 'k1', from: 53.0, to: 58.0, vo: 'v08', voDur: 5.07, step: '7', caption: 'Ghi ticket chỉ khi AMS duyệt', badge: K1, focus: [60, 65], zoom: 1.2, box: [65.3, 65, 53.4, 7.4], boxAt: 0.1, vx: 64, vy: 64 },
  { kind: 'clip', clip: 'k1', from: 279.0, to: 286.0, vo: 'v09', voDur: 4.44, step: '8', caption: '«Xem lượt chạy»: bước chuyển team chờ AMS duyệt', badge: K1, focus: [70, 20], zoom: 1.0, box: [90.6, 10.4, 6.5, 3.4], boxAt: 0.2, vx: 70, vy: 20 },
  { kind: 'card', title: 'Ticket thiếu thông tin?', sub: 'Trợ lý hỏi lại ngay trong chat', emoji: '🤔', dur: 2.5, vo: 'v10', voDur: 1.8 },
  { kind: 'clip', clip: 'k2', from: 9.0, to: 13.5, vo: 'v12', voDur: 2.19, step: '1', caption: 'Gõ mã ticket như bình thường', badge: K2, focus: [62, 76], zoom: 1.08, box: [66.3, 76.7, 53, 10.5], boxAt: 0.4, vx: 62, vy: 72 },
  { kind: 'clip', clip: 'k2', from: 15.0, to: 20.0, vo: 'v11', voDur: 3.4, step: '⚠️', caption: 'Thiếu shop / SKU → trợ lý hỏi lại', badge: K2, focus: [62, 50], zoom: 1.1, box: [66.1, 50, 52.6, 39.6], boxAt: 0.15, vx: 64, vy: 50, vs: 0.92 },
  { kind: 'clip', clip: 'k2', from: 22.0, to: 34.5, vo: 'v14', voDur: 4.75, step: '2', caption: 'Điền shop + SKU → «Tiếp tục»', badge: K2, focus: [58, 55], zoom: 1.15, box: [44.65, 61.9, 8.2, 4.8], boxAt: 0.8, vx: 60, vy: 55, vs: 0.92 },
  { kind: 'card', title: 'Nhớ 4 bước', sub: 'Gõ mã ticket → «Đồng ý» → đọc kết luận → AMS duyệt', emoji: '✅', dur: 6.3, vo: 'v13', voDur: 5.64 },
];

// A segment lasts max(voice + 0.7s, min(clip span, 5.5s)); the clip is sped up/slowed to fit.
export const segDur = (it: Item) =>
  it.kind === 'card' ? it.dur : Math.max(it.voDur + 0.7, Math.min(it.to - it.from, 5.5));

export const totalDur = () => INTRO.dur + ITEMS.reduce((a, it) => a + segDur(it), 0) + OUTRO.dur;
