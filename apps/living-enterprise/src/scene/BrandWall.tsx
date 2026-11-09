/**
 * The company's presence in the office. Owner decisions: the REAL logos (2026-11-07), the official files the owner supplied (2026-11-09;
 * public/brand/, mapping in demo/brands.ts), each on a backlit sign plate with a thin bezel, in the file's native colours and aspect
 * ratio. Long Châu's and Tiêm chủng's files bring their own ground and fill their plates; FPT Shop stands on a white plate; FPT Retail on
 * a white board. A logo that fails to load falls back to its text. Every fact and name comes from demo/company.ts, so the published
 * network figures show here with their as-of date and are never retyped.
 *
 * Where (review r3-2: "a bare wood panel"): the logos stood on the left panel, at eye height. A meeting pod stands right against that
 * panel (zones.ts `f0-hub-l`), so from any distance they were behind its glass, its slats, its light and its screen; and close by the
 * size rule of signGuard.ts took them away altogether. The open side of the back centre is the right one, with nothing higher than
 * file cabinets before it (2.2 m with what stands on them), so the signs are there, over the cabinets, on a taller wood wall
 * (companyBoard.ts BRAND_SIGNS). A sign mounted on a wall is part of the room: it is there from every camera, however near (only a
 * floating label may step aside, signGuard.ts).
 *
 * The default view is on another floor, so the company has its own sign there (`CompanyBoard`, owner: the company's logo must be
 * visible in the default view): a backlit board on the head of the glass meeting room, drawn by the floor's storey.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { BRAND_LOGOS, COMPANY_LOGO, PLATE_WHITE, VACCINE_LOGO, type LogoFile } from "@/demo/brands";
import { COMPANY, COMPANY_COPY } from "@/demo/company";
import { MEETING_ROOM } from "@/engine/presets";
import { floorY, type FloorIndex } from "@/engine/levels";
import { fmt, t, useLocale, type Message } from "@/i18n";
import { signFitsFrame } from "./signGuard";
import { makeNetworkBoardTexture, makeTextTexture } from "./sceneMaterials";
import { geo, glowMat, standardMat, woodMat } from "./sceneMaterials";
import { RECEPTION_Z } from "./floorplan";
import { loadLogoImage, makeBoardTexture, useLogoTexture } from "./brandTextures";
import { BRAND_SIGNS, COMPANY_BOARD } from "./companyBoard";

const { x: RX, z: RZ, w: RW, d: RD } = MEETING_ROOM;
/** The lobby, with reception and this wall, is on the ground floor (building/plan.ts RECEPTION). */
const LOBBY_FLOOR: FloorIndex = 0;
const FRONT = RZ + RD / 2 + 0.05;
const PANEL_H = 2.75;
const DOOR_HALF = 1.0;
const PANEL_W = RW / 2 - DOOR_HALF - 0.12;
const LEFT_X = RX - DOOR_HALF - 0.06 - PANEL_W / 2;

/** The logo's height on a plate it does not fill; the rest is clear space. */
const LOGO_SHARE = 0.62;

/** Where the signs and the network display are, for the name tags to keep off them. */
export const BRAND_PANELS = [
  { l: LEFT_X - PANEL_W / 2, r: LEFT_X + PANEL_W / 2, top: PANEL_H, bottom: 0.5, z: FRONT },
  { l: BRAND_SIGNS.wall.l, r: BRAND_SIGNS.wall.r, top: BRAND_SIGNS.wall.top, bottom: BRAND_SIGNS.bottom, z: FRONT },
];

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

const PLATE_INK = "#1f2a44";
const PLATE_BEZEL = standardMat("#2b303c", 0.35, 0.6);

interface PlateSize { w: number; h: number }

/** The logo at its own aspect ratio, sized by height: the whole plate when `fills` (the file has its own ground), else with clear space. */
function LogoFace({ texture, logo, size, fills }: { texture: THREE.Texture; logo: LogoFile; size: PlateSize; fills: boolean }) {
  const h = fills ? size.h : size.h * LOGO_SHARE;
  const w = h * logo.aspect;
  const material = useMemo(() => new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthWrite: false, toneMapped: false }), [texture]);
  useEffect(() => () => material.dispose(), [material]);
  return <mesh name="brand-wall-logo" userData={{ logo: logo.file }} position={[0, 0, 0.004]} geometry={geo.plane(w, h)} material={material} renderOrder={3} />;
}

function TextFace({ msg, size }: { msg: Message; size: PlateSize }) {
  const locale = useLocale();
  const texture = useMemo(() => makeTextTexture(t(msg), PLATE_INK), [msg, locale]); // eslint-disable-line react-hooks/exhaustive-deps -- locale changes the translated text
  const material = useMemo(() => new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthWrite: false, toneMapped: false }), [texture]);
  useEffect(() => () => { texture.dispose(); material.dispose(); }, [texture, material]);
  const w = size.w * 0.82;
  return <mesh position={[0, 0, 0.004]} geometry={geo.plane(w, w / 4)} material={material} renderOrder={3} />;
}

