/**
 * The company's presence in the office: walnut panels on the meeting room's front, where the default
 * view sees them. Owner decision (2026-11-07): the chains show their REAL logos (public/brand/,
 * mapping in demo/brands.ts), each on a backlit sign plate with a thin bezel, in the file's native
 * colours and aspect ratio, with clear space around it. Long Châu is its current header logo on its
 * own brand blue, as on its stores' signs; FPT Shop and Tiêm chủng Long Châu sit on white plates.
 * FPT Retail has no logo file and is a text plate in the same style; a logo that fails to load
 * falls back to its text plate. Every fact and name comes from demo/company.ts, so the published network figures
 * show here with their as-of date and are never retyped.
 */
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { BRAND_LOGOS, LONG_CHAU_BLUE, VACCINE_LOGO, type LogoFile } from "@/demo/brands";
import { COMPANY, COMPANY_COPY } from "@/demo/company";
import { MEETING_ROOM } from "@/engine/presets";
import { floorY, type FloorIndex } from "@/engine/levels";
import { fmt, t, useLocale, type Message } from "@/i18n";
import { signFitsFrame } from "./signGuard";
import { makeNetworkBoardTexture, makeTextTexture } from "./sceneMaterials";
import { geo, glowMat, standardMat, woodMat } from "./sceneMaterials";
import { RECEPTION_Z } from "./floorplan";
import { useLogoTexture } from "./brandTextures";

const { x: RX, z: RZ, w: RW, d: RD } = MEETING_ROOM;
/** The lobby, with reception and this wall, is on the ground floor (building/plan.ts RECEPTION). */
const LOBBY_FLOOR: FloorIndex = 0;
const FRONT = RZ + RD / 2 + 0.05;
const PANEL_H = 2.75;
const DOOR_HALF = 1.0;
const PANEL_W = RW / 2 - DOOR_HALF - 0.12;
const LEFT_X = RX - DOOR_HALF - 0.06 - PANEL_W / 2;
const RIGHT_X = RX + DOOR_HALF + 0.06 + PANEL_W / 2;

/** Where the signs and the network display are, for the name tags to keep off them. */
export const BRAND_PANELS = [LEFT_X, RIGHT_X].map((x) => ({ l: x - PANEL_W / 2, r: x + PANEL_W / 2, top: PANEL_H, bottom: 0.5, z: FRONT }));

function Sign({ msg, position, width, color = "#f3eadc", gain = 1.1 }: { msg: Message; position: [number, number, number]; width: number; color?: string; gain?: number }) {
  const locale = useLocale();
  const texture = useMemo(() => makeTextTexture(t(msg), color), [msg, color, locale]); // eslint-disable-line react-hooks/exhaustive-deps -- locale changes the translated text
  useEffect(() => () => texture.dispose(), [texture]);
  const material = useMemo(() => new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthWrite: false, toneMapped: false, color: new THREE.Color(gain, gain, gain) }), [texture, gain]);
  useEffect(() => () => material.dispose(), [material]);
  const ref = useRef<THREE.Mesh>(null);
  const tick = useRef(0);
  useFrame(({ camera }) => {
    if (tick.current++ % 8 !== 0 || !ref.current) return;
    ref.current.visible = signFitsFrame(camera, position[0], position[1], position[2], width, width / 4);
  });
  return <mesh ref={ref} position={position} geometry={geo.plane(width, width / 4)} material={material} renderOrder={3} />;
}

const PLATE_W = PANEL_W * 0.72;
const PLATE_H = 0.54;
/** The logo's height on its plate; the rest is clear space. */
const LOGO_H = PLATE_H * 0.6;
const PLATE_INK = "#1f2a44";
const PLATE_WHITE = "#f4f6fa";
const PLATE_BEZEL = standardMat("#2b303c", 0.35, 0.6);

/** The logo at its own aspect ratio, sized by height, narrowed (never stretched) if it would crowd the plate. */
function LogoFace({ texture, aspect, file }: { texture: THREE.Texture; aspect: number; file: string }) {
  const w = Math.min(LOGO_H * aspect, PLATE_W * 0.78);
  const material = useMemo(() => new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthWrite: false, toneMapped: false }), [texture]);
  useEffect(() => () => material.dispose(), [material]);
  return <mesh name="brand-wall-logo" userData={{ logo: file }} position={[0, 0, 0.004]} geometry={geo.plane(w, w / aspect)} material={material} renderOrder={3} />;
}

function TextFace({ msg }: { msg: Message }) {
  const locale = useLocale();
  const texture = useMemo(() => makeTextTexture(t(msg), PLATE_INK), [msg, locale]); // eslint-disable-line react-hooks/exhaustive-deps -- locale changes the translated text
  const material = useMemo(() => new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthWrite: false, toneMapped: false }), [texture]);
  useEffect(() => () => { texture.dispose(); material.dispose(); }, [texture, material]);
  const w = PLATE_W * 0.82;
  return <mesh position={[0, 0, 0.004]} geometry={geo.plane(w, w / 4)} material={material} renderOrder={3} />;
}

