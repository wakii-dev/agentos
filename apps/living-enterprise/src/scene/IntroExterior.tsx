/**
 * What only the intro needs: the outside of the HQ the visitor then enters. The company's three
 * office floors (engine/levels.ts) are one warm, lit glass band — full-height curtain wall, vertical
 * fins, a light line at every floor plate — with the chains' signs on a band right above them,
 * and the rest of the tower (darker glass, a stepped crown) rising over it. Floor 0 is the real
 * office seen through its own glass, so the camera flies into exactly what it saw from outside;
 * floors 1–2 are a curtain-wall shell (the building only renders its active floor in full). The
 * outside-only parts hide the moment the camera is inside the building, so nothing pops or blocks.
 *
 * Signs (owner, 2026-11-09: the official files): Nhà thuốc Long Châu on its own navy, FPT Shop on a
 * white panel, FPT Retail on a white panel on the crown; each file as-is, at its own aspect ratio;
 * the company name as text if the crown's file fails to load. The city, sky and fog are the always-on WorldBackdrop.
 *
 * Intro tour (2026-11-08): the city dims while the camera is far out on the tower and comes back as it
 * nears the glass, by where the camera is (the tour also pulls back out of the front later on).
 */
import { useEffect, useLayoutEffect, useMemo, useRef, type RefObject } from "react";
import * as THREE from "three";
import { Sparkles } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { BRAND_LOGOS, COMPANY_LOGO, PLATE_WHITE, type BrandLogo, type LogoFile } from "@/demo/brands";
import { COMPANY_COPY } from "@/demo/company";
import { BUILDING_HEIGHT, FLOOR_COUNT, FLOOR_HEIGHT, SLAB_T } from "@/engine/levels";
import { t } from "@/i18n";
import { useLogoTexture } from "./brandTextures";
import { ENTRANCE_T, ENTRY_CLEAR } from "./introPath";
import { introClock } from "./intro/clock";
import { CITY_DIM, officeGlassMaterial } from "./cityMaterial";
import { geo, glowMat, makeTextTexture } from "./sceneMaterials";
import { FOG, TOWER_D, TOWER_W, towerFacade } from "./WorldBackdrop";

/** The sign band over the office floors, then the tower above it. Fictional, and modest: Landmark 81 stays the tallest by far. */
const SIGN_BAND = 7.6;
const UPPER_BASE = BUILDING_HEIGHT + SIGN_BAND;
/** The tower's top stays where it was (the spire at 125 m): the taller band takes its height from the floors over it. */
const UPPER_H = 59.6;
const FRONT = TOWER_D / 2;
const SIGN_Y = BUILDING_HEIGHT + SIGN_BAND / 2;
/**
 * Logo height on a panel it does not fill, and its clear space; both panels stand the band's full height, so they read as one sign. Review
 * (intro 01, owner: "the logos clearly visible"): at 2.4 m each logo was about 45 px wide on the first frame, mush whatever the filter;
 * now the panels span most of the facade (TOWER_W), each file still at its own aspect ratio. A file with its own ground fills its panel.
 */
const LOGO_H = 5.2;
const PAD = 1.1;
const PANEL_H = LOGO_H + PAD * 2;
const PANEL_GAP = 2.4;
/** How far the sign panels stand proud of the facade: in front of the fin line. */
const SIGN_PROUD = 1.05;
const FIN_STEP = 3;
/** The glazing's bays line up with the fins: at 1.5 m each bay's random shade aliased into blotches on the far shots (review, intro 01). */
const GLASS_BAY_M = FIN_STEP;
const BAND_MAT = new THREE.MeshBasicMaterial({ color: "#0b1022" });
const FIN_MAT = new THREE.MeshStandardMaterial({ color: "#1c2236", roughness: 0.35, metalness: 0.8 });
const UP = new THREE.Vector3(0, 1, 0);
/** How far outside the facade the camera must be before the outside-only parts may show again… */
const REARM_M = 30;
/** …or the tour back on its approach (a replay, the look lane holding it there): until the dive to the entrance (tour s). */
const APPROACH_END_S = ENTRANCE_T - 1.5;

/**
 * Sharper from afar: the mip chain is sampled one level finer than the screen's footprint asks (a static sign seen head-on, at a
 * slow camera: the trilinear default turned a logo 60 px wide into a coloured blur), and at the card's full anisotropy for the oblique opening.
 */
const LOGO_LOD_BIAS = -1;
function sharpenLogo(m: THREE.MeshBasicMaterial): void {
  m.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace("#include <map_fragment>", `diffuseColor *= texture2D(map, vMapUv, ${LOGO_LOD_BIAS.toFixed(1)});`);
  };
  m.customProgramCacheKey = () => "facade-logo";
}

