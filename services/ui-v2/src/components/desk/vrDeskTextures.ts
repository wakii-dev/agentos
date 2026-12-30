import * as THREE from "three";
import type { BotBubble, PendingGate } from "@/lib/companyTypes";

export type VREnvironmentId = "studio" | "mountain" | "obsidian";
export type DeskFinishId = "walnut" | "oak" | "obsidian" | "carbon";

export interface SpatialScreenData {
  title: string;
  subtitle: string;
  status: string;
  kind: string;
  bodyLines: string[];
  accentColor: string;
  slotIndex: number;
  isEmpty?: boolean;
  isActive?: boolean;
  isPinned?: boolean;
  gateCount?: number;
}

export interface WingSummaryData {
  gates: PendingGate[];
  bots: BotBubble[];
  issueCount: number;
  activeBotId: string | null;
}

function makeCanvas(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  const ctx = c.getContext("2d")!;
  return [c, ctx];
}

function statusMeta(status: string): { label: string; color: string; bg: string } {
  switch (status) {
    case "working":
      return { label: "ACTIVE", color: "#34d399", bg: "rgba(16, 185, 129, 0.16)" };
    case "waiting":
      return { label: "WAITING", color: "#fbbf24", bg: "rgba(245, 158, 11, 0.16)" };
    case "blocked":
      return { label: "BLOCKED", color: "#fb7185", bg: "rgba(244, 63, 94, 0.18)" };
    case "done":
      return { label: "DONE", color: "#38bdf8", bg: "rgba(56, 189, 248, 0.16)" };
    default:
      return { label: "STANDBY", color: "#94a3b8", bg: "rgba(148, 163, 184, 0.14)" };
  }
}

