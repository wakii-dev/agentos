import * as THREE from "three";
import type { OfficeTextures } from "./textures";

export interface MaterialPalette {
  oakDesk: THREE.MeshStandardMaterial;
  walnut: THREE.MeshStandardMaterial;
  darkSteel: THREE.MeshStandardMaterial;
  brushedAlum: THREE.MeshStandardMaterial;
  matteWhite: THREE.MeshStandardMaterial;
  matteCharcoal: THREE.MeshStandardMaterial;
  chairFabric: THREE.MeshStandardMaterial;
  glassTint: THREE.MeshPhysicalMaterial;
  feltDivider: THREE.MeshStandardMaterial;
  ceramicCream: THREE.MeshStandardMaterial;
  ceramicTerracotta: THREE.MeshStandardMaterial;
  soil: THREE.MeshStandardMaterial;
  leafDark: THREE.MeshStandardMaterial;
  leafBright: THREE.MeshStandardMaterial;
  sofaSage: THREE.MeshStandardMaterial;
  sofaCushion: THREE.MeshStandardMaterial;
  lampGlow: THREE.MeshStandardMaterial;
  pendantGlow: THREE.MeshStandardMaterial;
  ledCyan: THREE.MeshStandardMaterial;
  ledEmerald: THREE.MeshStandardMaterial;
  ledAmber: THREE.MeshStandardMaterial;
  contactShadow: THREE.MeshBasicMaterial;
  dispose: () => void;
}

export function createMaterialPalette(textures: OfficeTextures): MaterialPalette {
  const oakDesk = new THREE.MeshStandardMaterial({
    map: textures.oakFloorMap,
    color: 0xf4dfc2,
    roughness: 0.56,
    metalness: 0.04,
  });
  const walnut = new THREE.MeshStandardMaterial({
    map: textures.walnutMap,
    roughness: 0.46,
    metalness: 0.06,
  });
  const darkSteel = new THREE.MeshStandardMaterial({
    color: 0x262b34,
    roughness: 0.36,
    metalness: 0.72,
  });
  const brushedAlum = new THREE.MeshStandardMaterial({
    color: 0x9aa3ad,
    roughness: 0.28,
    metalness: 0.82,
  });
  const matteWhite = new THREE.MeshStandardMaterial({
    color: 0xf1efe9,
    roughness: 0.78,
    metalness: 0.02,
  });
  const matteCharcoal = new THREE.MeshStandardMaterial({
    color: 0x1e222a,
    roughness: 0.65,
    metalness: 0.14,
  });
  const chairFabric = new THREE.MeshStandardMaterial({
    color: 0x3b4452,
    roughness: 0.88,
    metalness: 0.02,
  });
  const glassTint = new THREE.MeshPhysicalMaterial({
    color: 0xcfe8f7,
    transparent: true,
    opacity: 0.2,
    roughness: 0.08,
    metalness: 0.05,
    depthWrite: false,
    side: THREE.DoubleSide,
  });
  const feltDivider = new THREE.MeshStandardMaterial({
    color: 0x5c6d7e,
    roughness: 0.94,
    metalness: 0.0,
  });
  const ceramicCream = new THREE.MeshStandardMaterial({
    color: 0xeae3d5,
    roughness: 0.38,
    metalness: 0.04,
  });
  const ceramicTerracotta = new THREE.MeshStandardMaterial({
    color: 0xb86f52,
    roughness: 0.76,
    metalness: 0.02,
  });
  const soil = new THREE.MeshStandardMaterial({
    color: 0x382b22,
    roughness: 0.96,
    metalness: 0.0,
  });
  const leafDark = new THREE.MeshStandardMaterial({
    color: 0x3a6b48,
    roughness: 0.64,
    metalness: 0.02,
    side: THREE.DoubleSide,
  });
  const leafBright = new THREE.MeshStandardMaterial({
    color: 0x528f5c,
    roughness: 0.58,
    metalness: 0.02,
    side: THREE.DoubleSide,
  });
  const sofaSage = new THREE.MeshStandardMaterial({
    color: 0x6f8b7c,
    roughness: 0.92,
    metalness: 0.0,
  });
  const sofaCushion = new THREE.MeshStandardMaterial({
    color: 0xd9a86c,
    roughness: 0.88,
    metalness: 0.0,
  });
  const lampGlow = new THREE.MeshStandardMaterial({
    color: 0xfff3d4,
    emissive: 0xffc978,
    emissiveIntensity: 0.8,
    roughness: 0.4,
  });
  const pendantGlow = new THREE.MeshStandardMaterial({
    color: 0xfff8ea,
    emissive: 0xffdfa8,
    emissiveIntensity: 0.55,
    roughness: 0.35,
  });
  const ledCyan = new THREE.MeshStandardMaterial({
    color: 0x38bdf8,
    emissive: 0x38bdf8,
    emissiveIntensity: 1.1,
    roughness: 0.3,
  });
  const ledEmerald = new THREE.MeshStandardMaterial({
    color: 0x34d399,
    emissive: 0x34d399,
    emissiveIntensity: 1.0,
    roughness: 0.3,
  });
  const ledAmber = new THREE.MeshStandardMaterial({
    color: 0xfbbf24,
    emissive: 0xfbbf24,
    emissiveIntensity: 0.95,
    roughness: 0.3,
  });
  const contactShadow = new THREE.MeshBasicMaterial({
    map: textures.contactShadowMap,
    transparent: true,
    depthWrite: false,
    opacity: 0.72,
    polygonOffset: true,
    polygonOffsetFactor: -4,
    polygonOffsetUnits: -4,
  });

  const all: THREE.Material[] = [
    oakDesk,
    walnut,
    darkSteel,
    brushedAlum,
    matteWhite,
    matteCharcoal,
    chairFabric,
    glassTint,
    feltDivider,
    ceramicCream,
    ceramicTerracotta,
    soil,
    leafDark,
    leafBright,
    sofaSage,
    sofaCushion,
    lampGlow,
    pendantGlow,
    ledCyan,
    ledEmerald,
    ledAmber,
    contactShadow,
  ];

  return {
    oakDesk,
    walnut,
    darkSteel,
    brushedAlum,
    matteWhite,
    matteCharcoal,
    chairFabric,
    glassTint,
    feltDivider,
    ceramicCream,
    ceramicTerracotta,
    soil,
    leafDark,
    leafBright,
    sofaSage,
    sofaCushion,
    lampGlow,
    pendantGlow,
    ledCyan,
    ledEmerald,
    ledAmber,
    contactShadow,
    dispose: () => {
      all.forEach((m) => m.dispose());
    },
  };
}