function useFacadeLogoMaterial(logo: LogoFile): THREE.MeshBasicMaterial | null {
  const texture = useLogoTexture(logo);
  const maxAniso = useThree((s) => s.gl.capabilities.getMaxAnisotropy());
  const material = useMemo(() => {
    if (!texture) return null;
    if (texture.anisotropy !== maxAniso) { texture.anisotropy = maxAniso; texture.needsUpdate = true; }
    const m = new THREE.MeshBasicMaterial({ map: texture, transparent: true, toneMapped: false, depthWrite: false });
    sharpenLogo(m);
    return m;
  }, [texture, maxAniso]);
  useEffect(() => () => material?.dispose(), [material]);
  return material;
}

const panelWidth = (b: BrandLogo): number => (b.ownGround ? PANEL_H * b.logo.aspect : LOGO_H * b.logo.aspect + PAD * 2);

/** A backlit panel with the logo on it, centred at x; the bare panel until the texture loads. */
function LogoPanel({ brand, x }: { brand: BrandLogo; x: number }) {
  const material = useFacadeLogoMaterial(brand.logo);
  const h = brand.ownGround ? PANEL_H : LOGO_H;
  return (
    <group position={[x, 0, 0]}>
      <mesh position={[0, 0, -0.04]} geometry={geo.box(panelWidth(brand), PANEL_H, 0.12)} material={glowMat(brand.plate, 1)} />
      {material && <mesh name="facade-logo" userData={{ logo: brand.logo.file }} position={[0, 0, 0.03]} geometry={geo.plane(h * brand.logo.aspect, h)} material={material} renderOrder={3} />}
    </group>
  );
}

/** Long Châu (on its navy) and FPT Shop (on white), side by side and centred on the facade. */
function SignBand() {
  const { longChau: lc, fptShop: shop } = BRAND_LOGOS;
  const lcW = panelWidth(lc);
  const left = -(lcW + PANEL_GAP + panelWidth(shop)) / 2;
  return (
    <group position={[0, SIGN_Y, FRONT + SIGN_PROUD]}>
      <LogoPanel brand={lc} x={left + lcW / 2} />
      <LogoPanel brand={shop} x={left + lcW + PANEL_GAP + panelWidth(shop) / 2} />
    </group>
  );
}

/** The crown's face stands 14 m high (Tower): the white panel keeps a margin of it, and the logo its clear space on the panel. */
const CROWN_PANEL_H = 11.6;
const CROWN_LOGO_H = 9.5;

/**
 * The company on the crown, for the wide shots: the official logo on a white panel (the file is drawn for white), facing the approach.
 * Its name in text while the file loads or if it failed. Two draw calls, as the name on its dark band had.
 */
function CrownSign({ y }: { y: number }) {
  const material = useFacadeLogoMaterial(COMPANY_LOGO);
  const w = CROWN_LOGO_H * COMPANY_LOGO.aspect;
  return (
    <group position={[0, y, (TOWER_D * 0.72) / 2]}>
      <mesh position={[0, 0, 0.2]} geometry={geo.box(w + CROWN_PANEL_H - CROWN_LOGO_H, CROWN_PANEL_H, 0.3)} material={glowMat(PLATE_WHITE, 1)} />
      {material ? <mesh name="crown-logo" userData={{ logo: COMPANY_LOGO.file }} position={[0, 0, 0.38]} geometry={geo.plane(w, CROWN_LOGO_H)} material={material} renderOrder={3} /> : <CrownNameText width={w} />}
    </group>
  );
}

function CrownNameText({ width }: { width: number }) {
  const tex = useMemo(() => makeTextTexture(t(COMPANY_COPY.name), "#1f2a44"), []);
  const mat = useMemo(() => new THREE.MeshBasicMaterial({ map: tex, transparent: true, toneMapped: false, depthWrite: false }), [tex]);
  useEffect(() => () => { tex.dispose(); mat.dispose(); }, [tex, mat]);
  return <mesh position={[0, 0, 0.38]} geometry={geo.plane(width, width / 4)} material={mat} renderOrder={3} />;
}