export function createWalnutDeskTextures(maxAniso: number, finish: DeskFinishId) {
  const size = 512;
  const [albedoC, aCtx] = makeCanvas(size, size);
  const [bumpC, bCtx] = makeCanvas(size, size);
  const [roughC, rCtx] = makeCanvas(size, size);

  if (finish === "carbon") {
    aCtx.fillStyle = "#171c26";
    aCtx.fillRect(0, 0, size, size);
    bCtx.fillStyle = "#808080";
    bCtx.fillRect(0, 0, size, size);
    rCtx.fillStyle = "#767676";
    rCtx.fillRect(0, 0, size, size);
    const cell = 16;
    for (let y = 0; y < size; y += cell) {
      for (let x = 0; x < size; x += cell) {
        const diag = ((x / cell) + (y / cell)) % 2 === 0;
        const g = aCtx.createLinearGradient(x, y, x + cell, y + cell);
        if (diag) {
          g.addColorStop(0, "#10141c");
          g.addColorStop(0.5, "#2b3342");
          g.addColorStop(1, "#131822");
        } else {
          g.addColorStop(0, "#242c3b");
          g.addColorStop(0.5, "#11161f");
          g.addColorStop(1, "#2a3344");
        }
        aCtx.fillStyle = g;
        aCtx.fillRect(x, y, cell, cell);
        bCtx.fillStyle = diag ? "#9a9a9a" : "#686868";
        bCtx.fillRect(x, y, cell, cell);
        rCtx.fillStyle = diag ? "#585858" : "#9c9c9c";
        rCtx.fillRect(x, y, cell, cell);
      }
    }
  } else {
    const isDark = finish === "obsidian";
    const isOak = finish === "oak";
    const baseR = isDark ? 26 : isOak ? 156 : 74;
    const baseG = isDark ? 30 : isOak ? 124 : 50;
    const baseB = isDark ? 40 : isOak ? 86 : 36;

    aCtx.fillStyle = `rgb(${baseR},${baseG},${baseB})`;
    aCtx.fillRect(0, 0, size, size);
    bCtx.fillStyle = "#808080";
    bCtx.fillRect(0, 0, size, size);
    rCtx.fillStyle = isDark ? "#6c6c6c" : isOak ? "#a8a8a8" : "#929292";
    rCtx.fillRect(0, 0, size, size);

    for (let y = 0; y < size; y++) {
      const wave =
        Math.sin(y * 0.045) * 0.5 +
        Math.sin(y * 0.17 + 1.3) * 0.3 +
        Math.sin(y * 0.51 + 4.1) * 0.2;
      const tone = Math.round(wave * (isDark ? 9 : isOak ? 14 : 19));
      const r = Math.max(0, Math.min(255, baseR + tone));
      const g = Math.max(0, Math.min(255, baseG + Math.round(tone * 0.85)));
      const b = Math.max(0, Math.min(255, baseB + Math.round(tone * 0.65)));
      aCtx.fillStyle = `rgba(${r},${g},${b},0.68)`;
      aCtx.fillRect(0, y, size, 1);

      const bVal = Math.max(0, Math.min(255, 128 + tone * 2));
      bCtx.fillStyle = `rgb(${bVal},${bVal},${bVal})`;
      bCtx.fillRect(0, y, size, 1);

      const rVal = Math.max(55, Math.min(230, (isDark ? 108 : isOak ? 168 : 146) - tone * 2));
      rCtx.fillStyle = `rgb(${rVal},${rVal},${rVal})`;
      rCtx.fillRect(0, y, size, 1);
    }

    for (let i = 0; i < 42; i++) {
      const yy = (i / 42) * size;
      aCtx.strokeStyle = isDark
        ? "rgba(255,255,255,0.03)"
        : isOak
          ? "rgba(92, 62, 34, 0.13)"
          : "rgba(22, 12, 6, 0.16)";
      aCtx.lineWidth = 1 + (i % 3) * 0.7;
      aCtx.beginPath();
      for (let x = 0; x <= size; x += 24) {
        const dy = Math.sin((x + i * 37) * 0.015) * 4.5;
        if (x === 0) aCtx.moveTo(x, yy + dy);
        else aCtx.lineTo(x, yy + dy);
      }
      aCtx.stroke();
    }
  }

  const map = new THREE.CanvasTexture(albedoC);
  map.colorSpace = THREE.SRGBColorSpace;
  map.wrapS = map.wrapT = THREE.RepeatWrapping;
  map.repeat.set(finish === "carbon" ? 6 : 2, finish === "carbon" ? 4 : 1);
  map.anisotropy = maxAniso;

  const bumpMap = new THREE.CanvasTexture(bumpC);
  bumpMap.wrapS = bumpMap.wrapT = THREE.RepeatWrapping;
  bumpMap.repeat.set(finish === "carbon" ? 6 : 2, finish === "carbon" ? 4 : 1);
  bumpMap.anisotropy = maxAniso;

  const roughnessMap = new THREE.CanvasTexture(roughC);
  roughnessMap.wrapS = roughnessMap.wrapT = THREE.RepeatWrapping;
  roughnessMap.repeat.set(finish === "carbon" ? 6 : 2, finish === "carbon" ? 4 : 1);
  roughnessMap.anisotropy = maxAniso;

  return { map, bumpMap, roughnessMap };
}