function setShadow(obj: THREE.Object3D, cast: boolean, receive = true) {
  obj.traverse((child) => {
    if ((child as THREE.Mesh).isMesh) {
      const m = child as THREE.Mesh;
      if (m.userData.noShadow) return;
      m.castShadow = cast;
      m.receiveShadow = receive;
    }
  });
}

export function addContactShadow(
  parent: THREE.Group,
  mats: MaterialPalette,
  w: number,
  d: number,
  y = 0.024,
): THREE.Mesh {
  const geo = new THREE.PlaneGeometry(w, d);
  const mesh = new THREE.Mesh(geo, mats.contactShadow);
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.y = y;
  mesh.userData.noShadow = true;
  mesh.renderOrder = 1;
  parent.add(mesh);
  return mesh;
}

export function buildOfficeChair(
  mats: MaterialPalette,
  accentColor = 0x3b4452,
  allowShadow = true,
): THREE.Group {
  const g = new THREE.Group();
  const cushionMat = new THREE.MeshStandardMaterial({
    color: accentColor,
    roughness: 0.84,
    metalness: 0.04,
  });

  // 5-star wheeled base
  const hub = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.07, 10), mats.darkSteel);
  hub.position.y = 0.09;
  g.add(hub);

  const armGeo = new THREE.BoxGeometry(0.036, 0.03, 0.28);
  const wheelGeo = new THREE.CylinderGeometry(0.028, 0.028, 0.026, 10);
  wheelGeo.rotateZ(Math.PI / 2);
  for (let i = 0; i < 5; i++) {
    const ang = (i / 5) * Math.PI * 2;
    const arm = new THREE.Mesh(armGeo, mats.darkSteel);
    arm.position.set(Math.sin(ang) * 0.14, 0.07, Math.cos(ang) * 0.14);
    arm.rotation.y = ang;
    arm.rotation.x = 0.12;
    g.add(arm);

    const w = new THREE.Mesh(wheelGeo, mats.matteCharcoal);
    w.position.set(Math.sin(ang) * 0.26, 0.028, Math.cos(ang) * 0.26);
    g.add(w);
  }

  // Hydraulic cylinder
  const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.028, 0.034, 0.34, 12), mats.brushedAlum);
  stem.position.y = 0.26;
  g.add(stem);

  // Seat base & cushion
  const seatPan = new THREE.Mesh(new THREE.BoxGeometry(0.46, 0.04, 0.44), mats.darkSteel);
  seatPan.position.y = 0.42;
  g.add(seatPan);
  const seat = new THREE.Mesh(new THREE.BoxGeometry(0.48, 0.065, 0.46), cushionMat);
  seat.position.y = 0.465;
  g.add(seat);

  // Backrest frame & cushion (at -Z)
  const spine = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.44, 0.04), mats.darkSteel);
  spine.position.set(0, 0.66, -0.22);
  spine.rotation.x = -0.1;
  g.add(spine);

  const back = new THREE.Mesh(new THREE.BoxGeometry(0.44, 0.48, 0.055), cushionMat);
  back.position.set(0, 0.78, -0.21);
  back.rotation.x = -0.1;
  g.add(back);

  // Armrests
  for (const side of [-1, 1]) {
    const post = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.19, 0.04), mats.darkSteel);
    post.position.set(side * 0.25, 0.56, -0.02);
    g.add(post);
    const pad = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.028, 0.24), mats.matteCharcoal);
    pad.position.set(side * 0.25, 0.66, 0.0);
    g.add(pad);
  }

  addContactShadow(g, mats, 0.72, 0.72);
  setShadow(g, allowShadow, true);
  return g;
}

