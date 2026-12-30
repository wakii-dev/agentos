import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { RectAreaLightUniformsLib } from "three/addons/lights/RectAreaLightUniformsLib.js";
import {
  createBrushedMetalTexture,
  createContactShadowTexture,
  createDeskMatTexture,
  createEnvironmentDomeTexture,
  createFloorGridTexture,
  createWalnutDeskTextures,
  drawSpatialScreen,
  drawWingPanel,
  type DeskFinishId,
  type SpatialScreenData,
  type VREnvironmentId,
  type WingSummaryData,
} from "./vrDeskTextures";

export type { DeskFinishId, VREnvironmentId };
export type VRCameraPresetId = "vr" | "overview" | "focus" | "top";
export type VRScreenLayoutId = "triple" | "dual" | "ultrawide";

export interface VRDeskCustomConfig {
  deskFinish: DeskFinishId;
  environment: VREnvironmentId;
  accentColor: string;
  screenLayout: VRScreenLayoutId;
  deskHeight: number; // 0.70 .. 0.86 m
  screenDistance: number; // 0.95 .. 1.45 m
  lampBrightness: number; // 0 .. 2.5
  showLamp: boolean;
  showSpeakers: boolean;
  showMug: boolean;
  showHeadset: boolean;
  showPlant: boolean;
  showChair: boolean;
  showKeyboard: boolean;
  showTrackpad: boolean;
  showDeskMat: boolean;
  showGlowBar: boolean;
  showDust: boolean;
  showLeftPanel: boolean;
  showCenterPanel: boolean;
  showRightPanel: boolean;
  showTopHud: boolean;
  showBottomDock: boolean;
  showInboxTab: boolean;
  showBotsTab: boolean;
  showTasksTab: boolean;
  showTicketsTab: boolean;
  showSecondSessionTab: boolean;
  showDispatchTab: boolean;
  showToolsTab: boolean;
  showCustomTab: boolean;
  showQuickPrompts: boolean;
  showClock: boolean;
  showKpiStrip: boolean;
  freeLayout: boolean;
  snapToGrid: boolean;
  quietMode: boolean;
  autoEnvByTime: boolean;
  statusAwareLed: boolean;
  defaultLeftTab: "inbox" | "bots" | "tasks" | "tickets";
  defaultRightTab: "session" | "dispatch" | "tools" | "customize";
  headTrack: boolean;
  showVisor: boolean;
  uiCurve: number; // 0 .. 24 deg
  uiScale: number; // 0.86 .. 1.10
  uiOpacity: number; // 0.78 .. 0.98
}

export const DEFAULT_VR_DESK_CONFIG: VRDeskCustomConfig = {
  deskFinish: "walnut",
  environment: "studio",
  accentColor: "#38bdf8",
  screenLayout: "triple",
  deskHeight: 0.76,
  screenDistance: 1.16,
  lampBrightness: 1.6,
  showLamp: true,
  showSpeakers: true,
  showMug: true,
  showHeadset: true,
  showPlant: true,
  showChair: true,
  showKeyboard: true,
  showTrackpad: true,
  showDeskMat: true,
  showGlowBar: true,
  showDust: true,
  showLeftPanel: true,
  showCenterPanel: true,
  showRightPanel: true,
  showTopHud: true,
  showBottomDock: true,
  showInboxTab: true,
  showBotsTab: true,
  showTasksTab: true,
  showTicketsTab: true,
  showSecondSessionTab: true,
  showDispatchTab: true,
  showToolsTab: true,
  showCustomTab: true,
  showQuickPrompts: true,
  showClock: true,
  showKpiStrip: true,
  freeLayout: false,
  snapToGrid: true,
  quietMode: false,
  autoEnvByTime: false,
  statusAwareLed: true,
  defaultLeftTab: "inbox",
  defaultRightTab: "dispatch",
  headTrack: true,
  showVisor: true,
  uiCurve: 14,
  uiScale: 1,
  uiOpacity: 0.92,
};

const VR_PREFS_PREFIX = "agentos.vr_desk_prefs.v1.";

export function loadVRDeskConfig(userKey?: string | null): VRDeskCustomConfig {
  try {
    const key = `${VR_PREFS_PREFIX}${(userKey || "anon").trim().toLowerCase()}`;
    const raw = window.localStorage.getItem(key);
    if (!raw) return { ...DEFAULT_VR_DESK_CONFIG };
    const p = JSON.parse(raw) as Partial<VRDeskCustomConfig>;
    return {
      deskFinish:
        p.deskFinish === "oak" || p.deskFinish === "obsidian" || p.deskFinish === "carbon"
          ? p.deskFinish
          : "walnut",
      environment:
        p.environment === "mountain" || p.environment === "obsidian"
          ? p.environment
          : "studio",
      accentColor: typeof p.accentColor === "string" && /^#[0-9a-f]{6}$/i.test(p.accentColor)
        ? p.accentColor
        : "#38bdf8",
      screenLayout:
        p.screenLayout === "dual" || p.screenLayout === "ultrawide"
          ? p.screenLayout
          : "triple",
      deskHeight:
        typeof p.deskHeight === "number" && Number.isFinite(p.deskHeight)
          ? Math.max(0.7, Math.min(0.86, p.deskHeight))
          : 0.76,
      screenDistance:
        typeof p.screenDistance === "number" && Number.isFinite(p.screenDistance)
          ? Math.max(0.95, Math.min(1.45, p.screenDistance))
          : 1.16,
      lampBrightness:
        typeof p.lampBrightness === "number" && Number.isFinite(p.lampBrightness)
          ? Math.max(0, Math.min(2.5, p.lampBrightness))
          : 1.6,
      showLamp: p.showLamp !== false,
      showSpeakers: p.showSpeakers !== false,
      showMug: p.showMug !== false,
      showHeadset: p.showHeadset !== false,
      showPlant: p.showPlant !== false,
      showChair: p.showChair !== false,
      showKeyboard: p.showKeyboard !== false,
      showTrackpad: p.showTrackpad !== false,
      showDeskMat: p.showDeskMat !== false,
      showGlowBar: p.showGlowBar !== false,
      showDust: p.showDust !== false,
      showLeftPanel: p.showLeftPanel !== false,
      showCenterPanel: p.showCenterPanel !== false,
      showRightPanel: p.showRightPanel !== false,
      showTopHud: p.showTopHud !== false,
      showBottomDock: p.showBottomDock !== false,
      showInboxTab: p.showInboxTab !== false,
      showBotsTab: p.showBotsTab !== false,
      showTasksTab: p.showTasksTab !== false,
      showTicketsTab: p.showTicketsTab !== false,
      showSecondSessionTab: p.showSecondSessionTab !== false,
      showDispatchTab: p.showDispatchTab !== false,
      showToolsTab: p.showToolsTab !== false,
      showCustomTab: p.showCustomTab !== false,
      showQuickPrompts: p.showQuickPrompts !== false,
      showClock: p.showClock !== false,
      showKpiStrip: p.showKpiStrip !== false,
      freeLayout: Boolean(p.freeLayout),
      snapToGrid: p.snapToGrid !== false,
      quietMode: Boolean(p.quietMode),
      autoEnvByTime: Boolean(p.autoEnvByTime),
      statusAwareLed: p.statusAwareLed !== false,
      defaultLeftTab:
        p.defaultLeftTab === "bots" || p.defaultLeftTab === "tasks" || p.defaultLeftTab === "tickets"
          ? p.defaultLeftTab
          : "inbox",
      defaultRightTab:
        p.defaultRightTab === "session" || p.defaultRightTab === "tools" || p.defaultRightTab === "customize"
          ? p.defaultRightTab
          : "dispatch",
      headTrack: p.headTrack !== false,
      showVisor: p.showVisor !== false,
      uiCurve:
        typeof p.uiCurve === "number" && Number.isFinite(p.uiCurve)
          ? Math.max(0, Math.min(24, p.uiCurve))
          : 14,
      uiScale:
        typeof p.uiScale === "number" && Number.isFinite(p.uiScale)
          ? Math.max(0.86, Math.min(1.1, p.uiScale))
          : 1,
      uiOpacity:
        typeof p.uiOpacity === "number" && Number.isFinite(p.uiOpacity)
          ? Math.max(0.78, Math.min(0.98, p.uiOpacity))
          : 0.92,
    };
  } catch {
    return { ...DEFAULT_VR_DESK_CONFIG };
  }
}

export function saveVRDeskConfig(userKey: string | null | undefined, cfg: VRDeskCustomConfig) {
  try {
    const key = `${VR_PREFS_PREFIX}${(userKey || "anon").trim().toLowerCase()}`;
    window.localStorage.setItem(key, JSON.stringify(cfg));
  } catch {
    /* ignore storage quota failures */
  }
}

export interface VRDeskSceneCallbacks {
  onSelectScreen?: (slotIndex: number) => void;
  onClickWing?: (side: "left" | "right") => void;
  onHoverChange?: (label: string | null) => void;
  onContextLost?: (lost: boolean) => void;
}

export interface VRDeskStatePayload {
  screens: SpatialScreenData[];
  wings: WingSummaryData;
}

const CAMERA_PRESETS: Record<
  VRCameraPresetId,
  { pos: [number, number, number]; target: [number, number, number]; fov: number }