export function createBrushedMetalTexture(maxAniso: number, baseHex = "#8b95a5") {
  const [c, ctx] = makeCanvas(256, 256);
  ctx.fillStyle = baseHex;
  ctx.fillRect(0, 0, 256, 256);
  for (let i = 0; i < 400; i++) {
    const y = Math.random() * 256;
    const alpha = 0.03 + Math.random() * 0.05;
    ctx.strokeStyle = i % 2 === 0 ? `rgba(255,255,255,${alpha})` : `rgba(0,0,0,${alpha})`;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(256, y + (Math.random() - 0.5) * 1.5);
    ctx.stroke();
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.anisotropy = maxAniso;
  return tex;
}

export function createDeskMatTexture(maxAniso: number) {
  const [c, ctx] = makeCanvas(512, 256);
  ctx.fillStyle = "#181c24";
  ctx.fillRect(0, 0, 512, 256);

  // Subtle woven felt grain
  for (let i = 0; i < 2400; i++) {
    const x = Math.random() * 512;
    const y = Math.random() * 256;
    ctx.fillStyle = i % 2 === 0 ? "rgba(255,255,255,0.035)" : "rgba(0,0,0,0.09)";
    ctx.fillRect(x, y, 2, 1);
  }

  // Subtle stitched perimeter border
  ctx.strokeStyle = "rgba(148, 163, 184, 0.24)";
  ctx.lineWidth = 2;
  ctx.setLineDash([6, 4]);
  ctx.strokeRect(10, 10, 492, 236);
  ctx.setLineDash([]);

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = maxAniso;
  return tex;
}

export function createFloorGridTexture(maxAniso: number, env: VREnvironmentId) {
  const [c, ctx] = makeCanvas(1024, 1024);
  const bg = env === "mountain" ? "#1e2736" : env === "obsidian" ? "#05070d" : "#0b101b";
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, 1024, 1024);

  // Subtle concentric architectural rings
  const cx = 512;
  const cy = 512;
  const ringColor = env === "mountain" ? "rgba(226, 232, 240, 0.14)" : "rgba(56, 189, 248, 0.12)";
  const fineColor = env === "mountain" ? "rgba(226, 232, 240, 0.05)" : "rgba(148, 163, 184, 0.055)";

  ctx.strokeStyle = fineColor;
  ctx.lineWidth = 1;
  for (let i = 0; i <= 1024; i += 64) {
    ctx.beginPath();
    ctx.moveTo(i, 0);
    ctx.lineTo(i, 1024);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(0, i);
    ctx.lineTo(1024, i);
    ctx.stroke();
  }

  // Tracking boundary rings matching spatial XR play space
  ctx.strokeStyle = ringColor;
  ctx.lineWidth = 2;
  [120, 215, 320, 440].forEach((r, idx) => {
    ctx.globalAlpha = 1 - idx * 0.18;
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.stroke();
  });
  ctx.globalAlpha = 1;

  // Radial compass ticks
  ctx.strokeStyle = env === "mountain" ? "rgba(251, 191, 36, 0.2)" : "rgba(56, 189, 248, 0.22)";
  ctx.lineWidth = 1.5;
  for (let a = 0; a < 24; a++) {
    const rad = (a / 24) * Math.PI * 2;
    const r0 = a % 6 === 0 ? 105 : 206;
    const r1 = a % 6 === 0 ? 132 : 222;
    ctx.beginPath();
    ctx.moveTo(cx + Math.cos(rad) * r0, cy + Math.sin(rad) * r0);
    ctx.lineTo(cx + Math.cos(rad) * r1, cy + Math.sin(rad) * r1);
    ctx.stroke();
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = maxAniso;
  return tex;
}

export function createContactShadowTexture() {
  const [c, ctx] = makeCanvas(256, 256);
  const g = ctx.createRadialGradient(128, 128, 14, 128, 128, 122);
  g.addColorStop(0, "rgba(0,0,0,0.68)");
  g.addColorStop(0.55, "rgba(0,0,0,0.28)");
  g.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 256, 256);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export function createEnvironmentDomeTexture(env: VREnvironmentId) {
  const [c, ctx] = makeCanvas(1024, 512);
  const grad = ctx.createLinearGradient(0, 0, 0, 512);
  if (env === "mountain") {
    grad.addColorStop(0, "#10233f");
    grad.addColorStop(0.32, "#2f4e74");
    grad.addColorStop(0.49, "#8fa6be");
    grad.addColorStop(0.54, "#d9a97c");
    grad.addColorStop(0.62, "#2a384b");
    grad.addColorStop(1, "#121a26");
  } else if (env === "obsidian") {
    grad.addColorStop(0, "#020307");
    grad.addColorStop(0.5, "#080d18");
    grad.addColorStop(1, "#020307");
  } else {
    grad.addColorStop(0, "#050914");
    grad.addColorStop(0.36, "#0d1a31");
    grad.addColorStop(0.5, "#172d4d");
    grad.addColorStop(0.58, "#0d1526");
    grad.addColorStop(1, "#050810");
  }
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 1024, 512);

  if (env === "mountain") {
    // Soft alpine ridges along the horizon band
    const layers = [
      { yBase: 274, amp: 28, color: "rgba(38, 56, 80, 0.85)", seed: 1.2 },
      { yBase: 288, amp: 22, color: "rgba(24, 36, 54, 0.94)", seed: 3.7 },
    ];
    for (const l of layers) {
      ctx.fillStyle = l.color;
      ctx.beginPath();
      ctx.moveTo(0, 512);
      for (let x = 0; x <= 1024; x += 12) {
        const t = (x / 1024) * Math.PI * 2;
        const h =
          Math.abs(Math.sin(t * 2 + l.seed)) * l.amp +
          Math.sin(t * 5 + l.seed * 2) * (l.amp * 0.35) +
          Math.cos(t * 11 + l.seed) * 4;
        ctx.lineTo(x, l.yBase - h);
      }
      ctx.lineTo(1024, 512);
      ctx.closePath();
      ctx.fill();
    }
    // Warm soft sun glow on horizon
    const sunG = ctx.createRadialGradient(512, 265, 8, 512, 265, 190);
    sunG.addColorStop(0, "rgba(255, 226, 179, 0.55)");
    sunG.addColorStop(0.4, "rgba(245, 180, 120, 0.16)");
    sunG.addColorStop(1, "rgba(245, 180, 120, 0)");
    ctx.fillStyle = sunG;
    ctx.fillRect(0, 0, 1024, 512);
  } else if (env === "studio") {
    // Distant subtle architectural light horizon bar + gentle bokeh glow
    const glow = ctx.createRadialGradient(512, 240, 20, 512, 240, 320);
    glow.addColorStop(0, "rgba(56, 189, 248, 0.15)");
    glow.addColorStop(0.5, "rgba(99, 102, 241, 0.08)");
    glow.addColorStop(1, "rgba(10, 18, 36, 0)");
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, 1024, 512);

    ctx.fillStyle = "rgba(255,255,255,0.4)";
    for (let i = 0; i < 90; i++) {
      const sx = (Math.sin(i * 12.9898) * 43758.5453) % 1;
      const sy = (Math.sin(i * 78.233) * 43758.5453) % 1;
      const px = Math.abs(sx) * 1024;
      const py = Math.abs(sy) * 210;
      ctx.globalAlpha = 0.12 + (i % 5) * 0.07;
      ctx.fillRect(px, py, 1.5, 1.5);
    }
    ctx.globalAlpha = 1;
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.mapping = THREE.EquirectangularReflectionMapping;
  return tex;
}

function roundRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

export function drawSpatialScreen(
  canvas: HTMLCanvasElement,
  data: SpatialScreenData,
  timeSec: number,
) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const w = canvas.width;
  const h = canvas.height;

  ctx.clearRect(0, 0, w, h);

  // Translucent dark obsidian-glass surface
  const bgGrad = ctx.createLinearGradient(0, 0, 0, h);
  bgGrad.addColorStop(0, data.isActive ? "rgba(13, 23, 42, 0.96)" : "rgba(10, 17, 30, 0.92)");
  bgGrad.addColorStop(1, "rgba(6, 10, 20, 0.96)");
  ctx.fillStyle = bgGrad;
  roundRect(ctx, 0, 0, w, h, 26);
  ctx.fill();

  // Subtle top glass sheen highlight
  const sheen = ctx.createLinearGradient(0, 0, 0, 110);
  sheen.addColorStop(0, "rgba(255, 255, 255, 0.08)");
  sheen.addColorStop(1, "rgba(255, 255, 255, 0)");
  ctx.fillStyle = sheen;
  roundRect(ctx, 2, 2, w - 4, 110, 24);
  ctx.fill();

  // Crisp hairline perimeter
  ctx.strokeStyle = data.isActive
    ? "rgba(56, 189, 248, 0.85)"
    : data.isEmpty
      ? "rgba(148, 163, 184, 0.25)"
      : "rgba(255, 255, 255, 0.16)";
  ctx.lineWidth = data.isActive ? 4 : 2;
  roundRect(ctx, 2, 2, w - 4, h - 4, 25);
  ctx.stroke();

  if (data.isEmpty) {
    ctx.strokeStyle = "rgba(148, 163, 184, 0.2)";
    ctx.lineWidth = 2;
    ctx.setLineDash([12, 10]);
    roundRect(ctx, 36, 36, w - 72, h - 72, 18);
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.fillStyle = "rgba(226, 232, 240, 0.72)";
    ctx.font = "600 28px system-ui, -apple-system, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(`MÀN HÌNH ${data.slotIndex + 1}`, w / 2, h / 2 - 14);
    ctx.fillStyle = "rgba(148, 163, 184, 0.7)";
    ctx.font = "400 18px system-ui, -apple-system, sans-serif";
    ctx.fillText("Chưa gắn phiên bot — nhấn để mở", w / 2, h / 2 + 24);
    ctx.textAlign = "left";
    return;
  }

  const sm = statusMeta(data.status);

  // Header bar
  ctx.fillStyle = "rgba(255, 255, 255, 0.04)";
  roundRect(ctx, 18, 18, w - 36, 68, 14);
  ctx.fill();

  // Window index / type label
  ctx.fillStyle = "#f8fafc";
  ctx.font = "700 27px system-ui, -apple-system, sans-serif";
  ctx.fillText(data.title.slice(0, 28), 38, 56);

  ctx.fillStyle = "rgba(148, 163, 184, 0.85)";
  ctx.font = "500 16px ui-monospace, SFMono-Regular, monospace";
  ctx.fillText(`${data.subtitle || "workspace"} · ${data.kind}`, 38, 78);

  // Right status label (unboxed crisp typography)
  ctx.fillStyle = sm.color;
  ctx.font = "700 17px ui-monospace, SFMono-Regular, monospace";
  ctx.textAlign = "right";
  const rightMeta = [data.isPinned ? "PINNED" : "", data.gateCount ? `GATE ${data.gateCount}` : "", sm.label]
    .filter(Boolean)
    .join(" · ");
  ctx.fillText(rightMeta, w - 38, 59);
  ctx.textAlign = "left";

  // Subtle divider
  ctx.fillStyle = "rgba(255, 255, 255, 0.08)";
  ctx.fillRect(28, 102, w - 56, 1.5);

  // Terminal / conversation preview lines
  ctx.font = "400 19px ui-monospace, SFMono-Regular, monospace";
  const maxLines = Math.min(data.bodyLines.length, 8);
  for (let i = 0; i < maxLines; i++) {
    const line = data.bodyLines[i];
    const y = 140 + i * 32;
    ctx.fillStyle =
      i === 0
        ? "#e2e8f0"
        : line.startsWith("$") || line.startsWith(">")
          ? "#38bdf8"
          : "rgba(203, 213, 225, 0.8)";
    ctx.fillText(line.slice(0, 58), 36, y);
  }

  // Live subtle telemetry waveform bar graph at bottom of screen
  const barBaseY = h - 42;
  const barAreaW = w - 260;
  const barCount = 32;
  const step = barAreaW / barCount;
  for (let i = 0; i < barCount; i++) {
    const amp =
      data.status === "working"
        ? 0.25 + 0.72 * Math.abs(Math.sin(timeSec * 2.4 + i * 0.48))
        : data.status === "blocked"
          ? 0.35 + 0.4 * Math.abs(Math.sin(timeSec * 4.0 + i * 0.9))
          : 0.14 + 0.16 * Math.abs(Math.sin(timeSec * 0.8 + i * 0.35));
    const bh = Math.max(5, Math.round(amp * 36));
    ctx.fillStyle = sm.color;
    ctx.globalAlpha = 0.28 + amp * 0.55;
    roundRect(ctx, 36 + i * step, barBaseY - bh, step - 4, bh, 3);
    ctx.fill();
  }
  ctx.globalAlpha = 1;

  // Action affordance text at bottom right
  ctx.fillStyle = data.isActive ? "#7dd3fc" : "rgba(148, 163, 184, 0.78)";
  ctx.font = "600 17px system-ui, -apple-system, sans-serif";
  ctx.textAlign = "right";
  ctx.fillText("Nhấn để mở tương tác →", w - 36, h - 28);
  ctx.textAlign = "left";
}