export function buildMeetingChair(mats: MaterialPalette, allowShadow = true): THREE.Group {
  const g = new THREE.Group();
  const seatMat = new THREE.MeshStandardMaterial({
    color: 0xc2c7ce,
    roughness: 0.72,
    metalness: 0.04,
  });

  // 4 splayed oak/steel legs
  const legGeo = new THREE.CylinderGeometry(0.018, 0.013, 0.44, 8);
  const coords = [
    [-0.17, -0.17, 0.1, -0.1],
    [0.17, -0.17, 0.1, 0.1],
    [-0.17, 0.17, -0.1, -0.1],
    [0.17, 0.17, -0.1, 0.1],
  ];
  for (const [lx, lz, rx, rz] of coords) {
    const leg = new THREE.Mesh(legGeo, mats.darkSteel);
    leg.position.set(lx, 0.22, lz);
    leg.rotation.set(rx, 0, rz);
    g.add(leg);
  }

  const seat = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.05, 0.42), seatMat);
  seat.position.y = 0.45;
  g.add(seat);

  const back = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.34, 0.045), seatMat);
  back.position.set(0, 0.66, -0.19);
  back.rotation.x = -0.12;
  g.add(back);

  addContactShadow(g, mats, 0.6, 0.6);
  setShadow(g, allowShadow, true);
  return g;
}

export function buildWorkstationDesk(
  mats: MaterialPalette,
  screenMapA: THREE.CanvasTexture,
  screenMapB: THREE.CanvasTexture,
  allowShadow = true,
  hasLamp = true,
): THREE.Group {
  const g = new THREE.Group();
  const w = 1.72;
  const d = 0.84;
  const topY = 0.74;

  // Tabletop with dark steel frame edge
  const top = new THREE.Mesh(new THREE.BoxGeometry(w, 0.04, d), mats.oakDesk);
  top.position.y = topY;
  g.add(top);

  const frame = new THREE.Mesh(new THREE.BoxGeometry(w - 0.1, 0.036, d - 0.12), mats.darkSteel);
  frame.position.y = topY - 0.036;
  g.add(frame);

  // Two trestle steel leg frames + crossbar
  for (const sx of [-0.74, 0.74]) {
    for (const sz of [-0.32, 0.32]) {
      const leg = new THREE.Mesh(new THREE.BoxGeometry(0.045, topY - 0.04, 0.045), mats.darkSteel);
      leg.position.set(sx, (topY - 0.04) / 2, sz);
      g.add(leg);
    }
    const foot = new THREE.Mesh(new THREE.BoxGeometry(0.055, 0.025, 0.72), mats.darkSteel);
    foot.position.set(sx, 0.0125, 0);
    g.add(foot);
  }
  const crossbar = new THREE.Mesh(new THREE.BoxGeometry(1.48, 0.038, 0.038), mats.darkSteel);
  crossbar.position.set(0, 0.24, 0.24);
  g.add(crossbar);

  // Dual monitors (pushed toward +Z edge, screens facing -Z toward seated user)
  const monStandBase = new THREE.Mesh(new THREE.BoxGeometry(0.32, 0.016, 0.16), mats.brushedAlum);
  monStandBase.position.set(0, topY + 0.028, 0.22);
  g.add(monStandBase);
  const monPole = new THREE.Mesh(new THREE.CylinderGeometry(0.018, 0.02, 0.3, 10), mats.darkSteel);
  monPole.position.set(0, topY + 0.17, 0.25);
  g.add(monPole);

  const buildMon = (ox: number, rotY: number, map: THREE.CanvasTexture) => {
    const mg = new THREE.Group();
    mg.position.set(ox, topY + 0.31, 0.21);
    mg.rotation.y = rotY;
    const body = new THREE.Mesh(new THREE.BoxGeometry(0.54, 0.33, 0.024), mats.matteCharcoal);
    mg.add(body);
    const scrMat = new THREE.MeshStandardMaterial({
      map,
      emissiveMap: map,
      emissive: 0xffffff,
      emissiveIntensity: 0.55,
      roughness: 0.22,
      metalness: 0.05,
    });
    const screen = new THREE.Mesh(new THREE.PlaneGeometry(0.505, 0.295), scrMat);
    screen.position.z = -0.013;
    screen.rotation.y = Math.PI;
    mg.add(screen);
    g.add(mg);
  };
  buildMon(-0.29, -0.14, screenMapA);
  buildMon(0.29, 0.14, screenMapB);

  // Desk mat + keyboard + mouse
  const pad = new THREE.Mesh(new THREE.BoxGeometry(0.76, 0.008, 0.3), mats.matteCharcoal);
  pad.position.set(0, topY + 0.024, -0.14);
  g.add(pad);
  const kb = new THREE.Mesh(new THREE.BoxGeometry(0.36, 0.016, 0.12), mats.brushedAlum);
  kb.position.set(-0.06, topY + 0.034, -0.15);
  g.add(kb);
  const mouse = new THREE.Mesh(new THREE.BoxGeometry(0.055, 0.02, 0.095), mats.matteWhite);
  mouse.position.set(0.23, topY + 0.034, -0.15);
  g.add(mouse);

  // Coffee mug
  const mug = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.036, 0.09, 12), mats.ceramicCream);
  mug.position.set(-0.62, topY + 0.065, -0.18);
  g.add(mug);

  // Optional warm architectural desk lamp
  if (hasLamp) {
    const lBase = new THREE.Mesh(new THREE.CylinderGeometry(0.065, 0.072, 0.02, 12), mats.darkSteel);
    lBase.position.set(0.68, topY + 0.03, 0.16);
    g.add(lBase);
    const lStem = new THREE.Mesh(new THREE.CylinderGeometry(0.01, 0.01, 0.34, 8), mats.darkSteel);
    lStem.position.set(0.68, topY + 0.19, 0.16);
    lStem.rotation.z = 0.2;
    g.add(lStem);
    const lShade = new THREE.Mesh(new THREE.ConeGeometry(0.08, 0.09, 14, 1, true), mats.darkSteel);
    lShade.position.set(0.61, topY + 0.36, 0.14);
    lShade.rotation.z = -0.35;
    g.add(lShade);
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.032, 10, 10), mats.lampGlow);
    bulb.position.set(0.61, topY + 0.33, 0.14);
    g.add(bulb);
  }

  addContactShadow(g, mats, w + 0.24, d + 0.22);
  setShadow(g, allowShadow, true);
  return g;
}