> = {
  // Seated first-person VR headset perspective: behind keyboard looking into curved spatial displays
  vr: { pos: [0, 1.32, 1.34], target: [0, 1.24, -1.05], fov: 62 },
  // 3/4 architectural studio overview showing full sculptural desk, chair, accessories & curved monitors
  overview: { pos: [2.75, 2.08, 3.1], target: [0, 0.96, -0.2], fov: 50 },
  // Closer inspection of primary spatial workspace display
  focus: { pos: [0, 1.34, 0.42], target: [0, 1.3, -1.15], fov: 56 },
  // Elevated spatial layout map angle
  top: { pos: [0, 4.35, 1.9], target: [0, 0.72, -0.35], fov: 48 },
};

const DESK_HEIGHT = 0.76;
const DESK_THICKNESS = 0.046;
const DESK_TOP_Y = DESK_HEIGHT;

// Pre-allocated scratch math helpers to avoid GC inside requestAnimationFrame
const _v3 = new THREE.Vector3();
const _v3b = new THREE.Vector3();
const _mat4 = new THREE.Matrix4();
const _quat = new THREE.Quaternion();
const _euler = new THREE.Euler();
const _scale = new THREE.Vector3();
const _pointer = new THREE.Vector2();

function detectSoftwareGl(): boolean {
  try {
    const canvas = document.createElement("canvas");
    const gl = canvas.getContext("webgl2") || canvas.getContext("webgl");
    if (!gl) return true;
    const ext = gl.getExtension("WEBGL_debug_renderer_info");
    const param = ext ? ext.UNMASKED_RENDERER_WEBGL : gl.RENDERER;
    const gpu = String(gl.getParameter(param) || "");
    gl.getExtension("WEBGL_lose_context")?.loseContext();
    return /SwiftShader|llvmpipe|softpipe|Software|Basic Render/i.test(gpu);
  } catch {
    return true;
  }
}

export function isWebGLAvailable(): boolean {
  if (typeof window === "undefined" || typeof document === "undefined") return false;
  try {
    const c = document.createElement("canvas");
    const gl = c.getContext("webgl2") || c.getContext("webgl");
    if (!gl) return false;
    gl.getExtension("WEBGL_lose_context")?.loseContext();
    return true;
  } catch {
    return false;
  }
}

function makeCurvedPanelGeometry(
  width: number,
  height: number,
  radius: number,
  segments = 24,
): THREE.BufferGeometry {
  const arc = width / radius;
  const geo = new THREE.CylinderGeometry(
    radius,
    radius,
    height,
    segments,
    1,
    true,
    -arc / 2,
    arc,
  );
  // Flip normals inward so the curved concave side faces the seated viewer at (0, *, 0)
  const pos = geo.attributes.position;
  const uv = geo.attributes.uv;
  for (let i = 0; i < pos.count; i++) {
    // Mirror U horizontally so canvas text reads left-to-right on concave face
    uv.setX(i, 1 - uv.getX(i));
  }
  geo.scale(-1, 1, 1);
  // Re-flip winding order after negative scale
  const idx = geo.index;
  if (idx) {
    for (let i = 0; i < idx.count; i += 3) {
      const a = idx.getX(i + 1);
      const b = idx.getX(i + 2);
      idx.setX(i + 1, b);
      idx.setX(i + 2, a);
    }
    idx.needsUpdate = true;
  }
  geo.computeVertexNormals();
  return geo;
}

export class VRDeskController {
  private container: HTMLElement;
  private renderer: THREE.WebGLRenderer;
  private scene: THREE.Scene;
  private camera: THREE.PerspectiveCamera;
  private controls: OrbitControls;
  private isSoftwareGl: boolean;
  private maxAniso: number;
  private raycaster = new THREE.Raycaster();

  private callbacks: VRDeskSceneCallbacks;
  private envId: VREnvironmentId = "studio";
  private deskFinish: DeskFinishId = "walnut";
  private screenLayout: VRScreenLayoutId = "triple";
  private customConfig: VRDeskCustomConfig = { ...DEFAULT_VR_DESK_CONFIG };
  private presetId: VRCameraPresetId = "vr";
  private headTrackEnabled = true;
  private cockpitActive = false;
  private healthAccentHex: string | null = null;

  private deskLiftGroup = new THREE.Group();
  private lampGroupRef!: THREE.Group;
  private lampBulbMat!: THREE.MeshBasicMaterial;
  private speakersGroupRef!: THREE.Group;
  private mugGroupRef!: THREE.Group;
  private headsetGroupRef!: THREE.Group;
  private plantGroupRef!: THREE.Group;
  private chairGroupRef!: THREE.Group;
  private deskMatRef!: THREE.Mesh;
  private keyboardGroupRef!: THREE.Group;
  private trackpadGroupRef!: THREE.Group;
  private glowBarRef!: THREE.Mesh;
  private floorRingMat!: THREE.MeshBasicMaterial;
  private dustMat!: THREE.MeshBasicMaterial;
  private legCols: Array<{ mesh: THREE.Mesh; baseScaleY: number }> = [];
  private deskLiftCur = 0;
  private screenDistCur = 1.16;

  private camGoalPos = new THREE.Vector3(...CAMERA_PRESETS.vr.pos);
  private camGoalTarget = new THREE.Vector3(...CAMERA_PRESETS.vr.target);
  private camGoalFov = CAMERA_PRESETS.vr.fov;
  private isTransitioning = false;

  private headOffsetTarget = new THREE.Vector2(0, 0);
  private headOffsetCur = new THREE.Vector2(0, 0);

  private frameId = 0;
  private disposed = false;
  private lastTime = 0;
  private elapsed = 0;
  private lastScreenRedraw = 0;
  private lastRaycast = 0;

  private keyLight!: THREE.DirectionalLight;
  private hemiLight!: THREE.HemisphereLight;
  private rimLight!: THREE.DirectionalLight;
  private lampLight!: THREE.PointLight;
  private rectSoftboxA: THREE.RectAreaLight | null = null;
  private rectSoftboxB: THREE.RectAreaLight | null = null;

  private deskTopMat!: THREE.MeshStandardMaterial;
  private deskEdgeGlowMat!: THREE.MeshStandardMaterial;
  private floorMat!: THREE.MeshStandardMaterial;
  private envDomeMat!: THREE.MeshBasicMaterial;
  private pmremEnv: THREE.WebGLRenderTarget | null = null;

  private disposables: Array<{ dispose: () => void }> = [];
  private interactables: THREE.Object3D[] = [];
  private hoveredObj: THREE.Object3D | null = null;

  // Spatial screens
  private screenSlots: Array<{
    group: THREE.Group;
    canvas: HTMLCanvasElement;
    tex: THREE.CanvasTexture;
    frameMat: THREE.MeshStandardMaterial;
    grabMat: THREE.MeshBasicMaterial;
    baseY: number;
    phase: number;
    proxy: THREE.Mesh;
  }> = [];

  private wingPanels: Array<{
    side: "left" | "right";
    group: THREE.Group;
    canvas: HTMLCanvasElement;
    tex: THREE.CanvasTexture;
    proxy: THREE.Mesh;
    baseY: number;
    phase: number;
  }> = [];

  private dustMesh: THREE.InstancedMesh | null = null;
  private dustSeeds: Array<{ x: number; y: number; z: number; s: number; phase: number; speed: number }> = [];

  private state: VRDeskStatePayload = {
    screens: [],
    wings: { gates: [], bots: [], issueCount: 0, activeBotId: null },
  };

  private resizeObserver: ResizeObserver;
  private onPointerMoveBound: (e: PointerEvent) => void;
  private onPointerDownBound: (e: PointerEvent) => void;
  private onPointerUpBound: (e: PointerEvent) => void;
  private onPointerLeaveBound: () => void;
  private onContextLostBound: (e: Event) => void;
  private onContextRestoredBound: () => void;
  private pointerDownPos = { x: 0, y: 0 };

  constructor(container: HTMLElement, callbacks: VRDeskSceneCallbacks = {}) {
    this.container = container;
    this.callbacks = callbacks;
    this.isSoftwareGl = detectSoftwareGl();

    const width = Math.max(container.clientWidth, 320);
    const height = Math.max(container.clientHeight, 240);

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x060a14);
    this.scene.fog = new THREE.FogExp2(0x070c18, 0.082);

    this.camera = new THREE.PerspectiveCamera(CAMERA_PRESETS.vr.fov, width / height, 0.08, 60);
    this.camera.position.set(...CAMERA_PRESETS.vr.pos);

    this.renderer = new THREE.WebGLRenderer({
      antialias: !this.isSoftwareGl,
      powerPreference: "high-performance",
      alpha: false,
    });
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.08;
    this.renderer.setPixelRatio(this.isSoftwareGl ? 1 : Math.min(window.devicePixelRatio, 2));
    this.renderer.setSize(width, height);
    this.renderer.shadowMap.enabled = !this.isSoftwareGl;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.maxAniso = this.renderer.capabilities.getMaxAnisotropy();

    this.renderer.domElement.style.display = "block";
    this.renderer.domElement.style.width = "100%";
    this.renderer.domElement.style.height = "100%";
    this.renderer.domElement.setAttribute("data-testid", "vr-desk-canvas");
    container.appendChild(this.renderer.domElement);

    // Studio environment reflection on every device
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    const roomEnv = new RoomEnvironment();
    this.pmremEnv = pmrem.fromScene(roomEnv, 0.04);
    this.scene.environment = this.pmremEnv.texture;
    roomEnv.dispose();
    pmrem.dispose();

    // Smooth damped OrbitControls
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = !this.isSoftwareGl;
    this.controls.dampingFactor = 0.06;
    this.controls.enablePan = true;
    this.controls.minDistance = 0.65;
    this.controls.maxDistance = 6.8;
    this.controls.minPolarAngle = 0.22;
    this.controls.maxPolarAngle = Math.PI * 0.49;
    this.controls.target.set(...CAMERA_PRESETS.vr.target);
    this.controls.update();