/** Vertical fins along all four faces of the office floors (not the sign band: nothing crosses a sign), one instanced draw. */
function Fins() {
  const ref = useRef<THREE.InstancedMesh>(null);
  const spots = useMemo(() => {
    const out: [number, number, number][] = [];
    for (let x = -Math.floor(TOWER_W / 2 / FIN_STEP) * FIN_STEP; x <= TOWER_W / 2; x += FIN_STEP) {
      // The intro flies in through the front glass near the centre line: no fin in its way.
      if (Math.abs(x) > ENTRY_CLEAR) out.push([x, FRONT + 0.45, 0]);
      out.push([x, -FRONT - 0.45, 0]);
    }
    for (let z = -Math.floor(FRONT / FIN_STEP) * FIN_STEP; z <= FRONT; z += FIN_STEP) { out.push([TOWER_W / 2 + 0.45, z, Math.PI / 2]); out.push([-TOWER_W / 2 - 0.45, z, Math.PI / 2]); }
    return out;
  }, []);
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    const mx = new THREE.Matrix4();
    const q = new THREE.Quaternion();
    const s = new THREE.Vector3(1, 1, 1);
    spots.forEach(([a, b, rot], i) => {
      q.setFromAxisAngle(UP, rot);
      m.setMatrixAt(i, mx.compose(new THREE.Vector3(a, BUILDING_HEIGHT / 2 - 0.2, b), q, s));
    });
    m.instanceMatrix.needsUpdate = true;
    m.computeBoundingSphere();
  }, [spots]);
  return <instancedMesh ref={ref} args={[geo.box(0.22, BUILDING_HEIGHT + 0.4, 0.9), FIN_MAT, spots.length]} />;
}

/** A warm light line on every floor plate edge, all four faces. */
function FloorLines() {
  const levels = Array.from({ length: FLOOR_COUNT + 1 }, (_, i) => i * FLOOR_HEIGHT);
  const mat = glowMat("#ffd9a6", 1.7);
  return (
    <group>
      {levels.map((y) => (
        <group key={y} position={[0, y - SLAB_T / 2, 0]}>
          <mesh position={[0, 0, FRONT + 0.3]} geometry={geo.box(TOWER_W + 0.6, 0.12, 0.08)} material={mat} />
          <mesh position={[0, 0, -FRONT - 0.3]} geometry={geo.box(TOWER_W + 0.6, 0.12, 0.08)} material={mat} />
          <mesh position={[TOWER_W / 2 + 0.3, 0, 0]} geometry={geo.box(0.08, 0.12, TOWER_D + 0.6)} material={mat} />
          <mesh position={[-TOWER_W / 2 - 0.3, 0, 0]} geometry={geo.box(0.08, 0.12, TOWER_D + 0.6)} material={mat} />
        </group>
      ))}
    </group>
  );
}

/** Floors 1..n-1 as a curtain-wall shell just outside the facade (floor 0 is the real office). */
function OfficeShell() {
  const mat = useMemo(() => officeGlassMaterial({ baseY: 0, floorHeight: FLOOR_HEIGHT, floors: FLOOR_COUNT, slab: SLAB_T, mullion: GLASS_BAY_M }), []);
  useEffect(() => () => mat.dispose(), [mat]);
  const h = BUILDING_HEIGHT - FLOOR_HEIGHT;
  return <mesh name="office-shell" position={[0, FLOOR_HEIGHT + h / 2, 0]} geometry={geo.box(TOWER_W + 0.2, h, TOWER_D + 0.2)} material={mat} />;
}

/** Distances from the front glass over which the ground floor's warm shell gives way to the real lobby. */
const GROUND_REVEAL: [number, number] = [12, 38];

/**
 * The ground floor wears the same warm curtain wall as the floors above while the tower is seen
 * from afar (the real lobby, lit for the camera inside, read as a white strip from outside). As the
 * camera closes on the entrance it dissolves, so the camera flies into exactly what it then sees.
 */
function GroundShell() {
  const mat = useMemo(() => {
    const m = officeGlassMaterial({ baseY: 0, floorHeight: FLOOR_HEIGHT, floors: FLOOR_COUNT, slab: SLAB_T, mullion: GLASS_BAY_M });
    m.depthWrite = false;
    return m;
  }, []);
  useEffect(() => () => mat.dispose(), [mat]);
  const ref = useRef<THREE.Mesh>(null);
  useFrame(({ camera }) => {
    const p = camera.position;
    const d = Math.max(Math.abs(p.z) - FRONT, Math.abs(p.x) - TOWER_W / 2, 0);
    const u = THREE.MathUtils.smoothstep(d, GROUND_REVEAL[0], GROUND_REVEAL[1]);
    mat.uniforms.uOpacity.value = u;
    if (ref.current) ref.current.visible = u > 0.01;
  });
  return <mesh ref={ref} name="ground-shell" position={[0, FLOOR_HEIGHT / 2, 0]} geometry={geo.box(TOWER_W + 0.2, FLOOR_HEIGHT, TOWER_D + 0.2)} material={mat} />;
}

/**
 * True once the camera is inside the building's office band: the outside-only parts then stay hidden
 * (no popping while the camera sweeps the floor, rises past the facade, or looks back in at the section
 * of all floors), until the camera is well outside again or the tour is back on its approach (a replay,
 * a hold there).
 */