/** A backlit sign plate: the chain's logo, or `text` when there is no logo file or it failed to load. */
function SignPlate({ text, logo, position, plate = PLATE_WHITE }: { text: Message; logo?: LogoFile; position: [number, number, number]; plate?: string }) {
  const ref = useRef<THREE.Group>(null);
  const tick = useRef(0);
  useFrame(({ camera }) => {
    if (tick.current++ % 8 !== 0 || !ref.current) return;
    ref.current.visible = signFitsFrame(camera, position[0], position[1], position[2], PLATE_W, PLATE_H);
  });
  return (
    <group ref={ref} position={position}>
      <mesh position={[0, 0, -0.02]} geometry={geo.box(PLATE_W + 0.06, PLATE_H + 0.06, 0.04)} material={PLATE_BEZEL} />
      <mesh position={[0, 0, 0.001]} geometry={geo.plane(PLATE_W, PLATE_H)} material={glowMat(plate, plate === PLATE_WHITE ? 1.02 : 1)} />
      {logo ? <PlateContent text={text} logo={logo} /> : <TextFace msg={text} />}
    </group>
  );
}

function PlateContent({ text, logo }: { text: Message; logo: LogoFile }) {
  const texture = useLogoTexture(logo);
  return texture ? <LogoFace texture={texture} aspect={logo.aspect} file={logo.file} /> : <TextFace msg={text} />;
}

/** "622 FPT Shop · 2,741 … · 244 …", with the as-of date, on a lit display. */
function NetworkBoard({ position, width }: { position: [number, number, number]; width: number }) {
  const locale = useLocale();
  const height = width * 0.5;
  const texture = useMemo(() => makeNetworkBoardTexture(
    [
      { value: fmt.int(COMPANY.network.fptShopStores), label: t(COMPANY_COPY.fptShop) },
      { value: fmt.int(COMPANY.network.longChauPharmacies), label: t(COMPANY_COPY.longChau) },
      { value: fmt.int(COMPANY.network.vaccinationCentres), label: t(COMPANY_COPY.vaccine) },
    ],
    t(COMPANY_COPY.asOf),
  ), [locale]); // eslint-disable-line react-hooks/exhaustive-deps -- locale changes the formatted copy
  useEffect(() => () => texture.dispose(), [texture]);
  const material = useMemo(() => new THREE.MeshBasicMaterial({ map: texture, toneMapped: false, color: new THREE.Color(1.15, 1.15, 1.15) }), [texture]);
  return (
    <group position={position}>
      <mesh position={[0, 0, -0.015]} geometry={geo.box(width + 0.1, height + 0.1, 0.03)} material={standardMat("#1c2030", 0.4, 0.5)} />
      <mesh position={[0, 0, 0.002]} geometry={geo.plane(width, height)} material={material} />
    </group>
  );
}

export function BrandWall() {
  // The brand wall is the ground-floor lobby's: its height comes from that floor, and it says so (userData.floor).
  return (
    <group name="brand-wall" position={[0, floorY(LOBBY_FLOOR), 0]} userData={{ floor: LOBBY_FLOOR }}>
      {/* Left panel: the chains, each on its own backlit plate with its real logo. */}
      <mesh castShadow position={[LEFT_X, PANEL_H / 2, FRONT]} geometry={geo.box(PANEL_W, PANEL_H, 0.08)} material={woodMat()} />
      <SignPlate text={COMPANY_COPY.fptShop} logo={BRAND_LOGOS.fptShop.onLight} position={[LEFT_X, 2.3, FRONT + 0.07]} />
      <SignPlate text={COMPANY_COPY.longChau} logo={BRAND_LOGOS.longChau.onDark} plate={BRAND_LOGOS.longChau.plate ?? LONG_CHAU_BLUE} position={[LEFT_X, 1.6, FRONT + 0.07]} />
      <SignPlate text={COMPANY_COPY.vaccine} logo={VACCINE_LOGO} position={[LEFT_X, 0.9, FRONT + 0.07]} />
      {/* Right panel: the company and its published network. */}
      <mesh castShadow position={[RIGHT_X, PANEL_H / 2, FRONT]} geometry={geo.box(PANEL_W, PANEL_H, 0.08)} material={woodMat()} />
      <SignPlate text={COMPANY_COPY.name} position={[RIGHT_X, 2.32, FRONT + 0.07]} />
      <Sign msg={COMPANY_COPY.city} position={[RIGHT_X, 1.84, FRONT + 0.05]} width={PANEL_W * 0.46} color="#d9c9a8" />
      <NetworkBoard position={[RIGHT_X, 0.8, FRONT + 0.05]} width={PANEL_W * 0.7} />
      {/* A thin warm line at the head of both panels. */}
      <mesh position={[RX, PANEL_H - 0.03, FRONT + 0.05]} geometry={geo.box(RW - 0.2, 0.018, 0.02)} material={glowMat("#ffe2c0", 1.1)} />
      {/* Reception: the name on the desk, facing whoever walks in. */}
      <Sign msg={COMPANY_COPY.name} position={[0, 0.72, RECEPTION_Z + 0.415]} width={1.9} gain={1.2} />
    </group>
  );
}
