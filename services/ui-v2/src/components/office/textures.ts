import * as THREE from "three";

export interface OfficeTextures {
  oakFloorMap: THREE.CanvasTexture;
  oakFloorRoughness: THREE.CanvasTexture;
  terrazzoMap: THREE.CanvasTexture;
  terrazzoRoughness: THREE.CanvasTexture;
  walnutMap: THREE.CanvasTexture;
  wallPlasterMap: THREE.CanvasTexture;
  wallSlatMap: THREE.CanvasTexture;
  rugSlateMap: THREE.CanvasTexture;
  rugCreamMap: THREE.CanvasTexture;
  whiteboardMap: THREE.CanvasTexture;
  tvChartMap: THREE.CanvasTexture;
  agentOsSignMap: THREE.CanvasTexture;
  codeScreenMaps: THREE.CanvasTexture[];
  contactShadowMap: THREE.CanvasTexture;
  posterMaps: THREE.CanvasTexture[];
  skyMaps: {
    day: THREE.CanvasTexture;
    sunset: THREE.CanvasTexture;
    night: THREE.CanvasTexture;
  };
  dispose: () => void;
}

function seededRand(seed: number): () => number {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

function makeCanvas(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  const ctx = c.getContext("2d");
  if (!ctx) throw new Error("2D canvas context unavailable");
  return [c, ctx];
}

function configureTexture(
  canvas: HTMLCanvasElement,
  isColor: boolean,
  maxAniso: number,
  repeatX = 1,
  repeatY = 1,
): THREE.CanvasTexture {
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = isColor ? THREE.SRGBColorSpace : THREE.NoColorSpace;
  tex.anisotropy = Math.min(maxAniso, 8);
  if (repeatX !== 1 || repeatY !== 1) {
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(repeatX, repeatY);
  }
  tex.needsUpdate = true;
  return tex;
}

function createOakFloor(maxAniso: number): {
  map: THREE.CanvasTexture;
  roughness: THREE.CanvasTexture;
} {
  const w = 512;
  const h = 512;
  const [c, ctx] = makeCanvas(w, h);
  const [rc, rctx] = makeCanvas(w, h);
  const rand = seededRand(101);

  ctx.fillStyle = "#c9a77d";
  ctx.fillRect(0, 0, w, h);
  rctx.fillStyle = "#a8a8a8";
  rctx.fillRect(0, 0, w, h);

  const planks = 8;
  const plankH = h / planks;

  for (let row = 0; row < planks; row++) {
    const y = row * plankH;
    const offset = (row % 2) * (w * 0.45) + rand() * 80;
    const segments = [0, offset % w, w];
    segments.sort((a, b) => a - b);

    for (let s = 0; s < segments.length - 1; s++) {
      const x0 = segments[s];
      const sw = segments[s + 1] - x0;
      const shade = (rand() - 0.5) * 26;
      const r = Math.round(196 + shade);
      const g = Math.round(158 + shade * 0.85);
      const b = Math.round(114 + shade * 0.65);
      ctx.fillStyle = `rgb(${r},${g},${b})`;
      ctx.fillRect(x0, y, sw, plankH);

      const rough = Math.round(135 + rand() * 48);
      rctx.fillStyle = `rgb(${rough},${rough},${rough})`;
      rctx.fillRect(x0, y, sw, plankH);

      // Subtle wood grain lines
      for (let gLine = 0; gLine < 14; gLine++) {
        const gy = y + rand() * plankH;
        const alpha = 0.04 + rand() * 0.08;
        ctx.strokeStyle =
          rand() > 0.45 ? `rgba(110,72,38,${alpha})` : `rgba(235,208,170,${alpha})`;
        ctx.lineWidth = 0.8 + rand() * 1.4;
        ctx.beginPath();
        ctx.moveTo(x0, gy);
        ctx.bezierCurveTo(
          x0 + sw * 0.33,
          gy + (rand() - 0.5) * 5,
          x0 + sw * 0.66,
          gy + (rand() - 0.5) * 5,
          x0 + sw,
          gy + (rand() - 0.5) * 3,
        );
        ctx.stroke();
      }

      // Plank seams
      ctx.strokeStyle = "rgba(80,52,28,0.28)";
      ctx.lineWidth = 2;
      ctx.strokeRect(x0 + 0.5, y + 0.5, sw - 1, plankH - 1);

      rctx.strokeStyle = "rgb(230,230,230)";
      rctx.lineWidth = 2;
      rctx.strokeRect(x0 + 0.5, y + 0.5, sw - 1, plankH - 1);
    }
  }

  return {
    map: configureTexture(c, true, maxAniso, 4, 3),
    roughness: configureTexture(rc, false, maxAniso, 4, 3),
  };
}

function createTerrazzo(maxAniso: number): {
  map: THREE.CanvasTexture;
  roughness: THREE.CanvasTexture;
} {
  const size = 512;
  const [c, ctx] = makeCanvas(size, size);
  const [rc, rctx] = makeCanvas(size, size);
  const rand = seededRand(202);

  ctx.fillStyle = "#e3e0d8";
  ctx.fillRect(0, 0, size, size);
  rctx.fillStyle = "#b5b5b5";
  rctx.fillRect(0, 0, size, size);

  // Subtle tile grid
  ctx.strokeStyle = "rgba(120,118,112,0.16)";
  ctx.lineWidth = 2;
  for (let i = 0; i <= 2; i++) {
    const p = (i * size) / 2;
    ctx.beginPath();
    ctx.moveTo(p, 0);
    ctx.lineTo(p, size);
    ctx.moveTo(0, p);
    ctx.lineTo(size, p);
    ctx.stroke();
  }

  const chipColors = ["#c4bdb2", "#8e969d", "#d19b7a", "#7f8f82", "#b3b0a6", "#f2efe9"];
  for (let i = 0; i < 650; i++) {
    const x = rand() * size;
    const y = rand() * size;
    const rad = 2 + rand() * 5.5;
    const pts = 4 + Math.floor(rand() * 3);
    ctx.fillStyle = chipColors[Math.floor(rand() * chipColors.length)];
    ctx.beginPath();
    for (let p = 0; p < pts; p++) {
      const ang = (p / pts) * Math.PI * 2 + rand() * 0.6;
      const rr = rad * (0.6 + rand() * 0.5);
      const px = x + Math.cos(ang) * rr;
      const py = y + Math.sin(ang) * rr;
      if (p === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.closePath();
    ctx.fill();

    const rv = Math.round(90 + rand() * 50);
    rctx.fillStyle = `rgb(${rv},${rv},${rv})`;
    rctx.beginPath();
    rctx.arc(x, y, rad, 0, Math.PI * 2);
    rctx.fill();
  }

  return {
    map: configureTexture(c, true, maxAniso, 3, 2),
    roughness: configureTexture(rc, false, maxAniso, 3, 2),
  };
}

function createWalnut(maxAniso: number): THREE.CanvasTexture {
  const [c, ctx] = makeCanvas(512, 256);
  const rand = seededRand(303);
  ctx.fillStyle = "#5c3e2b";
  ctx.fillRect(0, 0, 512, 256);
  for (let i = 0; i < 95; i++) {
    const y = rand() * 256;
    ctx.strokeStyle =
      rand() > 0.4 ? "rgba(42,25,16,0.22)" : "rgba(128,88,58,0.16)";
    ctx.lineWidth = 1 + rand() * 3;
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.bezierCurveTo(
      170,
      y + (rand() - 0.5) * 16,
      340,
      y + (rand() - 0.5) * 16,
      512,
      y + (rand() - 0.5) * 10,
    );
    ctx.stroke();
  }
  return configureTexture(c, true, maxAniso, 2, 1);
}

function createWallPlaster(maxAniso: number): THREE.CanvasTexture {
  const [c, ctx] = makeCanvas(256, 256);
  const rand = seededRand(404);
  ctx.fillStyle = "#e8e4dc";
  ctx.fillRect(0, 0, 256, 256);
  for (let i = 0; i < 2400; i++) {
    const x = rand() * 256;
    const y = rand() * 256;
    const v = 220 + Math.floor(rand() * 28);
    ctx.fillStyle = `rgba(${v},${v - 3},${v - 8},0.22)`;
    ctx.fillRect(x, y, 2 + rand() * 3, 2 + rand() * 3);
  }
  return configureTexture(c, true, maxAniso, 4, 2);
}

function createWallSlats(maxAniso: number): THREE.CanvasTexture {
  const [c, ctx] = makeCanvas(512, 512);
  ctx.fillStyle = "#26282e"; // dark acoustic felt backing
  ctx.fillRect(0, 0, 512, 512);
  const slats = 16;
  const step = 512 / slats;
  const rand = seededRand(505);
  for (let i = 0; i < slats; i++) {
    const x = i * step + step * 0.16;
    const sw = step * 0.68;
    const grad = ctx.createLinearGradient(x, 0, x + sw, 0);
    const tone = Math.round((rand() - 0.5) * 16);
    grad.addColorStop(0, `rgb(${136 + tone},${96 + tone},${64 + tone})`);
    grad.addColorStop(0.5, `rgb(${176 + tone},${128 + tone},${86 + tone})`);
    grad.addColorStop(1, `rgb(${120 + tone},${84 + tone},${56 + tone})`);
    ctx.fillStyle = grad;
    ctx.fillRect(x, 0, sw, 512);
  }
  return configureTexture(c, true, maxAniso, 2, 1);
}

function createRugTexture(baseHex: string, stripeHex: string, maxAniso: number, seed: number): THREE.CanvasTexture {
  const [c, ctx] = makeCanvas(256, 256);
  const rand = seededRand(seed);
  ctx.fillStyle = baseHex;
  ctx.fillRect(0, 0, 256, 256);

  // Subtle woven lines
  for (let y = 0; y < 256; y += 4) {
    ctx.fillStyle = rand() > 0.5 ? "rgba(255,255,255,0.035)" : "rgba(0,0,0,0.04)";
    ctx.fillRect(0, y, 256, 2);
  }
  for (let x = 0; x < 256; x += 6) {
    ctx.fillStyle = rand() > 0.5 ? "rgba(255,255,255,0.025)" : "rgba(0,0,0,0.03)";
    ctx.fillRect(x, 0, 2, 256);
  }
  // Minimal architectural border
  ctx.strokeStyle = stripeHex;
  ctx.lineWidth = 6;
  ctx.strokeRect(12, 12, 232, 232);
  return configureTexture(c, true, maxAniso, 1, 1);
}

function createWhiteboard(maxAniso: number): THREE.CanvasTexture {
  const [c, ctx] = makeCanvas(1024, 512);
  ctx.fillStyle = "#f7f9fc";
  ctx.fillRect(0, 0, 1024, 512);

  // Header bar
  ctx.fillStyle = "#1e293b";
  ctx.fillRect(0, 0, 1024, 62);
  ctx.fillStyle = "#f8fafc";
  ctx.font = "bold 28px system-ui, sans-serif";
  ctx.fillText("SPRINT 14  •  AGENTOS VIRTUAL OFFICE ROADMAP", 34, 41);

  const cols = ["CẦN LÀM", "ĐANG XỬ LÝ", "HOÀN THÀNH"];
  const colColors = ["#64748b", "#0284c7", "#059669"];
  const cw = 310;
  for (let i = 0; i < 3; i++) {
    const x = 30 + i * (cw + 18);
    ctx.fillStyle = "#edf2f7";
    ctx.fillRect(x, 86, cw, 396);
    ctx.fillStyle = colColors[i];
    ctx.fillRect(x, 86, cw, 8);
    ctx.font = "bold 20px system-ui, sans-serif";
    ctx.fillText(cols[i], x + 16, 124);
  }

  // Sticky notes
  const notes = [
    { x: 48, y: 146, c: "#fef08a", t: "API Metrics\nv2.4" },
    { x: 186, y: 152, c: "#fed7aa", t: "Bot Queue\nFilter" },
    { x: 48, y: 268, c: "#e9d5ff", t: "UI Polish\nDock" },
    { x: 376, y: 146, c: "#bae6fd", t: "3D Office\nScene" },
    { x: 516, y: 152, c: "#fde68a", t: "Orca Live\nSync" },
    { x: 382, y: 274, c: "#bbf7d0", t: "Camera\nPresets" },
    { x: 704, y: 148, c: "#a7f3d0", t: "Worktree\nSelect ✓" },
    { x: 842, y: 148, c: "#bbf7d0", t: "Model\nPicker ✓" },
    { x: 704, y: 268, c: "#bfdbfe", t: "Live Bots\nParity ✓" },
  ];
  for (const n of notes) {
    ctx.fillStyle = "rgba(15,23,42,0.12)";
    ctx.fillRect(n.x + 4, n.y + 5, 118, 92);
    ctx.fillStyle = n.c;
    ctx.fillRect(n.x, n.y, 118, 92);
    ctx.fillStyle = "#1e293b";
    ctx.font = "bold 16px system-ui, sans-serif";
    const lines = n.t.split("\n");
    lines.forEach((line, idx) => ctx.fillText(line, n.x + 12, n.y + 34 + idx * 24));
  }

  // Hand-drawn connector arrow
  ctx.strokeStyle = "#0ea5e9";
  ctx.lineWidth = 4;
  ctx.beginPath();
  ctx.moveTo(310, 415);
  ctx.quadraticCurveTo(510, 390, 680, 430);
  ctx.stroke();

  return configureTexture(c, true, maxAniso, 1, 1);
}

function createTvChart(maxAniso: number): THREE.CanvasTexture {
  const [c, ctx] = makeCanvas(1024, 576);
  const bg = ctx.createLinearGradient(0, 0, 1024, 576);
  bg.addColorStop(0, "#0f172a");
  bg.addColorStop(1, "#1e293b");
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, 1024, 576);

  ctx.fillStyle = "#38bdf8";
  ctx.font = "bold 28px system-ui, sans-serif";
  ctx.fillText("AGENTOS  •  HIỆU SUẤT ĐỘI NGŨ", 52, 68);
  ctx.fillStyle = "#94a3b8";
  ctx.font = "20px system-ui, sans-serif";
  ctx.fillText("Release Q4  —  99.4% Uptime", 52, 102);

  // Metric cards
  const metrics = [
    { label: "Nhân sự online", val: "10/10", col: "#34d399" },
    { label: "PR đã merge", val: "42", col: "#38bdf8" },
    { label: "Tickets mở", val: "7", col: "#fbbf24" },
  ];
  metrics.forEach((m, i) => {
    const mx = 52 + i * 314;
    ctx.fillStyle = "rgba(30,41,59,0.9)";
    ctx.fillRect(mx, 134, 290, 110);
    ctx.fillStyle = m.col;
    ctx.fillRect(mx, 134, 6, 110);
    ctx.fillStyle = "#94a3b8";
    ctx.font = "20px system-ui, sans-serif";
    ctx.fillText(m.label, mx + 24, 174);
    ctx.fillStyle = "#f8fafc";
    ctx.font = "bold 42px system-ui, sans-serif";
    ctx.fillText(m.val, mx + 24, 224);
  });

  // Bar chart
  ctx.strokeStyle = "rgba(148,163,184,0.2)";
  ctx.lineWidth = 2;
  for (let i = 0; i < 4; i++) {
    const y = 300 + i * 62;
    ctx.beginPath();
    ctx.moveTo(52, y);
    ctx.lineTo(970, y);
    ctx.stroke();
  }
  const bars = [120, 185, 160, 220, 195, 240, 210, 260];
  bars.forEach((bh, i) => {
    const bx = 86 + i * 108;
    const by = 486 - bh;
    const g = ctx.createLinearGradient(0, by, 0, 486);
    g.addColorStop(0, i === bars.length - 1 ? "#34d399" : "#38bdf8");
    g.addColorStop(1, i === bars.length - 1 ? "#047857" : "#0369a1");
    ctx.fillStyle = g;
    ctx.fillRect(bx, by, 58, bh);
  });

  ctx.fillStyle = "#94a3b8";
  ctx.font = "18px system-ui, sans-serif";
  ["T2", "T3", "T4", "T5", "T6", "T7", "CN", "NAY"].forEach((d, i) => {
    ctx.fillText(d, 100 + i * 108, 520);
  });

  return configureTexture(c, true, maxAniso, 1, 1);
}

function createAgentOsSign(maxAniso: number): THREE.CanvasTexture {
  const [c, ctx] = makeCanvas(1024, 256);
  ctx.fillStyle = "#161b26";
  ctx.fillRect(0, 0, 1024, 256);
  ctx.strokeStyle = "#38bdf8";
  ctx.lineWidth = 6;
  ctx.strokeRect(16, 16, 992, 224);

  // Geometric emblem
  ctx.fillStyle = "#38bdf8";
  ctx.beginPath();
  ctx.moveTo(92, 128);
  ctx.lineTo(132, 72);
  ctx.lineTo(172, 128);
  ctx.lineTo(132, 184);
  ctx.closePath();
  ctx.fill();
  ctx.fillStyle = "#161b26";
  ctx.beginPath();
  ctx.arc(132, 128, 18, 0, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = "#f1f5f9";
  ctx.font = "bold 92px system-ui, sans-serif";
  ctx.fillText("AgentOS", 216, 148);
  ctx.fillStyle = "#7dd3fc";
  ctx.font = "28px system-ui, sans-serif";
  ctx.fillText("VIRTUAL WORKSPACE  •  ENGINEERING STUDIO", 220, 194);

  return configureTexture(c, true, maxAniso, 1, 1);
}

function createCodeScreen(variant: number, maxAniso: number): THREE.CanvasTexture {
  const [c, ctx] = makeCanvas(512, 320);
  const palettes = [
    { bg: "#0f172a", bar: "#1e293b", accent: "#38bdf8", kw: "#c084fc", str: "#34d399", fn: "#fbbf24" },
    { bg: "#111827", bar: "#1f2937", accent: "#10b981", kw: "#f472b6", str: "#60a5fa", fn: "#fb923c" },
    { bg: "#18181b", bar: "#27272a", accent: "#a78bfa", kw: "#38bdf8", str: "#a3e635", fn: "#fb7185" },
  ];
  const p = palettes[variant % palettes.length];
  const rand = seededRand(800 + variant * 17);

  ctx.fillStyle = p.bg;
  ctx.fillRect(0, 0, 512, 320);
  // Top window bar
  ctx.fillStyle = p.bar;
  ctx.fillRect(0, 0, 512, 26);
  ["#f87171", "#fbbf24", "#34d399"].forEach((dc, i) => {
    ctx.fillStyle = dc;
    ctx.beginPath();
    ctx.arc(16 + i * 16, 13, 4.5, 0, Math.PI * 2);
    ctx.fill();
  });

  if (variant % 3 === 2) {
    // Dashboard layout
    ctx.fillStyle = p.bar;
    ctx.fillRect(14, 42, 150, 260);
    ctx.fillStyle = p.accent;
    ctx.fillRect(28, 60, 90, 12);
    for (let i = 0; i < 6; i++) {
      ctx.fillStyle = "#52525b";
      ctx.fillRect(28, 92 + i * 28, 110 - rand() * 35, 10);
    }
    ctx.fillStyle = p.bar;
    ctx.fillRect(180, 42, 316, 124);
    ctx.strokeStyle = p.accent;
    ctx.lineWidth = 4;
    ctx.beginPath();
    for (let x = 0; x <= 10; x++) {
      const px = 200 + x * 28;
      const py = 140 - Math.sin(x * 0.7 + variant) * 26 - x * 4 - rand() * 14;
      if (x === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.stroke();
    ctx.fillStyle = p.bar;
    ctx.fillRect(180, 180, 150, 122);
    ctx.fillRect(346, 180, 150, 122);
    ctx.fillStyle = p.str;
    ctx.fillRect(202, 238, 100, 14);
    ctx.fillStyle = p.fn;
    ctx.fillRect(368, 224, 96, 14);
  } else {
    // Code editor lines + sidebar
    ctx.fillStyle = p.bar;
    ctx.fillRect(0, 26, 74, 294);
    for (let row = 0; row < 15; row++) {
      const y = 46 + row * 18;
      const indent = (row % 4 === 0 ? 0 : (row % 3) * 18) + 92;
      let cx = indent;
      const segs = 2 + Math.floor(rand() * 3);
      for (let s = 0; s < segs; s++) {
        const segW = 24 + rand() * 76;
        if (cx + segW > 490) break;
        const colors = [p.kw, p.str, p.fn, "#cbd5e1", p.accent];
        ctx.fillStyle = colors[Math.floor(rand() * colors.length)];
        ctx.fillRect(cx, y, segW, 8);
        cx += segW + 10;
      }
    }
  }

  return configureTexture(c, true, maxAniso, 1, 1);
}

function createContactShadow(maxAniso: number): THREE.CanvasTexture {
  const size = 128;
  const [c, ctx] = makeCanvas(size, size);
  const grad = ctx.createRadialGradient(size / 2, size / 2, 4, size / 2, size / 2, size / 2);
  grad.addColorStop(0, "rgba(18,22,30,0.42)");
  grad.addColorStop(0.55, "rgba(18,22,30,0.16)");
  grad.addColorStop(1, "rgba(18,22,30,0)");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, size, size);
  const tex = new THREE.CanvasTexture(c);
  tex.anisotropy = Math.min(maxAniso, 4);
  tex.needsUpdate = true;
  return tex;
}

function createPoster(variant: number, maxAniso: number): THREE.CanvasTexture {
  const [c, ctx] = makeCanvas(256, 320);
  if (variant === 0) {
    ctx.fillStyle = "#f2ebe1";
    ctx.fillRect(0, 0, 256, 320);
    ctx.fillStyle = "#c86d51";
    ctx.beginPath();
    ctx.arc(128, 130, 68, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#2d4c4a";
    ctx.fillRect(46, 178, 164, 96);
    ctx.fillStyle = "#e8c87a";
    ctx.beginPath();
    ctx.arc(166, 210, 24, 0, Math.PI * 2);
    ctx.fill();
  } else {
    ctx.fillStyle = "#1f2937";
    ctx.fillRect(0, 0, 256, 320);
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 6;
    for (let i = 0; i < 4; i++) {
      ctx.beginPath();
      ctx.arc(128, 160, 24 + i * 24, 0, Math.PI * 1.45 + i * 0.3);
      ctx.stroke();
    }
    ctx.fillStyle = "#f8fafc";
    ctx.font = "bold 20px system-ui, sans-serif";
    ctx.fillText("BUILD • SHIP", 62, 286);
  }
  return configureTexture(c, true, maxAniso, 1, 1);
}

function createSkyBackdrop(
  topColor: string,
  midColor: string,
  horizonColor: string,
  cityColor: string,
  windowColor: string | null,
  maxAniso: number,
  seed: number,
): THREE.CanvasTexture {
  const [c, ctx] = makeCanvas(1024, 512);
  const grad = ctx.createLinearGradient(0, 0, 0, 512);
  grad.addColorStop(0, topColor);
  grad.addColorStop(0.58, midColor);
  grad.addColorStop(1, horizonColor);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 1024, 512);

  // Distant soft skyline silhouette
  const rand = seededRand(seed);
  let x = 0;
  while (x < 1024) {
    const bw = 34 + rand() * 68;
    const bh = 90 + rand() * 210;
    const by = 512 - bh;
    ctx.fillStyle = cityColor;
    ctx.fillRect(x, by, bw - 2, bh);

    if (windowColor) {
      ctx.fillStyle = windowColor;
      for (let wy = by + 16; wy < 496; wy += 18) {
        for (let wx = x + 8; wx < x + bw - 12; wx += 14) {
          if (rand() > 0.55) {
            ctx.fillRect(wx, wy, 7, 10);
          }
        }
      }
    }
    x += bw;
  }

  return configureTexture(c, true, maxAniso, 1, 1);
}

export function createOfficeTextures(renderer: THREE.WebGLRenderer): OfficeTextures {
  const maxAniso = renderer.capabilities.getMaxAnisotropy();
  const oak = createOakFloor(maxAniso);
  const terrazzo = createTerrazzo(maxAniso);
  const walnutMap = createWalnut(maxAniso);
  const wallPlasterMap = createWallPlaster(maxAniso);
  const wallSlatMap = createWallSlats(maxAniso);
  const rugSlateMap = createRugTexture("#465568", "#657992", maxAniso, 601);
  const rugCreamMap = createRugTexture("#cfc5b4", "#b5a68e", maxAniso, 602);
  const whiteboardMap = createWhiteboard(maxAniso);
  const tvChartMap = createTvChart(maxAniso);
  const agentOsSignMap = createAgentOsSign(maxAniso);
  const codeScreenMaps = [0, 1, 2, 3, 4, 5].map((i) => createCodeScreen(i, maxAniso));
  const contactShadowMap = createContactShadow(maxAniso);
  const posterMaps = [createPoster(0, maxAniso), createPoster(1, maxAniso)];
  const skyMaps = {
    day: createSkyBackdrop("#7cb5ec", "#c4dff6", "#edf4fa", "#a8b8c9", "rgba(255,255,255,0.45)", maxAniso, 901),
    sunset: createSkyBackdrop("#3c4073", "#d47d62", "#f6be8a", "#5c4a61", "rgba(255,214,153,0.7)", maxAniso, 902),
    night: createSkyBackdrop("#0b1224", "#15213d", "#243456", "#0e1526", "rgba(253,224,132,0.72)", maxAniso, 903),
  };

  const all: THREE.Texture[] = [
    oak.map,
    oak.roughness,
    terrazzo.map,
    terrazzo.roughness,
    walnutMap,
    wallPlasterMap,
    wallSlatMap,
    rugSlateMap,
    rugCreamMap,
    whiteboardMap,
    tvChartMap,
    agentOsSignMap,
    ...codeScreenMaps,
    contactShadowMap,
    ...posterMaps,
    skyMaps.day,
    skyMaps.sunset,
    skyMaps.night,
  ];

  return {
    oakFloorMap: oak.map,
    oakFloorRoughness: oak.roughness,
    terrazzoMap: terrazzo.map,
    terrazzoRoughness: terrazzo.roughness,
    walnutMap,
    wallPlasterMap,
    wallSlatMap,
    rugSlateMap,
    rugCreamMap,
    whiteboardMap,
    tvChartMap,
    agentOsSignMap,
    codeScreenMaps,
    contactShadowMap,
    posterMaps,
    skyMaps,
    dispose: () => {
      all.forEach((t) => t.dispose());
    },
  };
}
