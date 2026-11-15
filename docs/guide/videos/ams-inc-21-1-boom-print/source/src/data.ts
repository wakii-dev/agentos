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
  introChips: ['Đủ thông tin', 'Thiếu thông tin', 'Lỗi thật → chuyển đội'],
  outroTitle: 'Một câu chat → kết luận, không tra tay',
  outroSub: 'Chi tiết: tài liệu «HDSD AMS INC-21.1 — Không in được boom»',
};

export const INTRO = { vo: 'v00', voDur: 6.69, dur: 7.59 };
export const OUTRO = { vo: 'v99', voDur: 5.8, dur: 7.2 };

const K1 = 'Ticket đủ thông tin';
const K2 = 'Ticket thiếu thông tin';
const K3 = 'Lỗi thật → chuyển đúng đội';

export const ITEMS: Item[] = [
  { kind: 'clip', clip: 'k1', from: 4.0, to: 9.5, vo: 'v01', voDur: 3.16, step: '1', caption: 'Bấm «Câu hỏi mới»', badge: K1, focus: [30, 20], zoom: 1.25, box: [29.5, 19.4, 16, 4.2], boxAt: 0.2, vx: 35, vy: 25 },
  { kind: 'clip', clip: 'k1', from: 9.5, to: 13.6, vo: 'v02', voDur: 3.63, step: '2', caption: 'Gõ mã ticket + lỗi shop báo', badge: K1, focus: [62, 76], zoom: 1.08, box: [66.3, 76.7, 54.5, 11.6], boxAt: 0.45, vx: 62, vy: 72 },
  { kind: 'clip', clip: 'k1', from: 15.0, to: 21.0, vo: 'v03', voDur: 4.75, step: '3', caption: 'Tự đọc mã shop + SKU trong ticket', badge: K1, focus: [62, 60], zoom: 1.15, box: [66.1, 61.7, 52.5, 22.6], boxAt: 0.15, vx: 62, vy: 60 },
  { kind: 'clip', clip: 'k1', from: 21.0, to: 22.8, vo: 'v04', voDur: 2.85, step: '4', caption: 'Bấm «Đồng ý»', badge: K1, focus: [48, 66], zoom: 1.25, box: [44.4, 69.2, 7.5, 4.8], boxAt: 0.05, vx: 52, vy: 66 },
  { kind: 'clip', clip: 'k1', from: 24.0, to: 43.0, vo: 'v05', voDur: 4.6, step: '5', caption: '⏩ Tự tra In Bom · PIM · tồn kho', badge: K1, focus: [66, 65], zoom: 1.1, vx: 62, vy: 62 },
  { kind: 'clip', clip: 'k1', from: 44.0, to: 45.5, vo: 'v06', voDur: 3.79, step: '6', caption: 'Kết quả từng mã sản phẩm', badge: K1, focus: [62, 44], zoom: 1.02, box: [66, 44, 55, 48], boxAt: 0.1, vx: 64, vy: 42, vs: 0.92 },
  { kind: 'clip', clip: 'k1', from: 45.5, to: 48.0, vo: 'v07', voDur: 6.84, step: '✅', caption: 'Đã đủ boom → shop chỉ cần in lại', badge: K1, focus: [60, 33], zoom: 1.15, box: [66, 33, 53, 18.6], boxAt: 0.1, vx: 64, vy: 33, vs: 0.92 },
  { kind: 'card', title: 'Ticket thiếu thông tin?', sub: 'Trợ lý hỏi lại ngay trong chat', emoji: '🤔', dur: 2.5, vo: 'v10', voDur: 1.8 },
  { kind: 'clip', clip: 'k2', from: 9.0, to: 12.4, vo: 'v12', voDur: 2.19, step: '1', caption: 'Gõ mã ticket như bình thường', badge: K2, focus: [62, 76], zoom: 1.08, box: [66.3, 76.7, 54.5, 11.6], boxAt: 0.3, vx: 62, vy: 72 },
  { kind: 'clip', clip: 'k2', from: 16.5, to: 22.5, vo: 'v11', voDur: 3.4, step: '⚠️', caption: 'Đã đọc ticket nhưng thiếu shop / SKU', badge: K2, focus: [62, 48], zoom: 1.1, box: [66, 48, 52.6, 35.6], boxAt: 0.15, vx: 64, vy: 48, vs: 0.92 },
  { kind: 'clip', clip: 'k2', from: 23.0, to: 36.0, vo: 'v14', voDur: 4.75, step: '2', caption: 'Điền shop + SKU → «Tiếp tục»', badge: K2, focus: [58, 55], zoom: 1.15, box: [44.65, 61.9, 8.2, 4.8], boxAt: 0.75, vx: 60, vy: 55, vs: 0.92 },
  { kind: 'card', title: 'Lỗi thật?', sub: 'Shop báo: in boom ra trắng', emoji: '🛠️', dur: 5.1, vo: 'v20', voDur: 4.44 },
  { kind: 'clip', clip: 'k3', from: 9.5, to: 21.5, vo: 'v26', voDur: 3.0, step: '1', caption: 'Hỏi + «Đồng ý» như bình thường', badge: K3, focus: [62, 62], zoom: 1.1, box: [66.1, 61.7, 52.5, 22.6], boxAt: 0.6, vx: 62, vy: 60 },
  { kind: 'clip', clip: 'k3', from: 43.5, to: 45.5, vo: 'v21', voDur: 6.84, step: '🛠️', caption: 'Nghi cấu hình in → chuyển đội RSA', badge: K3, focus: [58, 36], zoom: 1.15, box: [51, 40, 21, 3.2], boxAt: 0.15, vx: 54, vy: 40, vs: 0.92 },
  { kind: 'clip', clip: 'k3', from: 45.5, to: 47.5, vo: 'v22', voDur: 3.0, step: '2', caption: 'Phiếu chuyển team chờ AMS duyệt', badge: K3, focus: [60, 58], zoom: 1.1, vx: 64, vy: 58 },
  { kind: 'clip', clip: 'k5', from: 60.0, to: 64.5, vo: 'v23', voDur: 4.21, step: '3', caption: '«Xem và duyệt» ngay trong chat', badge: K3, focus: [80, 50], zoom: 1.2, box: [87, 50, 9.6, 4], boxAt: 0.2, vx: 80, vy: 50 },
  { kind: 'clip', clip: 'k5', from: 66.0, to: 76.0, vo: 'v24', voDur: 4.52, step: '4', caption: 'Xem trước ticket + ảnh bằng chứng', badge: K3, focus: [49, 62], zoom: 1.05, box: [49.3, 79.6, 52.5, 7.5], boxAt: 0.25, vx: 49, vy: 66, vs: 0.92 },
  { kind: 'clip', clip: 'k5', from: 81.0, to: 85.5, vo: 'v28', voDur: 5.33, step: '5', caption: 'Comment tóm tắt cho đội dự án', badge: K3, focus: [49, 55], zoom: 1.05, vx: 49, vy: 55, vs: 0.92 },
  { kind: 'clip', clip: 'k5', from: 86.0, to: 90.5, vo: 'v29', voDur: 3.4, step: '6', caption: 'Giao đội RSA + hạn xử lý', badge: K3, focus: [48, 58], zoom: 1.1, box: [47.9, 58.1, 49.5, 17], boxAt: 0.15, vx: 48, vy: 58, vs: 0.92 },
  { kind: 'clip', clip: 'k5', from: 90.5, to: 95.0, vo: 'v25', voDur: 6.27, step: '✅', caption: '«Đồng ý duyệt» → ghi ticket, chuyển đội', badge: K3, focus: [64, 80], zoom: 1.15, box: [71.9, 91.5, 9, 4.4], boxAt: 0.2, vx: 66, vy: 82 },
  { kind: 'card', title: 'Nhớ', sub: 'Gõ mã ticket → «Đồng ý» → đọc kết luận → lỗi thật: AMS duyệt chuyển đội', emoji: '✅', dur: 7.7, vo: 'v13', voDur: 7.0 },
];

// A segment lasts max(voice + 0.7s, min(clip span, 5.5s)); the clip is sped up/slowed to fit.
export const segDur = (it: Item) =>
  it.kind === 'card' ? it.dur : Math.max(it.voDur + 0.7, Math.min(it.to - it.from, 5.5));

export const totalDur = () => INTRO.dur + ITEMS.reduce((a, it) => a + segDur(it), 0) + OUTRO.dur;