    this.controls.addEventListener("start", () => {
      this.isTransitioning = false;
    });

    this.buildLights();
    this.buildEnvironment();
    this.buildDeskAndHardware();
    this.buildChair();
    this.buildSpatialScreens();
    this.buildWingPanels();
    this.buildAmbientParticles();

    if (!this.isSoftwareGl) {
      this.renderer.compile(this.scene, this.camera);
    }

    this.onPointerMoveBound = this.handlePointerMove.bind(this);
    this.onPointerDownBound = this.handlePointerDown.bind(this);
    this.onPointerUpBound = this.handlePointerUp.bind(this);
    this.onPointerLeaveBound = this.handlePointerLeave.bind(this);
    this.onContextLostBound = (e: Event) => {
      e.preventDefault();
      this.callbacks.onContextLost?.(true);
    };
    this.onContextRestoredBound = () => {
      this.callbacks.onContextLost?.(false);
    };

    const dom = this.renderer.domElement;
    dom.addEventListener("pointermove", this.onPointerMoveBound);
    dom.addEventListener("pointerdown", this.onPointerDownBound);
    dom.addEventListener("pointerup", this.onPointerUpBound);
    dom.addEventListener("pointerleave", this.onPointerLeaveBound);
    dom.addEventListener("webglcontextlost", this.onContextLostBound);
    dom.addEventListener("webglcontextrestored", this.onContextRestoredBound);

    this.resizeObserver = new ResizeObserver(() => this.handleResize());
    this.resizeObserver.observe(container);