export function buildPottedPlant(
  mats: MaterialPalette,
  scale = 1,
  variant = 0,
  allowShadow = true,
): THREE.Group {
  const g = new THREE.Group();
  const potMat = variant % 2 === 0 ? mats.ceramicTerracotta : mats.ceramicCream;

  // Lathe pot profile
  const pts = [
    new THREE.Vector2(0, 0),
    new THREE.Vector2(0.16, 0),
    new THREE.Vector2(0.22, 0.36),
    new THREE.Vector2(0.235, 0.4),
    new THREE.Vector2(0.2, 0.42),
    new THREE.Vector2(0.19, 0.36),
    new THREE.Vector2(0, 0.36),
  ];
  const pot = new THREE.Mesh(new THREE.LatheGeometry(pts, 18), potMat);
  g.add(pot);

  const soil = new THREE.Mesh(new THREE.CylinderGeometry(0.19, 0.19, 0.03, 14), mats.soil);
  soil.position.y = 0.365;
  g.add(soil);

  // Leaf shape (broad organic fiddle-leaf / monstera silhouette)
  const leafShape = new THREE.Shape();
  leafShape.moveTo(0, 0);
  leafShape.quadraticCurveTo(0.14, 0.1, 0.09, 0.28);
  leafShape.quadraticCurveTo(0.02, 0.36, 0, 0.4);
  leafShape.quadraticCurveTo(-0.02, 0.36, -0.09, 0.28);
  leafShape.quadraticCurveTo(-0.14, 0.1, 0, 0);
  const leafGeo = new THREE.ShapeGeometry(leafShape, 6);

  const stemCount = variant % 2 === 0 ? 5 : 4;
  for (let i = 0; i < stemCount; i++) {
    const ang = (i / stemCount) * Math.PI * 2 + variant * 0.7;
    const h = 0.34 + (i % 3) * 0.18;
    const stem = new THREE.Mesh(
      new THREE.CylinderGeometry(0.012, 0.018, h, 6),
      mats.soil,
    );
    stem.position.set(Math.cos(ang) * 0.05, 0.36 + h / 2, Math.sin(ang) * 0.05);
    stem.rotation.set(Math.sin(ang) * 0.18, 0, -Math.cos(ang) * 0.18);
    g.add(stem);

    for (let l = 0; l < 2; l++) {
      const leaf = new THREE.Mesh(leafGeo, (i + l) % 2 === 0 ? mats.leafDark : mats.leafBright);
      const topR = 0.05 + h * 0.16;
      leaf.position.set(Math.cos(ang) * topR, 0.38 + h - l * 0.16, Math.sin(ang) * topR);
      leaf.rotation.order = "YXZ";
      leaf.rotation.y = -ang + Math.PI / 2 + (l === 1 ? 0.55 : 0);
      leaf.rotation.x = 0.55 + l * 0.25;
      leaf.scale.setScalar(0.85 + (i % 2) * 0.28);
      g.add(leaf);
    }
  }

  addContactShadow(g, mats, 0.62, 0.62);
  g.scale.setScalar(scale);
  setShadow(g, allowShadow, true);
  return g;
}