function useInsideLatch(group: RefObject<THREE.Group | null>) {
  const inside = useRef(false);
  useFrame(({ camera }) => {
    const p = camera.position;
    if (Math.abs(p.x) > TOWER_W / 2 + REARM_M || Math.abs(p.z) > FRONT + REARM_M || introClock.elapsed < APPROACH_END_S) inside.current = false;
    if (!inside.current && Math.abs(p.x) < TOWER_W / 2 + 0.5 && Math.abs(p.z) < FRONT + 0.6 && p.y > -0.5 && p.y < UPPER_BASE) inside.current = true;
    if (group.current) group.current.visible = !inside.current;
  });
}

function Tower() {
  const upper = useMemo(() => towerFacade(), []);
  useEffect(() => () => upper.dispose(), [upper]);
  const outside = useRef<THREE.Group>(null);
  useInsideLatch(outside);
  const top = UPPER_BASE + UPPER_H;
  return (
    <group>
      <group ref={outside} name="intro-office-band">
        <OfficeShell />
        <GroundShell />
        <Fins />
        <FloorLines />
      </group>
      {/* The sign band: a dark spandrel, so no lit window runs through the signs. Above the office floors, so it
          never stands in the camera's way inside, and it stays: from the section of all floors outside the
          front (intro tour), the tower must not show a gap over the office band. */}
      <mesh position={[0, SIGN_Y, 0]} geometry={geo.box(TOWER_W + 0.4, SIGN_BAND - 0.2, TOWER_D + 0.4)} material={BAND_MAT} />
      <SignBand />
      <mesh position={[0, UPPER_BASE + UPPER_H / 2, 0]} geometry={geo.box(TOWER_W, UPPER_H, TOWER_D)} material={upper} />
      {/* Stepped crown, then the spire: a silhouette nothing else in the skyline has. */}
      <mesh position={[0, top + 7, 0]} geometry={geo.box(TOWER_W * 0.72, 14, TOWER_D * 0.72)} material={upper} />
      <mesh position={[0, top + 19, 0]} geometry={geo.box(TOWER_W * 0.44, 10, TOWER_D * 0.44)} material={upper} />
      <mesh position={[0, top + 0.1, 0]} geometry={geo.box(TOWER_W + 0.1, 0.5, TOWER_D + 0.1)} material={glowMat("#ffd9a6", 2.4)} />
      <mesh position={[0, top + 14.1, 0]} geometry={geo.box(TOWER_W * 0.72 + 0.1, 0.4, TOWER_D * 0.72 + 0.1)} material={glowMat("#ffd9a6", 2.0)} />
      <mesh position={[0, top + 34, 0]} geometry={geo.box(0.6, 20, 0.6)} material={glowMat("#a78bfa", 2.2)} />
      <CrownSign y={top + 7} />
      {[[-1, -1], [-1, 1], [1, -1], [1, 1]].map(([sx, sz]) => (
        <mesh key={`${sx}${sz}`} position={[sx * (TOWER_W / 2 + 0.15), UPPER_BASE + UPPER_H / 2, sz * (FRONT + 0.15)]} geometry={geo.box(0.4, UPPER_H, 0.4)} material={glowMat("#ffd9a6", 1.6)} />
      ))}
    </group>
  );
}

/** The city steps back while HQ is the subject, and returns as the camera comes through the glass. */
const DIM_LOW = 0.38;
/** Distances from the front glass over which the city comes back (the dimming is the approach's, by where the camera is). */
const CITY_BACK: [number, number] = [60, 8];
function CityDimmer() {
  const scene = useThree((s) => s.scene);
  useFrame(({ camera }) => {
    const p = camera.position;
    const d = Math.max(Math.abs(p.z) - FRONT, Math.abs(p.x) - TOWER_W / 2, 0);
    const u = Math.max(0, Math.min(1, (CITY_BACK[0] - d) / (CITY_BACK[0] - CITY_BACK[1])));
    CITY_DIM.value = DIM_LOW + (1 - DIM_LOW) * u * u * (3 - 2 * u);
    // The haze has to go down with it, or the blocks only turn a paler mauve.
    if (scene.fog) scene.fog.color.set(FOG).multiplyScalar(0.45 + 0.55 * u * u * (3 - 2 * u));
  });
  useEffect(() => () => { CITY_DIM.value = 1; scene.fog?.color.set(FOG); }, [scene]);
  return null;
}

export function IntroExterior() {
  return (
    <group name="intro-exterior" userData={{ exterior: true }}>
      <CityDimmer />
      <Tower />
      <Sparkles count={160} scale={[320, 120, 320]} position={[0, 30, 140]} size={3} speed={0.25} color="#9db8ff" opacity={0.45} />
      <directionalLight position={[-220, 36, 320]} intensity={0.9} color="#f0a06a" />
    </group>
  );
}