/** A backlit sign plate: the chain's logo, or its name while the file loads or when it failed. */
function SignPlate({ text, logo, size, fills, position, plate = PLATE_WHITE }: { text: Message; logo: LogoFile; size: PlateSize; fills: boolean; position: [number, number, number]; plate?: string }) {
  const texture = useLogoTexture(logo);
  return (
    <group position={position}>
      <mesh position={[0, 0, -0.02]} geometry={geo.box(size.w + 0.06, size.h + 0.06, 0.04)} material={PLATE_BEZEL} />
      <mesh position={[0, 0, 0.001]} geometry={geo.plane(size.w, size.h)} material={glowMat(plate, 1)} />
      {texture ? <LogoFace texture={texture} logo={logo} size={size} fills={fills} /> : <TextFace msg={text} size={size} />}
    </group>
  );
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

const BOARD_BEZEL = standardMat("#1b2036", 0.4, 0.55);

/**
 * The company on one backlit white board: the official logo (the file as it is, at its own aspect; it holds the name). Two draw calls:
 * the board's face (one canvas) and its frame. Falls back to the name alone when the logo file fails.
 */
function Board({ name, x, y, z, w, h }: { name: string; x: number; y: number; z: number; w: number; h: number }) {
  const locale = useLocale();
  const [image, setImage] = useState<HTMLImageElement | "none" | null>(null);
  useEffect(() => {
    let alive = true;
    void loadLogoImage(COMPANY_LOGO).then((img) => { if (alive) setImage(img ?? "none"); });
    return () => { alive = false; };
  }, []);
  const texture = useMemo(() => {
    if (!image) return null;
    return makeBoardTexture(t(COMPANY_COPY.name), image === "none" ? null : { image, aspect: COMPANY_LOGO.aspect }, w / h);
  }, [image, locale, w, h]); // eslint-disable-line react-hooks/exhaustive-deps -- locale changes the translated text
  useEffect(() => () => texture?.dispose(), [texture]);
  const material = useMemo(() => (texture ? new THREE.MeshBasicMaterial({ map: texture, toneMapped: false }) : null), [texture]);
  useEffect(() => () => material?.dispose(), [material]);
  if (!material) return null;
  return (
    <group name={name} position={[x, y, z]}>
      <mesh position={[0, 0, -0.03]} geometry={geo.box(w + 0.1, h + 0.1, 0.05)} material={BOARD_BEZEL} />
      <mesh name={`${name}-face`} userData={{ logo: image === "none" ? null : COMPANY_LOGO.file }} position={[0, 0, 0.001]} geometry={geo.plane(w, h)} material={material} />
    </group>
  );
}

/** The company on the default floor, standing on the head rail of the glass meeting room (companyBoard.ts for where and why). */
export function CompanyBoard() {
  return <Board name="company-board" {...COMPANY_BOARD} />;
}

export function BrandWall() {
  const { wall, board, network, plates } = BRAND_SIGNS;
  const { fptShop: shop, longChau } = BRAND_LOGOS;
  // The brand wall is the ground-floor lobby's: its height comes from that floor, and it says so (userData.floor).
  return (
    <group name="brand-wall" position={[0, floorY(LOBBY_FLOOR), 0]} userData={{ floor: LOBBY_FLOOR }}>
      {/* Left of the door: a plain panel, a meeting pod stands against it. */}
      <mesh castShadow position={[LEFT_X, PANEL_H / 2, FRONT]} geometry={geo.box(PANEL_W, PANEL_H, 0.08)} material={woodMat()} />
      <mesh position={[LEFT_X, PANEL_H - 0.03, FRONT + 0.05]} geometry={geo.box(PANEL_W - 0.1, 0.018, 0.02)} material={glowMat("#ffe2c0", 1.1)} />
      {/* Right of the door, over the cabinets: the company and its published network, and each chain on its own backlit plate with its official logo. */}
      <mesh castShadow position={[(wall.l + wall.r) / 2, wall.top / 2, FRONT]} geometry={geo.box(wall.r - wall.l, wall.top, 0.08)} material={woodMat()} />
      <mesh position={[(wall.l + wall.r) / 2, wall.top - 0.03, FRONT + 0.05]} geometry={geo.box(wall.r - wall.l - 0.1, 0.018, 0.02)} material={glowMat("#ffe2c0", 1.1)} />
      <Board name="brand-wall-board" x={board.x} y={board.y} z={FRONT + 0.07} w={board.w} h={board.h} />
      <NetworkBoard position={[network.x, network.y, FRONT + 0.05]} width={network.w} />
      <SignPlate text={COMPANY_COPY.fptShop} logo={shop.logo} plate={shop.plate} fills={shop.ownGround} size={plates[0]!} position={[plates[0]!.x, plates[0]!.y, FRONT + 0.07]} />
      <SignPlate text={COMPANY_COPY.longChau} logo={longChau.logo} plate={longChau.plate} fills={longChau.ownGround} size={plates[1]!} position={[plates[1]!.x, plates[1]!.y, FRONT + 0.07]} />
      <SignPlate text={COMPANY_COPY.vaccine} logo={VACCINE_LOGO} fills size={plates[2]!} position={[plates[2]!.x, plates[2]!.y, FRONT + 0.07]} />
      {/* Reception: the name on the desk, facing whoever walks in. */}
      <Sign msg={COMPANY_COPY.name} position={[0, 0.72, RECEPTION_Z + 0.415]} width={1.9} gain={1.2} />
    </group>
  );
}