export function drawWingPanel(
  canvas: HTMLCanvasElement,
  side: "left" | "right",
  data: WingSummaryData,
) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  const grad = ctx.createLinearGradient(0, 0, 0, h);
  grad.addColorStop(0, "rgba(10, 17, 32, 0.94)");
  grad.addColorStop(1, "rgba(6, 10, 19, 0.96)");
  ctx.fillStyle = grad;
  roundRect(ctx, 0, 0, w, h, 24);
  ctx.fill();

  ctx.strokeStyle = "rgba(255, 255, 255, 0.14)";
  ctx.lineWidth = 2;
  roundRect(ctx, 2, 2, w - 4, h - 4, 23);
  ctx.stroke();

  if (side === "left") {
    ctx.fillStyle = "#f8fafc";
    ctx.font = "700 24px system-ui, -apple-system, sans-serif";
    ctx.fillText("Hàng đợi & Cảnh báo", 28, 48);

    ctx.fillStyle = "rgba(148, 163, 184, 0.85)";
    ctx.font = "500 16px ui-monospace, SFMono-Regular, monospace";
    ctx.fillText(`${data.gates.length} gates · ${data.issueCount} vấn đề`, 28, 76);

    ctx.fillStyle = "rgba(255, 255, 255, 0.08)";
    ctx.fillRect(28, 96, w - 56, 1.5);

    if (data.gates.length === 0 && data.issueCount === 0) {
      ctx.fillStyle = "rgba(52, 211, 153, 0.9)";
      ctx.font = "600 20px system-ui, -apple-system, sans-serif";
      ctx.fillText("Hệ thống ổn định", 28, 152);
      ctx.fillStyle = "rgba(148, 163, 184, 0.78)";
      ctx.font = "400 16px system-ui, -apple-system, sans-serif";
      ctx.fillText("Không có gate chờ duyệt.", 28, 182);
    } else {
      const items = data.gates.slice(0, 5);
      items.forEach((g, idx) => {
        const y = 132 + idx * 62;
        ctx.fillStyle = "rgba(245, 158, 11, 0.12)";
        roundRect(ctx, 24, y - 24, w - 48, 52, 10);
        ctx.fill();
        ctx.fillStyle = "#fcd34d";
        ctx.font = "600 16px system-ui, -apple-system, sans-serif";
        ctx.fillText(g.botName || "Gate", 38, y - 4);
        ctx.fillStyle = "#e2e8f0";
        ctx.font = "400 15px system-ui, -apple-system, sans-serif";
        ctx.fillText((g.question || "").slice(0, 38), 38, y + 18);
      });
    }

    ctx.fillStyle = "rgba(125, 211, 252, 0.85)";
    ctx.font = "600 15px system-ui, -apple-system, sans-serif";
    ctx.fillText("Nhấn để mở danh sách Gate & 2D →", 28, h - 26);
  } else {
    ctx.fillStyle = "#f8fafc";
    ctx.font = "700 24px system-ui, -apple-system, sans-serif";
    ctx.fillText("Đội ngũ Agent trực tuyến", 28, 48);

    const activeCount = data.bots.filter((b) => b.status === "working").length;
    ctx.fillStyle = "rgba(148, 163, 184, 0.85)";
    ctx.font = "500 16px ui-monospace, SFMono-Regular, monospace";
    ctx.fillText(`${data.bots.length} bot · ${activeCount} đang chạy`, 28, 76);

    ctx.fillStyle = "rgba(255, 255, 255, 0.08)";
    ctx.fillRect(28, 96, w - 56, 1.5);

    if (data.bots.length === 0) {
      ctx.fillStyle = "rgba(148, 163, 184, 0.78)";
      ctx.font = "400 17px system-ui, -apple-system, sans-serif";
      ctx.fillText("Chưa có bot nào đang kết nối Orca.", 28, 154);
      ctx.font = "400 15px system-ui, -apple-system, sans-serif";
      ctx.fillText("Khởi chạy agent từ Orca hoặc mở chế độ 2D.", 28, 184);
    } else {
      data.bots.slice(0, 6).forEach((b, idx) => {
        const y = 132 + idx * 54;
        const isSel = b.id === data.activeBotId;
        const sm = statusMeta(b.status);
        ctx.fillStyle = isSel ? "rgba(56, 189, 248, 0.16)" : "rgba(255, 255, 255, 0.04)";
        roundRect(ctx, 24, y - 22, w - 48, 44, 10);
        ctx.fill();
        ctx.fillStyle = "#f1f5f9";
        ctx.font = "600 17px system-ui, -apple-system, sans-serif";
        ctx.fillText(b.name.slice(0, 20), 40, y + 6);
        ctx.fillStyle = sm.color;
        ctx.font = "600 14px ui-monospace, SFMono-Regular, monospace";
        ctx.textAlign = "right";
        ctx.fillText(sm.label, w - 40, y + 5);
        ctx.textAlign = "left";
      });
    }

    ctx.fillStyle = "rgba(125, 211, 252, 0.85)";
    ctx.font = "600 15px system-ui, -apple-system, sans-serif";
    ctx.fillText("Nhấn vào màn hình giữa để tương tác →", 28, h - 26);
  }
}