export function buildServerRack(mats: MaterialPalette, allowShadow = true): THREE.Group {
  const g = new THREE.Group();
  const cab = new THREE.Mesh(new THREE.BoxGeometry(0.68, 2.02, 0.72), mats.matteCharcoal);
  cab.position.y = 1.01;
  g.add(cab);

  const trim = new THREE.Mesh(new THREE.BoxGeometry(0.72, 0.08, 0.76), mats.darkSteel);
  trim.position.y = 2.02;
  g.add(trim);

  const glassDoor = new THREE.Mesh(new THREE.BoxGeometry(0.58, 1.82, 0.02), mats.glassTint);
  glassDoor.position.set(0, 1.0, 0.365);
  g.add(glassDoor);

  // Blade slots & static crisp LED strips
  for (let i = 0; i < 6; i++) {
    const by = 0.3 + i * 0.26;
    const bay = new THREE.Mesh(new THREE.BoxGeometry(0.52, 0.18, 0.04), mats.darkSteel);
    bay.position.set(0, by, 0.34);
    g.add(bay);
    const ledMat = i % 3 === 0 ? mats.ledEmerald : mats.ledCyan;
    const strip = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.018, 0.02), ledMat);
    strip.position.set(-0.14, by, 0.364);
    g.add(strip);
    const dot = new THREE.Mesh(new THREE.BoxGeometry(0.024, 0.018, 0.02), i === 4 ? mats.ledAmber : mats.ledEmerald);
    dot.position.set(0.18, by, 0.364);
    g.add(dot);
  }

  addContactShadow(g, mats, 0.96, 0.96);
  setShadow(g, allowShadow, true);
  return g;
}

export function buildSofa(mats: MaterialPalette, allowShadow = true): THREE.Group {
  const g = new THREE.Group();
  // Wooden base & tapered legs
  const base = new THREE.Mesh(new THREE.BoxGeometry(1.96, 0.12, 0.86), mats.walnut);
  base.position.y = 0.2;
  g.add(base);

  for (const sx of [-0.88, 0.88]) {
    for (const sz of [-0.34, 0.34]) {
      const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.028, 0.018, 0.18, 8), mats.darkSteel);
      leg.position.set(sx, 0.09, sz);
      g.add(leg);
    }
  }

  // Seat cushions (3 segments)
  for (let i = -1; i <= 1; i++) {
    const c = new THREE.Mesh(new THREE.BoxGeometry(0.58, 0.16, 0.72), mats.sofaSage);
    c.position.set(i * 0.6, 0.34, 0.04);
    g.add(c);
  }

  // Backrest & armrests
  const back = new THREE.Mesh(new THREE.BoxGeometry(1.92, 0.44, 0.18), mats.sofaSage);
  back.position.set(0, 0.56, -0.32);
  g.add(back);

  for (const sx of [-0.91, 0.91]) {
    const arm = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.34, 0.82), mats.sofaSage);
    arm.position.set(sx, 0.46, 0);
    g.add(arm);
  }

  // Accent throw pillows
  const p1 = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.26, 0.09), mats.sofaCushion);
  p1.position.set(-0.68, 0.52, -0.14);
  p1.rotation.set(-0.22, 0.25, 0.12);
  g.add(p1);
  const p2 = new THREE.Mesh(new THREE.BoxGeometry(0.26, 0.24, 0.09), mats.ceramicCream);
  p2.position.set(0.68, 0.51, -0.14);
  p2.rotation.set(-0.2, -0.28, -0.1);
  g.add(p2);

  addContactShadow(g, mats, 2.24, 1.12);
  setShadow(g, allowShadow, true);
  return g;
}

export function buildCoffeeBar(mats: MaterialPalette, allowShadow = true): THREE.Group {
  const g = new THREE.Group();
  // Main counter cabinet
  const body = new THREE.Mesh(new THREE.BoxGeometry(0.76, 0.92, 2.9), mats.walnut);
  body.position.y = 0.46;
  g.add(body);
  // Terrazzo/white quartz countertop
  const counter = new THREE.Mesh(new THREE.BoxGeometry(0.84, 0.05, 3.0), mats.matteWhite);
  counter.position.y = 0.945;
  g.add(counter);

  // Espresso machine
  const espBody = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.38, 0.54), mats.darkSteel);
  espBody.position.set(0.06, 1.16, -0.55);
  g.add(espBody);
  const espTrim = new THREE.Mesh(new THREE.BoxGeometry(0.44, 0.05, 0.56), mats.brushedAlum);
  espTrim.position.set(0.06, 1.36, -0.55);
  g.add(espTrim);
  const dripTray = new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.03, 0.46), mats.brushedAlum);
  dripTray.position.set(-0.18, 0.99, -0.55);
  g.add(dripTray);
  // Stacked ceramic mugs
  for (let i = 0; i < 3; i++) {
    const cup = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.036, 0.08, 10), mats.ceramicCream);
    cup.position.set(0.06, 1.425, -0.72 + i * 0.14);
    g.add(cup);
  }
  // Grinder
  const grinderBase = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.24, 0.18), mats.matteCharcoal);
  grinderBase.position.set(0.04, 1.09, -0.05);
  g.add(grinderBase);
  const hopper = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.04, 0.18, 12), mats.glassTint);
  hopper.position.set(0.04, 1.3, -0.05);
  g.add(hopper);

  // Water dispenser / pastry dome
  const dome = new THREE.Mesh(
    new THREE.SphereGeometry(0.18, 14, 10, 0, Math.PI * 2, 0, Math.PI / 2),
    mats.glassTint,
  );
  dome.position.set(-0.08, 0.98, 0.68);
  g.add(dome);
  const plate = new THREE.Mesh(new THREE.CylinderGeometry(0.2, 0.19, 0.02, 14), mats.ceramicCream);
  plate.position.set(-0.08, 0.98, 0.68);
  g.add(plate);

  // Mini fridge recess visual
  const fridgeDoor = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.72, 0.62), mats.brushedAlum);
  fridgeDoor.position.set(-0.38, 0.42, 0.88);
  g.add(fridgeDoor);

  addContactShadow(g, mats, 1.15, 3.25);
  setShadow(g, allowShadow, true);
  return g;
}