    this.applyEnvironment("studio");
    this.lastTime = performance.now();
    this.tick();
  }

  private track<T extends { dispose: () => void }>(item: T): T {
    this.disposables.push(item);
    return item;
  }

  private buildLights() {
    this.hemiLight = new THREE.HemisphereLight(0x8bb8ff, 0x1e2433, 0.72);
    this.scene.add(this.hemiLight);

    // Warm directional key light with tight shadow frustum
    this.keyLight = new THREE.DirectionalLight(0xffdfb8, 1.85);
    this.keyLight.position.set(3.2, 4.6, 2.8);
    this.keyLight.castShadow = !this.isSoftwareGl;
    this.keyLight.shadow.mapSize.set(1024, 1024);
    this.keyLight.shadow.camera.near = 0.5;
    this.keyLight.shadow.camera.far = 14;
    const d = 3.8;
    this.keyLight.shadow.camera.left = -d;
    this.keyLight.shadow.camera.right = d;
    this.keyLight.shadow.camera.top = d;
    this.keyLight.shadow.camera.bottom = -d;
    this.keyLight.shadow.bias = -0.0005;
    this.keyLight.shadow.normalBias = 0.02;
    this.scene.add(this.keyLight);

    // Cool rim light separating desk and floating displays from background
    this.rimLight = new THREE.DirectionalLight(0x52c4ff, 1.1);
    this.rimLight.position.set(-3.4, 2.6, -2.8);
    this.scene.add(this.rimLight);

    // Warm local architect desk lamp pool
    this.lampLight = new THREE.PointLight(0xffc98b, 1.6, 3.6, 2);
    this.lampLight.position.set(-0.88, DESK_TOP_Y + 0.44, -0.08);
    this.scene.add(this.lampLight);

    if (!this.isSoftwareGl) {
      RectAreaLightUniformsLib.init();
      this.rectSoftboxA = new THREE.RectAreaLight(0x9bd7ff, 2.2, 2.6, 1.0);
      this.rectSoftboxA.position.set(0, 2.6, -1.5);
      this.rectSoftboxA.lookAt(0, DESK_TOP_Y, -0.1);
      this.scene.add(this.rectSoftboxA);

      this.rectSoftboxB = new THREE.RectAreaLight(0xffdcb0, 1.5, 1.8, 1.1);
      this.rectSoftboxB.position.set(2.4, 1.9, 1.6);
      this.rectSoftboxB.lookAt(0, DESK_TOP_Y + 0.1, 0);
      this.scene.add(this.rectSoftboxB);
    }
  }

  private buildEnvironment() {
    // Sky dome (procedural equirectangular CanvasTexture — zero external HDR/PNG)
    const domeGeo = this.track(new THREE.SphereGeometry(28, 36, 20));
    const domeTex = this.track(createEnvironmentDomeTexture(this.envId));
    this.envDomeMat = this.track(
      new THREE.MeshBasicMaterial({ map: domeTex, side: THREE.BackSide, depthWrite: false, fog: false }),
    );
    const dome = new THREE.Mesh(domeGeo, this.envDomeMat);
    this.scene.add(dome);

    // Architectural studio radial floor platform
    const floorTex = this.track(createFloorGridTexture(this.maxAniso, this.envId));
    const floorGeo = this.track(new THREE.CircleGeometry(14, 64));
    this.floorMat = this.track(
      new THREE.MeshStandardMaterial({
        map: floorTex,
        roughness: 0.72,
        metalness: 0.18,
      }),
    );
    const floor = new THREE.Mesh(floorGeo, this.floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = 0;
    floor.receiveShadow = true;
    this.scene.add(floor);

    // Subtle elevated inner XR tracking mat ring (polygonOffset prevents z-fighting)
    const ringGeo = this.track(new THREE.RingGeometry(1.78, 1.815, 72));
    this.floorRingMat = this.track(
      new THREE.MeshBasicMaterial({
        color: 0x38bdf8,
        transparent: true,
        opacity: 0.28,
        side: THREE.DoubleSide,
        depthWrite: false,
        polygonOffset: true,
        polygonOffsetFactor: -1,
        polygonOffsetUnits: -1,
      }),
    );
    const ring = new THREE.Mesh(ringGeo, this.floorRingMat);
    ring.rotation.x = -Math.PI / 2;
    ring.position.y = 0.004;
    this.scene.add(ring);

    // Soft radial contact shadow under desk footprint
    const shadowTex = this.track(createContactShadowTexture());
    const deskShadowGeo = this.track(new THREE.PlaneGeometry(3.4, 2.2));
    const deskShadowMat = this.track(
      new THREE.MeshBasicMaterial({
        map: shadowTex,
        transparent: true,
        opacity: 0.65,
        depthWrite: false,
        polygonOffset: true,
        polygonOffsetFactor: -2,
        polygonOffsetUnits: -2,
      }),
    );
    const deskShadow = new THREE.Mesh(deskShadowGeo, deskShadowMat);
    deskShadow.rotation.x = -Math.PI / 2;
    deskShadow.position.set(0, 0.002, -0.18);
    this.scene.add(deskShadow);
  }

  private buildDeskAndHardware() {
    const deskGroup = new THREE.Group();
    const walnut = createWalnutDeskTextures(this.maxAniso, this.deskFinish);
    this.track(walnut.map);
    this.track(walnut.bumpMap);
    this.track(walnut.roughnessMap);

    const metalTex = this.track(createBrushedMetalTexture(this.maxAniso, "#4e5868"));
    const darkAnodized = this.track(
      new THREE.MeshStandardMaterial({
        color: 0x262c38,
        map: metalTex,
        metalness: 0.84,
        roughness: 0.34,
      }),
    );
    const titaniumMat = this.track(
      new THREE.MeshStandardMaterial({
        color: 0x9aa6b8,
        metalness: 0.88,
        roughness: 0.24,
      }),
    );
    const brassMat = this.track(
      new THREE.MeshStandardMaterial({
        color: 0xc9a05d,
        metalness: 0.9,
        roughness: 0.26,
      }),
    );
    this.deskTopMat = this.track(
      new THREE.MeshStandardMaterial({
        map: walnut.map,
        bumpMap: walnut.bumpMap,
        bumpScale: 0.004,
        roughnessMap: walnut.roughnessMap,
        roughness: 0.68,
        metalness: 0.06,
      }),
    );

    // 1. Sculpted ergonomic curved desktop via ExtrudeGeometry with bevels
    const w = 2.42;
    const dFront = 0.44;
    const dBack = -0.48;
    const shape = new THREE.Shape();
    shape.moveTo(-w / 2, dBack);
    shape.lineTo(w / 2, dBack);
    shape.quadraticCurveTo(w / 2 + 0.06, 0, w / 2 - 0.08, dFront);
    shape.quadraticCurveTo(0, dFront - 0.16, -w / 2 + 0.08, dFront);
    shape.quadraticCurveTo(-w / 2 - 0.06, 0, -w / 2, dBack);

    const topGeo = this.track(
      new THREE.ExtrudeGeometry(shape, {
        depth: DESK_THICKNESS,
        bevelEnabled: true,
        bevelThickness: 0.008,
        bevelSize: 0.012,
        bevelSegments: 3,
      }),
    );
    topGeo.rotateX(Math.PI / 2);
    const topMesh = new THREE.Mesh(topGeo, this.deskTopMat);
    topMesh.position.y = DESK_TOP_Y;
    topMesh.position.z = -0.16;
    topMesh.castShadow = true;
    topMesh.receiveShadow = true;
    this.deskLiftGroup.add(topMesh);

    // 2. Twin sculpted anodized aluminum T-legs + foot pads flush with ground (y = 0)
    const legX = 0.94;
    const footGeo = this.track(new THREE.BoxGeometry(0.08, 0.028, 0.66));
    const colH = DESK_HEIGHT - DESK_THICKNESS - 0.028;
    const colGeo = this.track(new THREE.BoxGeometry(0.065, colH, 0.095));
    const padGeo = this.track(new THREE.CylinderGeometry(0.026, 0.03, 0.014, 16));
    const gussetGeo = this.track(new THREE.BoxGeometry(0.04, 0.22, 0.05));

    for (const side of [-1, 1]) {
      const lx = side * legX;
      const foot = new THREE.Mesh(footGeo, darkAnodized);
      foot.position.set(lx, 0.028, -0.18);
      foot.castShadow = true;
      foot.receiveShadow = true;
      deskGroup.add(foot);

      const col = new THREE.Mesh(colGeo, darkAnodized);
      col.position.set(lx, 0.028 + colH / 2, -0.22);
      col.castShadow = true;
      deskGroup.add(col);
      this.legCols.push({ mesh: col, baseScaleY: colH });

      const gusset = new THREE.Mesh(gussetGeo, titaniumMat);
      gusset.position.set(lx - side * 0.06, DESK_HEIGHT - 0.14, -0.22);
      gusset.rotation.z = side * 0.55;
      this.deskLiftGroup.add(gusset);

      for (const pz of [-0.46, 0.1]) {
        const pad = new THREE.Mesh(padGeo, titaniumMat);
        pad.position.set(lx, 0.007, pz);
        deskGroup.add(pad);
      }
    }

    // 3. Crossbeam & under-desk cable management tray
    const beam = new THREE.Mesh(this.track(new THREE.BoxGeometry(legX * 2 - 0.06, 0.05, 0.05)), darkAnodized);
    beam.position.set(0, DESK_HEIGHT - 0.09, -0.34);
    this.deskLiftGroup.add(beam);

    const tray = new THREE.Mesh(this.track(new THREE.BoxGeometry(1.16, 0.04, 0.16)), darkAnodized);
    tray.position.set(0, DESK_HEIGHT - 0.11, -0.44);
    this.deskLiftGroup.add(tray);

    // 4. Subtle recessed under-desk accent diffuser bar
    this.deskEdgeGlowMat = this.track(
      new THREE.MeshStandardMaterial({
        color: 0x38bdf8,
        emissive: 0x38bdf8,
        emissiveIntensity: 0.9,
        roughness: 0.4,
        metalness: 0.1,
      }),
    );
    const glowBar = new THREE.Mesh(this.track(new THREE.BoxGeometry(1.75, 0.009, 0.01)), this.deskEdgeGlowMat);
    glowBar.position.set(0, DESK_TOP_Y - DESK_THICKNESS - 0.005, -0.64);
    this.glowBarRef = glowBar;
    this.deskLiftGroup.add(glowBar);

    deskGroup.add(this.deskLiftGroup);

    // 5. Stitched felt desk mat resting flush above tabletop
    const matTex = this.track(createDeskMatTexture(this.maxAniso));
    const matGeo = this.track(new THREE.BoxGeometry(1.06, 0.005, 0.42));
    const deskMatMesh = new THREE.Mesh(
      matGeo,
      this.track(
        new THREE.MeshStandardMaterial({
          map: matTex,
          roughness: 0.94,
          metalness: 0.02,
          polygonOffset: true,
          polygonOffsetFactor: -1,
          polygonOffsetUnits: -1,
        }),
      ),
    );
    deskMatMesh.position.set(0, DESK_TOP_Y + 0.01, -0.02);
    deskMatMesh.receiveShadow = true;
    this.deskMatRef = deskMatMesh;
    this.deskLiftGroup.add(deskMatMesh);

    const surfaceY = DESK_TOP_Y + 0.0125;

    // 6. Composite Mechanical Keyboard (anodized chassis + InstancedMesh keycaps)
    const kbGroup = new THREE.Group();
    kbGroup.position.set(-0.08, surfaceY, 0.03);
    kbGroup.rotation.x = 0.075;
    const kbBase = new THREE.Mesh(this.track(new THREE.BoxGeometry(0.42, 0.016, 0.145)), titaniumMat);
    kbBase.position.y = 0.008;
    kbBase.castShadow = true;
    kbGroup.add(kbBase);

    const kbDeck = new THREE.Mesh(this.track(new THREE.BoxGeometry(0.402, 0.006, 0.128)), darkAnodized);
    kbDeck.position.y = 0.017;
    kbGroup.add(kbDeck);

    const keyGeo = this.track(new THREE.BoxGeometry(0.021, 0.009, 0.02));
    const keyMat = this.track(new THREE.MeshStandardMaterial({ color: 0xd8dee9, roughness: 0.62, metalness: 0.08 }));
    const keyCols = 14;
    const keyRows = 5;
    const totalKeys = keyCols * keyRows;
    const keyInst = new THREE.InstancedMesh(keyGeo, keyMat, totalKeys);
    const colA = new THREE.Color(0x2e3645);
    const colB = new THREE.Color(0x1f2530);
    const colEsc = new THREE.Color(0x38bdf8);
    let kIdx = 0;
    for (let r = 0; r < keyRows; r++) {
      for (let c = 0; c < keyCols; c++) {
        const kx = -0.175 + c * 0.0268;
        const kz = -0.048 + r * 0.024;
        _v3.set(kx, 0.024, kz);
        _scale.set(r === 4 && c === 6 ? 2.2 : 1, 1, 1);
        _quat.identity();
        _mat4.compose(_v3, _quat, _scale);
        keyInst.setMatrixAt(kIdx, _mat4);
        if (r === 0 && c === 0) keyInst.setColorAt(kIdx, colEsc);
        else keyInst.setColorAt(kIdx, r === 0 || c === 0 || c === keyCols - 1 ? colB : colA);
        kIdx++;
      }
    }
    keyInst.instanceMatrix.needsUpdate = true;
    if (keyInst.instanceColor) keyInst.instanceColor.needsUpdate = true;
    keyInst.computeBoundingSphere();
    kbGroup.add(keyInst);
    this.keyboardGroupRef = kbGroup;
    this.deskLiftGroup.add(kbGroup);

    // 7. Sleek Magic-style glass trackpad
    const tpGroup = new THREE.Group();
    tpGroup.position.set(0.28, surfaceY, 0.04);
    tpGroup.rotation.x = 0.06;
    const tpBase = new THREE.Mesh(this.track(new THREE.BoxGeometry(0.16, 0.008, 0.115)), titaniumMat);
    tpBase.position.y = 0.004;
    tpGroup.add(tpBase);
    const tpGlass = new THREE.Mesh(
      this.track(new THREE.BoxGeometry(0.154, 0.003, 0.109)),
      this.track(new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.12, metalness: 0.3 })),
    );
    tpGlass.position.y = 0.0095;
    tpGroup.add(tpGlass);
    this.trackpadGroupRef = tpGroup;
    this.deskLiftGroup.add(tpGroup);

    // 8. Studio Reference Speaker Monitors (Left & Right, multi-part)
    const buildSpeaker = (x: number, rotY: number) => {
      const sp = new THREE.Group();
      sp.position.set(x, DESK_TOP_Y + 0.008, -0.32);
      sp.rotation.y = rotY;
      const isoPad = new THREE.Mesh(this.track(new THREE.BoxGeometry(0.165, 0.016, 0.19)), darkAnodized);
      isoPad.position.y = 0.008;
      sp.add(isoPad);
      const cab = new THREE.Mesh(
        this.track(new THREE.BoxGeometry(0.155, 0.25, 0.175)),
        this.track(new THREE.MeshStandardMaterial({ color: 0x1a202c, roughness: 0.56, metalness: 0.12 })),
      );
      cab.position.y = 0.141;
      cab.castShadow = true;
      sp.add(cab);
      const baffle = new THREE.Mesh(this.track(new THREE.BoxGeometry(0.135, 0.23, 0.012)), darkAnodized);
      baffle.position.set(0, 0.141, 0.088);
      sp.add(baffle);
      const wooferRim = new THREE.Mesh(this.track(new THREE.TorusGeometry(0.044, 0.005, 10, 24)), brassMat);
      wooferRim.position.set(0, 0.102, 0.095);
      sp.add(wooferRim);
      const wooferCone = new THREE.Mesh(
        this.track(new THREE.CylinderGeometry(0.014, 0.041, 0.018, 22)),
        this.track(new THREE.MeshStandardMaterial({ color: 0x101319, roughness: 0.85, metalness: 0.05 })),
      );
      wooferCone.rotation.x = Math.PI / 2;
      wooferCone.position.set(0, 0.102, 0.088);
      sp.add(wooferCone);
      const tweeter = new THREE.Mesh(
        this.track(new THREE.SphereGeometry(0.016, 16, 12)),
        this.track(new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.25, metalness: 0.6 })),
      );
      tweeter.position.set(0, 0.205, 0.094);
      sp.add(tweeter);
      return sp;
    };
    this.speakersGroupRef = new THREE.Group();
    this.speakersGroupRef.add(buildSpeaker(-0.88, 0.36));
    this.speakersGroupRef.add(buildSpeaker(0.88, -0.36));
    this.deskLiftGroup.add(this.speakersGroupRef);

    // 9. Articulated Architect Desk Lamp (LatheGeometry base + TubeGeometry arm + brass hinge)
    const lampGroup = new THREE.Group();
    lampGroup.position.set(-0.98, DESK_TOP_Y + 0.008, 0.02);
    const lampBasePts = [
      new THREE.Vector2(0, 0),
      new THREE.Vector2(0.095, 0),
      new THREE.Vector2(0.09, 0.018),
      new THREE.Vector2(0.032, 0.032),
      new THREE.Vector2(0.024, 0.055),
    ];
    const lampBase = new THREE.Mesh(this.track(new THREE.LatheGeometry(lampBasePts, 24)), darkAnodized);
    lampBase.castShadow = true;
    lampGroup.add(lampBase);

    const armCurve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(0, 0.05, 0),
      new THREE.Vector3(-0.08, 0.28, -0.06),
      new THREE.Vector3(0.08, 0.49, -0.1),
      new THREE.Vector3(0.22, 0.45, -0.08),
    ]);
    const lampArm = new THREE.Mesh(this.track(new THREE.TubeGeometry(armCurve, 24, 0.009, 10, false)), brassMat);
    lampArm.castShadow = true;
    lampGroup.add(lampArm);

    const shadePts = [
      new THREE.Vector2(0.02, 0),
      new THREE.Vector2(0.03, 0.03),
      new THREE.Vector2(0.09, 0.1),
      new THREE.Vector2(0.095, 0.105),
    ];
    const shade = new THREE.Mesh(
      this.track(new THREE.LatheGeometry(shadePts, 24)),
      this.track(new THREE.MeshStandardMaterial({ color: 0x222936, roughness: 0.4, metalness: 0.65, side: THREE.DoubleSide })),
    );
    shade.position.set(0.24, 0.46, -0.08);
    shade.rotation.z = -0.35;
    shade.rotation.x = Math.PI;
    lampGroup.add(shade);

    this.lampBulbMat = this.track(new THREE.MeshBasicMaterial({ color: 0xffe4b5 }));
    const bulb = new THREE.Mesh(this.track(new THREE.CircleGeometry(0.048, 20)), this.lampBulbMat);
    bulb.position.set(0.23, 0.39, -0.08);
    bulb.rotation.x = Math.PI / 2;
    lampGroup.add(bulb);
    this.lampGroupRef = lampGroup;
    this.deskLiftGroup.add(lampGroup);

    // 10. Ceramic Studio Coffee Mug (LatheGeometry + TubeGeometry handle + coffee surface)
    const mugGroup = new THREE.Group();
    mugGroup.position.set(0.58, DESK_TOP_Y + 0.008, -0.02);
    const mugPts = [
      new THREE.Vector2(0, 0),
      new THREE.Vector2(0.038, 0),
      new THREE.Vector2(0.042, 0.012),
      new THREE.Vector2(0.044, 0.095),
      new THREE.Vector2(0.04, 0.102),
      new THREE.Vector2(0.036, 0.102),
      new THREE.Vector2(0.035, 0.016),
      new THREE.Vector2(0, 0.016),
    ];
    const mugBody = new THREE.Mesh(
      this.track(new THREE.LatheGeometry(mugPts, 24)),
      this.track(new THREE.MeshStandardMaterial({ color: 0xe7e2da, roughness: 0.32, metalness: 0.05 })),
    );
    mugBody.castShadow = true;
    mugGroup.add(mugBody);

    const handleCurve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(0.042, 0.078, 0),
      new THREE.Vector3(0.068, 0.068, 0),
      new THREE.Vector3(0.068, 0.034, 0),
      new THREE.Vector3(0.041, 0.026, 0),
    ]);
    const mugHandle = new THREE.Mesh(
      this.track(new THREE.TubeGeometry(handleCurve, 14, 0.006, 8, false)),
      this.track(new THREE.MeshStandardMaterial({ color: 0xe7e2da, roughness: 0.32, metalness: 0.05 })),
    );
    mugGroup.add(mugHandle);

    const coffee = new THREE.Mesh(
      this.track(new THREE.CircleGeometry(0.036, 20)),
      this.track(new THREE.MeshStandardMaterial({ color: 0x261409, roughness: 0.1, metalness: 0.1 })),
    );
    coffee.rotation.x = -Math.PI / 2;
    coffee.position.y = 0.088;
    mugGroup.add(coffee);
    this.mugGroupRef = mugGroup;
    this.deskLiftGroup.add(mugGroup);

    // 11. Resting XR Headset Stand (visible from overview/orbit)
    const xrStand = new THREE.Group();
    xrStand.position.set(0.76, DESK_TOP_Y + 0.008, -0.02);
    xrStand.rotation.y = -0.5;
    const standBase = new THREE.Mesh(this.track(new THREE.CylinderGeometry(0.07, 0.078, 0.014, 24)), titaniumMat);
    standBase.position.y = 0.007;
    xrStand.add(standBase);
    const standStem = new THREE.Mesh(this.track(new THREE.CylinderGeometry(0.012, 0.015, 0.15, 16)), darkAnodized);
    standStem.position.y = 0.082;
    xrStand.add(standStem);
    const visorShell = new THREE.Mesh(
      this.track(new THREE.BoxGeometry(0.18, 0.088, 0.068)),
      this.track(new THREE.MeshStandardMaterial({ color: 0xdbe3ee, metalness: 0.72, roughness: 0.22 })),
    );
    visorShell.position.set(0, 0.165, 0.02);
    xrStand.add(visorShell);
    const visorGlass = new THREE.Mesh(
      this.track(new THREE.BoxGeometry(0.168, 0.076, 0.022)),
      this.track(new THREE.MeshStandardMaterial({ color: 0x050914, metalness: 0.92, roughness: 0.06 })),
    );
    visorGlass.position.set(0, 0.165, 0.052);
    xrStand.add(visorGlass);
    const strap = new THREE.Mesh(
      this.track(new THREE.TorusGeometry(0.086, 0.013, 10, 24, Math.PI)),
      this.track(new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.85, metalness: 0.05 })),
    );
    strap.rotation.x = Math.PI / 2;
    strap.rotation.z = Math.PI;
    strap.position.set(0, 0.165, -0.01);
    xrStand.add(strap);
    this.headsetGroupRef = xrStand;
    this.deskLiftGroup.add(xrStand);

    // 12. Multi-part Ceramic Potted Studio Plant (left rear corner)
    const plantGroup = new THREE.Group();
    plantGroup.position.set(-0.66, DESK_TOP_Y + 0.008, -0.05);
    const potPts = [
      new THREE.Vector2(0, 0),
      new THREE.Vector2(0.05, 0),
      new THREE.Vector2(0.068, 0.065),
      new THREE.Vector2(0.065, 0.112),
      new THREE.Vector2(0.058, 0.112),
      new THREE.Vector2(0.052, 0.088),
      new THREE.Vector2(0, 0.088),
    ];
    const pot = new THREE.Mesh(
      this.track(new THREE.LatheGeometry(potPts, 20)),
      this.track(new THREE.MeshStandardMaterial({ color: 0xc8c0b4, roughness: 0.78, metalness: 0.02 })),
    );
    pot.castShadow = true;
    plantGroup.add(pot);
    const soil = new THREE.Mesh(
      this.track(new THREE.CircleGeometry(0.054, 16)),
      this.track(new THREE.MeshStandardMaterial({ color: 0x2b2016, roughness: 0.96, metalness: 0 })),
    );
    soil.rotation.x = -Math.PI / 2;
    soil.position.y = 0.095;
    plantGroup.add(soil);
    const leafMatA = this.track(new THREE.MeshStandardMaterial({ color: 0x2d6a4f, roughness: 0.52, metalness: 0.04, side: THREE.DoubleSide }));
    const leafMatB = this.track(new THREE.MeshStandardMaterial({ color: 0x40916c, roughness: 0.48, metalness: 0.04, side: THREE.DoubleSide }));
    const stemMat = this.track(new THREE.MeshStandardMaterial({ color: 0x23523c, roughness: 0.7 }));
    const leafGeo = this.track(new THREE.SphereGeometry(0.036, 10, 8));
    leafGeo.scale(0.85, 0.18, 1.55);
    for (let i = 0; i < 7; i++) {
      const a = (i / 7) * Math.PI * 2 + 0.3;
      const h = 0.16 + (i % 3) * 0.042;
      const r = 0.055 + (i % 2) * 0.024;
      const sCurve = new THREE.CatmullRomCurve3([
        new THREE.Vector3(0, 0.092, 0),
        new THREE.Vector3(Math.cos(a) * r * 0.45, h * 0.78, Math.sin(a) * r * 0.45),
        new THREE.Vector3(Math.cos(a) * r, h, Math.sin(a) * r),
      ]);
      const stem = new THREE.Mesh(this.track(new THREE.TubeGeometry(sCurve, 8, 0.004, 6, false)), stemMat);
      plantGroup.add(stem);
      const leaf = new THREE.Mesh(leafGeo, i % 2 === 0 ? leafMatA : leafMatB);
      leaf.position.set(Math.cos(a) * r * 1.15, h + 0.008, Math.sin(a) * r * 1.15);
      leaf.rotation.y = -a + Math.PI / 2;
      leaf.rotation.x = 0.38;
      leaf.castShadow = true;
      plantGroup.add(leaf);
    }
    this.plantGroupRef = plantGroup;
    this.deskLiftGroup.add(plantGroup);

    this.scene.add(deskGroup);
  }

  private buildChair() {
    const chair = new THREE.Group();
    chair.position.set(0, 0, 0.98);
    const darkMat = this.track(new THREE.MeshStandardMaterial({ color: 0x1c2230, roughness: 0.45, metalness: 0.55 }));
    const meshMat = this.track(new THREE.MeshStandardMaterial({ color: 0x262e3f, roughness: 0.86, metalness: 0.08 }));
    const chromeMat = this.track(new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.2, metalness: 0.92 }));

    // 5-star caster base
    for (let i = 0; i < 5; i++) {
      const a = (i / 5) * Math.PI * 2;
      const spoke = new THREE.Mesh(this.track(new THREE.BoxGeometry(0.036, 0.026, 0.31)), chromeMat);
      spoke.position.set(Math.sin(a) * 0.145, 0.075, Math.cos(a) * 0.145);
      spoke.rotation.y = a;
      chair.add(spoke);
      const wheel = new THREE.Mesh(this.track(new THREE.CylinderGeometry(0.026, 0.026, 0.022, 12)), darkMat);
      wheel.rotation.z = Math.PI / 2;
      wheel.position.set(Math.sin(a) * 0.285, 0.026, Math.cos(a) * 0.285);
      chair.add(wheel);
    }

    const piston = new THREE.Mesh(this.track(new THREE.CylinderGeometry(0.026, 0.03, 0.38, 16)), chromeMat);
    piston.position.y = 0.26;
    chair.add(piston);

    const seat = new THREE.Mesh(this.track(new THREE.BoxGeometry(0.5, 0.07, 0.48)), meshMat);
    seat.position.y = 0.47;
    seat.castShadow = true;
    chair.add(seat);

    const back = new THREE.Mesh(this.track(new THREE.BoxGeometry(0.46, 0.56, 0.055)), meshMat);
    back.position.set(0, 0.82, 0.22);
    back.rotation.x = 0.14;
    back.castShadow = true;
    chair.add(back);

    for (const s of [-1, 1]) {
      const armPost = new THREE.Mesh(this.track(new THREE.BoxGeometry(0.03, 0.2, 0.04)), darkMat);
      armPost.position.set(s * 0.27, 0.57, 0.02);
      chair.add(armPost);
      const armPad = new THREE.Mesh(this.track(new THREE.BoxGeometry(0.07, 0.024, 0.24)), darkMat);
      armPad.position.set(s * 0.27, 0.675, -0.02);
      chair.add(armPad);
    }

    this.chairGroupRef = chair;
    this.scene.add(chair);
  }

  private buildSpatialScreens() {
    // 3 primary curved spatial holographic displays arranged in an ergonomic wrap-around arc
    const slotConfigs = [
      { width: 1.56, height: 0.88, radius: 3.1, x: 0, y: 1.36, z: -1.16, rotY: 0 },
      { width: 1.18, height: 0.72, radius: 2.9, x: -1.42, y: 1.33, z: -0.78, rotY: 0.52 },
      { width: 1.18, height: 0.72, radius: 2.9, x: 1.42, y: 1.33, z: -0.78, rotY: -0.52 },
    ];

    slotConfigs.forEach((cfg, idx) => {
      const group = new THREE.Group();
      group.position.set(cfg.x, cfg.y, cfg.z);
      group.rotation.y = cfg.rotY;

      const canvas = document.createElement("canvas");
      canvas.width = idx === 0 ? 1024 : 840;
      canvas.height = idx === 0 ? 576 : 512;
      const tex = this.track(new THREE.CanvasTexture(canvas));
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = this.maxAniso;

      // Primary curved screen plane
      const screenGeo = this.track(makeCurvedPanelGeometry(cfg.width, cfg.height, cfg.radius, 24));
      const screenMat = this.track(
        new THREE.MeshBasicMaterial({
          map: tex,
          transparent: true,
          opacity: 0.98,
          side: THREE.FrontSide,
        }),
      );
      const screenMesh = new THREE.Mesh(screenGeo, screenMat);
      screenMesh.position.z = cfg.radius;
      screenMesh.renderOrder = 2;
      group.add(screenMesh);

      // Sleek curved outer metallic bezel backing (slightly behind screen so zero z-fighting)
      const frameMat = this.track(
        new THREE.MeshStandardMaterial({
          color: 0x334155,
          metalness: 0.85,
          roughness: 0.28,
          emissive: 0x0ea5e9,
          emissiveIntensity: idx === 0 ? 0.14 : 0.04,
          transparent: true,
          opacity: 0.42,
          depthWrite: false,
        }),
      );
      const backGeo = this.track(makeCurvedPanelGeometry(cfg.width + 0.036, cfg.height + 0.036, cfg.radius + 0.018, 24));
      const backMesh = new THREE.Mesh(backGeo, frameMat);
      backMesh.position.z = cfg.radius + 0.008;
      backMesh.renderOrder = 1;
      group.add(backMesh);

      // VisionOS-style floating window handle bar underneath
      const grabMat = this.track(
        new THREE.MeshBasicMaterial({
          color: 0xe2e8f0,
          transparent: true,
          opacity: idx === 0 ? 0.72 : 0.4,
        }),
      );
      const grabBar = new THREE.Mesh(
        this.track(new THREE.CapsuleGeometry(0.007, 0.28, 6, 12)),
        grabMat,
      );
      grabBar.rotation.z = Math.PI / 2;
      grabBar.position.set(0, -cfg.height / 2 - 0.048, 0.02);
      group.add(grabBar);

      // Invisible simplified raycast proxy box
      const proxy = new THREE.Mesh(
        this.track(new THREE.BoxGeometry(cfg.width, cfg.height, 0.08)),
        this.track(new THREE.MeshBasicMaterial({ visible: false })),
      );
      proxy.userData = { kind: "screen", slotIndex: idx, label: `Màn hình ${idx + 1}` };
      group.add(proxy);
      this.interactables.push(proxy);

      this.scene.add(group);
      this.screenSlots.push({
        group,
        canvas,
        tex,
        frameMat,
        grabMat,
        baseY: cfg.y,
        phase: idx * 1.35,
        proxy,
      });
    });
  }

  private buildWingPanels() {
    // Lower side spatial telemetry wings flanking the curved desk edges
    const configs: Array<{ side: "left" | "right"; x: number; y: number; z: number; rotY: number }> = [
      { side: "left", x: -1.78, y: 1.0, z: -0.02, rotY: 0.92 },
      { side: "right", x: 1.78, y: 1.0, z: -0.02, rotY: -0.92 },
    ];

    configs.forEach((cfg, idx) => {
      const group = new THREE.Group();
      group.position.set(cfg.x, cfg.y, cfg.z);
      group.rotation.y = cfg.rotY;
      group.rotation.x = -0.14;

      const canvas = document.createElement("canvas");
      canvas.width = 640;
      canvas.height = 460;
      const tex = this.track(new THREE.CanvasTexture(canvas));
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = this.maxAniso;

      const plane = new THREE.Mesh(
        this.track(new THREE.PlaneGeometry(0.76, 0.54)),
        this.track(new THREE.MeshBasicMaterial({ map: tex, transparent: true, opacity: 0.96 })),
      );
      plane.renderOrder = 2;
      group.add(plane);

      const proxy = new THREE.Mesh(
        this.track(new THREE.BoxGeometry(0.78, 0.56, 0.05)),
        this.track(new THREE.MeshBasicMaterial({ visible: false })),
      );
      proxy.userData = {
        kind: "wing",
        side: cfg.side,
        label: cfg.side === "left" ? "Hàng đợi & Gates" : "Đội ngũ Agent",
      };
      group.add(proxy);
      this.interactables.push(proxy);

      this.scene.add(group);
      this.wingPanels.push({
        side: cfg.side,
        group,
        canvas,
        tex,
        proxy,
        baseY: cfg.y,
        phase: idx * 2.1 + 0.6,
      });
    });
  }

  private buildAmbientParticles() {
    const count = 64;
    const geo = this.track(new THREE.OctahedronGeometry(0.012, 0));
    const mat = this.track(
      new THREE.MeshBasicMaterial({
        color: 0x7dd3fc,
        transparent: true,
        opacity: 0.34,
        depthWrite: false,
      }),
    );
    this.dustMat = mat;
    const mesh = new THREE.InstancedMesh(geo, mat, count);
    mesh.frustumCulled = false;
    for (let i = 0; i < count; i++) {
      this.dustSeeds.push({
        x: (Math.random() - 0.5) * 9,
        y: 0.5 + Math.random() * 3.4,
        z: -4 + Math.random() * 6,
        s: 0.45 + Math.random() * 0.95,
        phase: Math.random() * Math.PI * 2,
        speed: 0.2 + Math.random() * 0.35,
      });
    }
    this.dustMesh = mesh;
    this.scene.add(mesh);
  }

  public setState(payload: VRDeskStatePayload) {
    this.state = payload;
    this.redrawAllDisplays(true);
  }

  public applyCustomConfig(cfg: VRDeskCustomConfig) {
    const prevEnv = this.envId;
    const prevFinish = this.deskFinish;
    this.customConfig = { ...cfg };
    this.headTrackEnabled = cfg.headTrack;
    if (!cfg.headTrack) this.headOffsetTarget.set(0, 0);

    if (cfg.environment !== prevEnv) {
      this.envId = cfg.environment;
      this.applyEnvironment(cfg.environment);
    }

    if (cfg.deskFinish !== prevFinish) {
      this.deskFinish = cfg.deskFinish;
      const texSet = createWalnutDeskTextures(this.maxAniso, cfg.deskFinish);
      this.deskTopMat.map?.dispose();
      this.deskTopMat.bumpMap?.dispose();
      this.deskTopMat.roughnessMap?.dispose();
      this.deskTopMat.map = this.track(texSet.map);
      this.deskTopMat.bumpMap = this.track(texSet.bumpMap);
      this.deskTopMat.roughnessMap = this.track(texSet.roughnessMap);
      this.deskTopMat.needsUpdate = true;
    }

    // LED Accent color across desk edge glow, floor ring, dust motes, and active monitor frame
    const effectiveAccent = cfg.statusAwareLed && this.healthAccentHex ? this.healthAccentHex : cfg.accentColor;
    const accent = new THREE.Color(effectiveAccent);
    this.deskEdgeGlowMat.color.copy(accent);
    this.deskEdgeGlowMat.emissive.copy(accent);
    this.floorRingMat.color.copy(accent);
    this.dustMat.color.copy(accent);
    for (const s of this.screenSlots) {
      s.frameMat.emissive.copy(accent);
    }

    // Prop toggles
    this.lampGroupRef.visible = cfg.showLamp;
    this.lampLight.visible = cfg.showLamp && cfg.lampBrightness > 0.01;
    this.lampLight.intensity = cfg.lampBrightness;
    this.lampBulbMat.color.setHex(cfg.lampBrightness > 0.05 ? 0xffe4b5 : 0x3b4252);
    this.speakersGroupRef.visible = cfg.showSpeakers;
    this.mugGroupRef.visible = cfg.showMug;
    this.headsetGroupRef.visible = cfg.showHeadset;
    this.plantGroupRef.visible = cfg.showPlant;
    this.chairGroupRef.visible = cfg.showChair;
    this.keyboardGroupRef.visible = cfg.showKeyboard;
    this.trackpadGroupRef.visible = cfg.showTrackpad;
    this.deskMatRef.visible = cfg.showDeskMat;
    this.glowBarRef.visible = cfg.showGlowBar;
    if (this.dustMesh) this.dustMesh.visible = cfg.showDust;

    // Screen layout arrangement
    this.screenLayout = cfg.screenLayout;
    this.applyScreenLayoutPositions(false);
  }

  public setHealthAccentOverride(hex: string | null) {
    if (this.healthAccentHex === hex) return;
    this.healthAccentHex = hex;
    const effectiveAccent =
      this.customConfig.statusAwareLed && this.healthAccentHex
        ? this.healthAccentHex
        : this.customConfig.accentColor;
    const accent = new THREE.Color(effectiveAccent);
    this.deskEdgeGlowMat.color.copy(accent);
    this.deskEdgeGlowMat.emissive.copy(accent);
    this.floorRingMat.color.copy(accent);
    this.dustMat.color.copy(accent);
    for (const s of this.screenSlots) {
      s.frameMat.emissive.copy(accent);
    }
  }

  public setParallaxNormalized(nx: number, ny: number) {
    if (!this.headTrackEnabled || this.presetId !== "vr") {
      this.headOffsetTarget.set(0, 0);
      return;
    }
    this.headOffsetTarget.set(
      Math.max(-1, Math.min(1, nx)) * 0.2,
      Math.max(-1, Math.min(1, ny)) * 0.1,
    );
  }

  public setCockpitActive(active: boolean) {
    if (this.cockpitActive === active) return;
    this.cockpitActive = active;
    this.applyScreenLayoutPositions(false);
    // When floating live UI windows are right in front of your eyes, tilt camera slightly down so the desk anchors the lower field of view
    if (active) {
      this.presetId = "vr";
      this.camGoalPos.set(0, 1.44, 1.58);
      this.camGoalTarget.set(0, 0.92, -0.82);
      this.camGoalFov = 58;
      this.isTransitioning = true;
    } else {
      this.setCameraPreset(this.presetId);
    }
  }

  private applyScreenLayoutPositions(instant = false) {
    if (this.cockpitActive) {
      for (const s of this.screenSlots) s.group.visible = false;
      for (const w of this.wingPanels) w.group.visible = false;
      if (instant) this.deskLiftGroup.position.y = this.customConfig.deskHeight - DESK_HEIGHT;
      return;
    }
    for (const w of this.wingPanels) w.group.visible = true;
    const dist = this.screenDistCur;
    const zOffset = dist - 1.16;
    if (this.screenLayout === "ultrawide") {
      this.screenSlots[0].group.visible = true;
      this.screenSlots[1].group.visible = false;
      this.screenSlots[2].group.visible = false;
      this.screenSlots[0].group.position.x = 0;
      this.screenSlots[0].group.position.z = -1.16 - zOffset * 0.85;
      this.screenSlots[0].group.rotation.y = 0;
      this.screenSlots[0].group.scale.set(1.26, 1.14, 1);
    } else if (this.screenLayout === "dual") {
      this.screenSlots[0].group.visible = true;
      this.screenSlots[1].group.visible = true;
      this.screenSlots[2].group.visible = false;
      this.screenSlots[0].group.position.x = -0.78;
      this.screenSlots[0].group.position.z = -1.04 - zOffset * 0.85;
      this.screenSlots[0].group.rotation.y = 0.24;
      this.screenSlots[0].group.scale.set(0.92, 0.96, 1);
      this.screenSlots[1].group.position.x = 0.78;
      this.screenSlots[1].group.position.z = -1.04 - zOffset * 0.85;
      this.screenSlots[1].group.rotation.y = -0.24;
      this.screenSlots[1].group.scale.set(1.14, 1.1, 1);
    } else {
      this.screenSlots[0].group.visible = true;
      this.screenSlots[1].group.visible = true;
      this.screenSlots[2].group.visible = true;
      this.screenSlots[0].group.position.x = 0;
      this.screenSlots[0].group.position.z = -1.16 - zOffset * 0.85;
      this.screenSlots[0].group.rotation.y = 0;
      this.screenSlots[0].group.scale.set(1, 1, 1);
      this.screenSlots[1].group.position.x = -1.42;
      this.screenSlots[1].group.position.z = -0.78 - zOffset * 0.7;
      this.screenSlots[1].group.rotation.y = 0.52;
      this.screenSlots[1].group.scale.set(1, 1, 1);
      this.screenSlots[2].group.position.x = 1.42;
      this.screenSlots[2].group.position.z = -0.78 - zOffset * 0.7;
      this.screenSlots[2].group.rotation.y = -0.52;
      this.screenSlots[2].group.scale.set(1, 1, 1);
    }
    if (instant) this.deskLiftGroup.position.y = this.customConfig.deskHeight - DESK_HEIGHT;
  }

  public setEnvironment(env: VREnvironmentId) {
    if (this.envId === env) return;
    this.envId = env;
    this.customConfig.environment = env;
    this.applyEnvironment(env);
  }

  private applyEnvironment(env: VREnvironmentId) {
    const oldDomeTex = this.envDomeMat.map;
    this.envDomeMat.map = this.track(createEnvironmentDomeTexture(env));
    this.envDomeMat.needsUpdate = true;
    oldDomeTex?.dispose();

    const oldFloorTex = this.floorMat.map;
    this.floorMat.map = this.track(createFloorGridTexture(this.maxAniso, env));
    this.floorMat.needsUpdate = true;
    oldFloorTex?.dispose();

    if (env === "mountain") {
      this.scene.background = new THREE.Color(0x2d4360);
      this.scene.fog = new THREE.FogExp2(0x3a526e, 0.055);
      this.keyLight.color.setHex(0xffdfc0);
      this.keyLight.intensity = 2.15;
      this.hemiLight.color.setHex(0xb8d4f5);
      this.hemiLight.groundColor.setHex(0x4a3b30);
      this.hemiLight.intensity = 0.95;
      this.rimLight.color.setHex(0xffd2a1);
      this.rimLight.intensity = 0.85;
      this.deskEdgeGlowMat.emissiveIntensity = 0.75;
    } else if (env === "obsidian") {
      this.scene.background = new THREE.Color(0x02040a);
      this.scene.fog = new THREE.FogExp2(0x03060f, 0.11);
      this.keyLight.color.setHex(0xdce8f8);
      this.keyLight.intensity = 1.5;
      this.hemiLight.color.setHex(0x6c8bb8);
      this.hemiLight.groundColor.setHex(0x0a0d16);
      this.hemiLight.intensity = 0.45;
      this.rimLight.color.setHex(0x38bdf8);
      this.rimLight.intensity = 1.25;
      this.deskEdgeGlowMat.emissiveIntensity = 1.05;
    } else {
      this.scene.background = new THREE.Color(0x060a14);
      this.scene.fog = new THREE.FogExp2(0x070c18, 0.082);
      this.keyLight.color.setHex(0xffdfb8);
      this.keyLight.intensity = 1.85;
      this.hemiLight.color.setHex(0x8bb8ff);
      this.hemiLight.groundColor.setHex(0x1e2433);
      this.hemiLight.intensity = 0.72;
      this.rimLight.color.setHex(0x52c4ff);
      this.rimLight.intensity = 1.1;
      this.deskEdgeGlowMat.emissiveIntensity = 0.9;
    }
  }

  public setCameraPreset(preset: VRCameraPresetId) {
    this.presetId = preset;
    const cfg = CAMERA_PRESETS[preset];
    this.camGoalPos.set(...cfg.pos);
    this.camGoalTarget.set(...cfg.target);
    this.camGoalFov = cfg.fov;
    this.isTransitioning = true;
  }

  public setHeadTrackEnabled(enabled: boolean) {
    this.headTrackEnabled = enabled;
    if (!enabled) {
      this.headOffsetTarget.set(0, 0);
    }
  }

  private redrawAllDisplays(includeWings = false) {
    for (let i = 0; i < this.screenSlots.length; i++) {
      const slot = this.screenSlots[i];
      const data: SpatialScreenData = this.state.screens[i] ?? {
        title: `Màn hình ${i + 1}`,
        subtitle: "Sẵn sàng",
        status: "idle",
        kind: "empty",
        bodyLines: [],
        accentColor: "#38bdf8",
        slotIndex: i,
        isEmpty: true,
      };
      drawSpatialScreen(slot.canvas, data, this.elapsed);
      slot.tex.needsUpdate = true;
      slot.frameMat.emissiveIntensity = data.isActive ? 0.34 : 0.08;
      slot.grabMat.opacity = data.isActive ? 0.92 : 0.42;
      slot.proxy.userData.label = data.isEmpty ? `Màn hình ${i + 1} trống` : `${data.title} (${data.subtitle})`;
    }

    if (includeWings) {
      for (const wp of this.wingPanels) {
        drawWingPanel(wp.canvas, wp.side, this.state.wings);
        wp.tex.needsUpdate = true;
      }
    }
  }

  private updatePointer(e: PointerEvent) {
    const rect = this.renderer.domElement.getBoundingClientRect();
    _pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    _pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
  }

  private handlePointerMove(e: PointerEvent) {
    this.updatePointer(e);

    if (this.headTrackEnabled && this.presetId === "vr") {
      this.headOffsetTarget.set(_pointer.x * 0.22, _pointer.y * 0.11);
    } else {
      this.headOffsetTarget.set(0, 0);
    }

    const now = performance.now();
    if (now - this.lastRaycast < 48) return;
    this.lastRaycast = now;

    this.raycaster.setFromCamera(_pointer, this.camera);
    const visibleTargets = this.interactables.filter((o) => o.parent?.visible !== false);
    const hits = this.raycaster.intersectObjects(visibleTargets, false);
    const hit = hits.length > 0 ? hits[0].object : null;

    if (hit !== this.hoveredObj) {
      this.hoveredObj = hit;
      this.renderer.domElement.style.cursor = hit ? "pointer" : "grab";
      this.callbacks.onHoverChange?.(hit ? String(hit.userData.label || "") : null);
    }
  }

  private handlePointerDown(e: PointerEvent) {
    this.pointerDownPos = { x: e.clientX, y: e.clientY };
  }

  private handlePointerUp(e: PointerEvent) {
    const dx = e.clientX - this.pointerDownPos.x;
    const dy = e.clientY - this.pointerDownPos.y;
    if (Math.hypot(dx, dy) > 6) return; // drag orbit, not click

    this.updatePointer(e);
    this.raycaster.setFromCamera(_pointer, this.camera);
    const visibleTargets = this.interactables.filter((o) => o.parent?.visible !== false);
    const hits = this.raycaster.intersectObjects(visibleTargets, false);
    if (hits.length === 0) return;
    const meta = hits[0].object.userData;
    if (meta.kind === "screen") {
      this.callbacks.onSelectScreen?.(Number(meta.slotIndex));
    } else if (meta.kind === "wing") {
      this.callbacks.onClickWing?.(meta.side);
    }
  }

  private handlePointerLeave() {
    this.headOffsetTarget.set(0, 0);
    if (this.hoveredObj) {
      this.hoveredObj = null;
      this.renderer.domElement.style.cursor = "grab";
      this.callbacks.onHoverChange?.(null);
    }
  }

  private handleResize() {
    if (this.disposed) return;
    const w = Math.max(this.container.clientWidth, 320);
    const h = Math.max(this.container.clientHeight, 240);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  private afterDraw(cb: () => void) {
    const gl = this.renderer.getContext() as WebGL2RenderingContext;
    if (typeof gl.fenceSync === "function") {
      const sync = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0);
      gl.flush();
      const poll = () => {
        if (this.disposed) return;
        const state = sync && gl.getSyncParameter(sync, gl.SYNC_STATUS);
        if (state === gl.UNSIGNALED) {
          this.frameId = window.setTimeout(poll, 5);
        } else {
          if (sync) gl.deleteSync(sync);
          this.frameId = window.setTimeout(cb, 80);
        }
      };
      this.frameId = window.setTimeout(poll, 5);
    } else {
      this.frameId = window.setTimeout(cb, 90);
    }
  }

  private tick() {
    if (this.disposed) return;
    const now = performance.now();
    const dt = Math.min((now - this.lastTime) / 1000, 0.08);
    this.lastTime = now;
    this.elapsed += dt;

    // Gentle camera transition damping
    if (this.isTransitioning) {
      const k = 4.6;
      const alpha = 1 - Math.exp(-k * dt);
      this.camera.position.lerp(this.camGoalPos, alpha);
      this.controls.target.lerp(this.camGoalTarget, alpha);
      if (Math.abs(this.camera.fov - this.camGoalFov) > 0.08) {
        this.camera.fov = THREE.MathUtils.lerp(this.camera.fov, this.camGoalFov, alpha);
        this.camera.updateProjectionMatrix();
      }
      if (
        this.camera.position.distanceTo(this.camGoalPos) < 0.008 &&
        this.controls.target.distanceTo(this.camGoalTarget) < 0.008
      ) {
        this.isTransitioning = false;
      }
    }

    // Subtle spatial head-tracking parallax when seated in VR headset view
    if (this.headTrackEnabled && this.presetId === "vr" && !this.isTransitioning) {
      const dampA = 1 - Math.exp(-5.0 * dt);
      this.headOffsetCur.lerp(this.headOffsetTarget, dampA);
      const basePos = this.cockpitActive ? [0, 1.44, 1.58] : CAMERA_PRESETS.vr.pos;
      const baseTgt = this.cockpitActive ? [0, 0.92, -0.82] : CAMERA_PRESETS.vr.target;
      _v3.set(basePos[0] + this.headOffsetCur.x * 0.35, basePos[1] + this.headOffsetCur.y * 0.16, basePos[2]);
      _v3b.set(baseTgt[0] + this.headOffsetCur.x * 1.15, baseTgt[1] + this.headOffsetCur.y * 0.55, baseTgt[2]);
      this.camera.position.lerp(_v3, dampA * 0.65);
      this.controls.target.lerp(_v3b, dampA * 0.72);
    }

    this.controls.update();

    // Smoothly damp motorized desk height & telescopic aluminum leg columns
    const targetLift = this.customConfig.deskHeight - DESK_HEIGHT;
    const liftAlpha = 1 - Math.exp(-6.0 * dt);
    this.deskLiftCur = THREE.MathUtils.lerp(this.deskLiftCur, targetLift, liftAlpha);
    this.deskLiftGroup.position.y = this.deskLiftCur;
    this.lampLight.position.y = DESK_TOP_Y + 0.44 + this.deskLiftCur;
    for (const leg of this.legCols) {
      const nextH = Math.max(0.45, leg.baseScaleY + this.deskLiftCur);
      leg.mesh.scale.y = nextH / leg.baseScaleY;
      leg.mesh.position.y = 0.028 + nextH / 2;
    }

    // Smoothly damp spatial screen distance from seated eye point
    if (Math.abs(this.screenDistCur - this.customConfig.screenDistance) > 0.002) {
      this.screenDistCur = THREE.MathUtils.lerp(this.screenDistCur, this.customConfig.screenDistance, liftAlpha);
      this.applyScreenLayoutPositions(false);
    }

    // Very subtle floating breath on spatial holographic displays
    for (const slot of this.screenSlots) {
      slot.group.position.y = slot.baseY + this.deskLiftCur * 0.45 + Math.sin(this.elapsed * 0.75 + slot.phase) * 0.007;
    }
    for (const wp of this.wingPanels) {
      wp.group.position.y = wp.baseY + this.deskLiftCur * 0.45 + Math.sin(this.elapsed * 0.65 + wp.phase) * 0.006;
    }

    // Subtle floating dust motes (zero GC allocations)
    if (this.dustMesh) {
      for (let i = 0; i < this.dustSeeds.length; i++) {
        const s = this.dustSeeds[i];
        const yy = s.y + Math.sin(this.elapsed * s.speed + s.phase) * 0.16;
        const xx = s.x + Math.cos(this.elapsed * (s.speed * 0.6) + s.phase) * 0.08;
        _v3.set(xx, yy, s.z);
        _euler.set(this.elapsed * 0.3 + s.phase, this.elapsed * 0.4, 0);
        _quat.setFromEuler(_euler);
        _scale.setScalar(s.s);
        _mat4.compose(_v3, _quat, _scale);
        this.dustMesh.setMatrixAt(i, _mat4);
      }
      this.dustMesh.instanceMatrix.needsUpdate = true;
    }

    // Throttled live telemetry waveform redraw (~10 Hz) only when 3D monitors are visible
    if (!this.cockpitActive && now - this.lastScreenRedraw > 140) {
      this.lastScreenRedraw = now;
      this.redrawAllDisplays(false);
    }

    this.renderer.render(this.scene, this.camera);

    if (this.isSoftwareGl) {
      this.afterDraw(() => this.tick());
    } else {
      this.frameId = requestAnimationFrame(() => this.tick());
    }
  }

  public dispose() {
    this.disposed = true;
    cancelAnimationFrame(this.frameId);
    window.clearTimeout(this.frameId);
    this.resizeObserver.disconnect();

    const dom = this.renderer.domElement;
    dom.removeEventListener("pointermove", this.onPointerMoveBound);
    dom.removeEventListener("pointerdown", this.onPointerDownBound);
    dom.removeEventListener("pointerup", this.onPointerUpBound);
    dom.removeEventListener("pointerleave", this.onPointerLeaveBound);
    dom.removeEventListener("webglcontextlost", this.onContextLostBound);
    dom.removeEventListener("webglcontextrestored", this.onContextRestoredBound);

    this.controls.dispose();
    this.pmremEnv?.dispose();
    for (const d of this.disposables) {
      try {
        d.dispose();
      } catch {
        /* ignore */
      }
    }
    this.renderer.dispose();
    if (dom.parentNode === this.container) {
      this.container.removeChild(dom);
    }
  }
}