export function buildWaterDispenser(mats: MaterialPalette, allowShadow = true): THREE.Group {
  const g = new THREE.Group();

  // Standing cabinet
  const cabinet = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.98, 0.42), mats.matteWhite);
  cabinet.position.y = 0.49;
  g.add(cabinet);

  // Dark base plinth
  const base = new THREE.Mesh(new THREE.BoxGeometry(0.44, 0.06, 0.44), mats.matteCharcoal);
  base.position.y = 0.03;
  g.add(base);

  // Recessed dispensing alcove & drip tray on +Z face
  const alcove = new THREE.Mesh(new THREE.BoxGeometry(0.32, 0.28, 0.05), mats.matteCharcoal);
  alcove.position.set(0, 0.72, 0.195);
  g.add(alcove);

  const tray = new THREE.Mesh(new THREE.BoxGeometry(0.34, 0.035, 0.14), mats.brushedAlum);
  tray.position.set(0, 0.59, 0.24);
  g.add(tray);

  // Hot (red) & Cold (blue) spigots
  const hotTap = new THREE.Mesh(
    new THREE.BoxGeometry(0.04, 0.055, 0.055),
    new THREE.MeshStandardMaterial({ color: 0xef4444, roughness: 0.4 }),
  );
  hotTap.position.set(-0.07, 0.79, 0.23);
  g.add(hotTap);

  const coldTap = new THREE.Mesh(
    new THREE.BoxGeometry(0.04, 0.055, 0.055),
    new THREE.MeshStandardMaterial({ color: 0x3b82f6, roughness: 0.4 }),
  );
  coldTap.position.set(0.07, 0.79, 0.23);
  g.add(coldTap);

  // Neck collar
  const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.13, 0.06, 16), mats.brushedAlum);
  neck.position.y = 1.01;
  g.add(neck);

  // Clear blue 5-gallon water jug
  const jugMat = new THREE.MeshStandardMaterial({
    color: 0x7dd3fc,
    transparent: true,
    opacity: 0.62,
    roughness: 0.12,
    metalness: 0.08,
  });
  const waterCoreMat = new THREE.MeshStandardMaterial({
    color: 0x38bdf8,
    transparent: true,
    opacity: 0.45,
    roughness: 0.1,
  });
  const jug = new THREE.Mesh(new THREE.CylinderGeometry(0.17, 0.165, 0.44, 18), jugMat);
  jug.position.y = 1.26;
  g.add(jug);
  const jugShoulder = new THREE.Mesh(new THREE.SphereGeometry(0.168, 16, 10, 0, Math.PI * 2, 0, Math.PI / 2), jugMat);
  jugShoulder.position.y = 1.48;
  g.add(jugShoulder);
  const waterFill = new THREE.Mesh(new THREE.CylinderGeometry(0.15, 0.145, 0.3, 14), waterCoreMat);
  waterFill.position.y = 1.2;
  g.add(waterFill);

  // Side paper cup dispenser tube
  const cupTube = new THREE.Mesh(new THREE.CylinderGeometry(0.048, 0.045, 0.36, 12), mats.glassTint);
  cupTube.position.set(0.25, 0.76, 0.02);
  g.add(cupTube);
  const cupStack = new THREE.Mesh(new THREE.CylinderGeometry(0.036, 0.034, 0.22, 10), mats.ceramicCream);
  cupStack.position.set(0.25, 0.72, 0.02);
  g.add(cupStack);

  addContactShadow(g, mats, 0.72, 0.72);
  setShadow(g, allowShadow, true);
  return g;
}

export interface CharacterSpec {
  id: string;
  name: string;
  role: string;
  zone: string;
  task: string;
  skin: number;
  shirt: number;
  pants: number;
  hair: number;
  hairStyle: "short" | "bun" | "bob" | "wavy" | "cap";
  hasGlasses?: boolean;
  hasHeadphones?: boolean;
  hasMug?: boolean;
  seated?: boolean;
  botId?: string | null;
}

export interface CharacterRig {
  root: THREE.Group;
  body: THREE.Group;
  head: THREE.Group;
  leftArm: THREE.Group;
  rightArm: THREE.Group;
  leftLeg: THREE.Group;
  rightLeg: THREE.Group;
  hitProxy: THREE.Mesh;
  selectRing: THREE.Mesh;
  liveBeacon: THREE.Mesh;
  dispose: () => void;
}

export function buildCharacter(
  spec: CharacterSpec,
  mats: MaterialPalette,
  allowShadow = true,
): CharacterRig {
  const root = new THREE.Group();
  const body = new THREE.Group();
  root.add(body);

  const skinMat = new THREE.MeshStandardMaterial({ color: spec.skin, roughness: 0.68, metalness: 0.0 });
  const shirtMat = new THREE.MeshStandardMaterial({ color: spec.shirt, roughness: 0.82, metalness: 0.02 });
  const pantsMat = new THREE.MeshStandardMaterial({ color: spec.pants, roughness: 0.86, metalness: 0.02 });
  const hairMat = new THREE.MeshStandardMaterial({ color: spec.hair, roughness: 0.74, metalness: 0.04 });
  const shoeMat = new THREE.MeshStandardMaterial({ color: 0xf1f5f9, roughness: 0.7, metalness: 0.05 });
  const darkMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.45, metalness: 0.35 });
  const ownedMats: THREE.Material[] = [skinMat, shirtMat, pantsMat, hairMat, shoeMat, darkMat];

  // Legs (pivoted at hip y = 0.66)
  const buildLeg = (ox: number): THREE.Group => {
    const leg = new THREE.Group();
    leg.position.set(ox, 0.66, 0);
    const thigh = new THREE.Mesh(new THREE.BoxGeometry(0.135, 0.33, 0.14), pantsMat);
    thigh.position.y = -0.16;
    leg.add(thigh);
    const shin = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.28, 0.125), pantsMat);
    shin.position.y = -0.44;
    leg.add(shin);
    const shoe = new THREE.Mesh(new THREE.BoxGeometry(0.13, 0.075, 0.22), shoeMat);
    shoe.position.set(0, -0.62, 0.045);
    leg.add(shoe);
    return leg;
  };
  const leftLeg = buildLeg(-0.095);
  const rightLeg = buildLeg(0.095);
  body.add(leftLeg, rightLeg);

  // Torso (layered shirt/jacket + collar + badge)
  const pelvis = new THREE.Mesh(new THREE.BoxGeometry(0.32, 0.12, 0.21), pantsMat);
  pelvis.position.y = 0.67;
  body.add(pelvis);

  const torso = new THREE.Mesh(new THREE.BoxGeometry(0.35, 0.42, 0.22), shirtMat);
  torso.position.y = 0.92;
  body.add(torso);

  const collar = new THREE.Mesh(new THREE.CylinderGeometry(0.075, 0.09, 0.05, 10), mats.matteWhite);
  collar.position.y = 1.14;
  body.add(collar);

  const badge = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.07, 0.015), mats.ledCyan);
  badge.position.set(0.08, 0.98, 0.115);
  body.add(badge);

  // Arms (pivoted at shoulders)
  const buildArm = (ox: number): THREE.Group => {
    const arm = new THREE.Group();
    arm.position.set(ox, 1.09, 0);
    const shoulder = new THREE.Mesh(new THREE.SphereGeometry(0.068, 10, 8), shirtMat);
    arm.add(shoulder);
    const sleeve = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.25, 0.1), shirtMat);
    sleeve.position.y = -0.14;
    arm.add(sleeve);
    const forearm = new THREE.Mesh(new THREE.BoxGeometry(0.088, 0.21, 0.088), shirtMat);
    forearm.position.y = -0.34;
    arm.add(forearm);
    const hand = new THREE.Mesh(new THREE.SphereGeometry(0.048, 8, 8), skinMat);
    hand.position.y = -0.46;
    arm.add(hand);
    return arm;
  };
  const leftArm = buildArm(-0.225);
  const rightArm = buildArm(0.225);
  body.add(leftArm, rightArm);

  if (spec.hasMug) {
    const mug = new THREE.Mesh(new THREE.CylinderGeometry(0.036, 0.032, 0.075, 10), mats.ceramicCream);
    mug.position.set(0, -0.48, 0.06);
    rightArm.add(mug);
  }

  // Head group (pivoted at neck)
  const head = new THREE.Group();
  head.position.set(0, 1.18, 0);
  body.add(head);

  const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.056, 0.062, 0.08, 10), skinMat);
  neck.position.y = 0.02;
  head.add(neck);

  const skull = new THREE.Mesh(new THREE.SphereGeometry(0.155, 16, 14), skinMat);
  skull.position.y = 0.17;
  skull.scale.set(0.95, 1.05, 0.96);
  head.add(skull);

  // Subtle eyes
  const eyeGeo = new THREE.SphereGeometry(0.015, 6, 6);
  for (const ex of [-0.048, 0.048]) {
    const eye = new THREE.Mesh(eyeGeo, darkMat);
    eye.position.set(ex, 0.18, 0.135);
    head.add(eye);
  }

  // Hair styles
  if (spec.hairStyle === "short") {
    const cap = new THREE.Mesh(
      new THREE.SphereGeometry(0.16, 14, 10, 0, Math.PI * 2, 0, Math.PI * 0.56),
      hairMat,
    );
    cap.position.set(0, 0.195, -0.01);
    head.add(cap);
  } else if (spec.hairStyle === "bun") {
    const cap = new THREE.Mesh(
      new THREE.SphereGeometry(0.162, 14, 10, 0, Math.PI * 2, 0, Math.PI * 0.62),
      hairMat,
    );
    cap.position.set(0, 0.195, -0.012);
    head.add(cap);
    const bun = new THREE.Mesh(new THREE.SphereGeometry(0.072, 10, 10), hairMat);
    bun.position.set(0, 0.27, -0.15);
    head.add(bun);
  } else if (spec.hairStyle === "bob") {
    const cap = new THREE.Mesh(
      new THREE.SphereGeometry(0.168, 14, 10, 0, Math.PI * 2, 0, Math.PI * 0.64),
      hairMat,
    );
    cap.position.set(0, 0.195, -0.015);
    head.add(cap);
    const backHair = new THREE.Mesh(new THREE.BoxGeometry(0.29, 0.18, 0.14), hairMat);
    backHair.position.set(0, 0.11, -0.08);
    head.add(backHair);
  } else if (spec.hairStyle === "wavy") {
    const cap = new THREE.Mesh(
      new THREE.SphereGeometry(0.164, 14, 10, 0, Math.PI * 2, 0, Math.PI * 0.58),
      hairMat,
    );
    cap.position.set(0, 0.2, -0.01);
    head.add(cap);
    const tuft = new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.06, 0.12), hairMat);
    tuft.position.set(0, 0.32, 0.05);
    tuft.rotation.x = -0.25;
    head.add(tuft);
  } else {
    // Cap
    const crown = new THREE.Mesh(
      new THREE.SphereGeometry(0.165, 14, 10, 0, Math.PI * 2, 0, Math.PI * 0.52),
      darkMat,
    );
    crown.position.set(0, 0.205, 0);
    head.add(crown);
    const brim = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.018, 0.13), darkMat);
    brim.position.set(0, 0.23, 0.14);
    brim.rotation.x = 0.08;
    head.add(brim);
  }

  if (spec.hasGlasses) {
    for (const gx of [-0.05, 0.05]) {
      const rim = new THREE.Mesh(new THREE.TorusGeometry(0.033, 0.006, 6, 14), darkMat);
      rim.position.set(gx, 0.18, 0.145);
      head.add(rim);
    }
    const bridge = new THREE.Mesh(new THREE.BoxGeometry(0.035, 0.008, 0.008), darkMat);
    bridge.position.set(0, 0.18, 0.145);
    head.add(bridge);
  }

  if (spec.hasHeadphones) {
    const band = new THREE.Mesh(new THREE.TorusGeometry(0.17, 0.014, 8, 18, Math.PI), darkMat);
    band.position.set(0, 0.18, 0);
    head.add(band);
    for (const side of [-1, 1]) {
      const cup = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.055, 0.04, 12), mats.ledCyan);
      cup.rotation.z = Math.PI / 2;
      cup.position.set(side * 0.168, 0.17, 0);
      head.add(cup);
    }
  }

  // Seated pose defaults (aligned to office chair seat cushion height ~0.46)
  if (spec.seated) {
    body.position.y = -0.17;
    leftLeg.rotation.x = -Math.PI / 2 + 0.06;
    rightLeg.rotation.x = -Math.PI / 2 + 0.06;
    leftArm.rotation.x = -1.08;
    rightArm.rotation.x = -1.08;
    leftArm.rotation.z = 0.12;
    rightArm.rotation.z = -0.12;
  } else {
    addContactShadow(root, mats, 0.68, 0.68);
  }

  // Selection ground ring (hidden until selected)
  const ringMat = new THREE.MeshBasicMaterial({
    color: 0x38bdf8,
    transparent: true,
    opacity: 0.9,
    side: THREE.DoubleSide,
    depthWrite: false,
    polygonOffset: true,
    polygonOffsetFactor: -5,
    polygonOffsetUnits: -5,
  });
  const selectRing = new THREE.Mesh(new THREE.RingGeometry(0.38, 0.48, 28), ringMat);
  selectRing.rotation.x = -Math.PI / 2;
  selectRing.position.y = 0.032;
  selectRing.visible = false;
  selectRing.userData.noShadow = true;
  root.add(selectRing);

  // Subtle floating diamond beacon when linked to a live Orca bot
  const beaconMat = new THREE.MeshStandardMaterial({
    color: 0x34d399,
    emissive: 0x10b981,
    emissiveIntensity: 0.95,
    roughness: 0.25,
    metalness: 0.2,
  });
  const liveBeacon = new THREE.Mesh(new THREE.OctahedronGeometry(0.085, 0), beaconMat);
  liveBeacon.position.y = spec.seated ? 1.62 : 1.82;
  liveBeacon.visible = Boolean(spec.botId);
  liveBeacon.userData.noShadow = true;
  root.add(liveBeacon);

  // Invisible raycast hit proxy on layer 1
  const proxyMat = new THREE.MeshBasicMaterial({ visible: false });
  const hitProxy = new THREE.Mesh(new THREE.CylinderGeometry(0.36, 0.36, spec.seated ? 1.48 : 1.72, 10), proxyMat);
  hitProxy.position.y = spec.seated ? 0.74 : 0.86;
  hitProxy.layers.set(1);
  hitProxy.userData.employeeId = spec.id;
  hitProxy.userData.noShadow = true;
  root.add(hitProxy);

  ownedMats.push(ringMat, beaconMat, proxyMat);
  setShadow(body, allowShadow, true);

  return {
    root,
    body,
    head,
    leftArm,
    rightArm,
    leftLeg,
    rightLeg,
    hitProxy,
    selectRing,
    liveBeacon,
    dispose: () => {
      ownedMats.forEach((m) => m.dispose());
    },
  };
}
