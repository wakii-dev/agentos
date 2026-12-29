import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import type { BotBubble } from "@/lib/companyTypes";
import { createOfficeTextures } from "./textures";
import {
  addContactShadow,
  buildCharacter,
  buildCoffeeBar,
  buildMeetingChair,
  buildOfficeChair,
  buildPottedPlant,
  buildServerRack,
  buildSofa,
  buildWaterDispenser,
  buildWorkstationDesk,
  createMaterialPalette,
  type CharacterRig,
  type CharacterSpec,
} from "./models";
import {
  getPersonalityById,
  pickBotPersonality,
  savePersonalityOverride,
  type BotPersonality,
} from "./personalities";
import { generateRandomNpcs, type NpcGroup, type NpcProfile } from "./npcGenerator";

export type CameraPresetId = "overview" | "dev" | "ai" | "meeting" | "cafe" | "follow";
export type LightingMoodId = "day" | "sunset" | "night";

export interface EmployeeInfo {
  id: string;
  name: string;
  role: string;
  zone: string;
  task: string;
  activity: string;
  botId: string;
  botName: string;
  botStatus: string;
  botKind: "chat" | "terminal";
  repo: string;
  personality: BotPersonality;
  isNpc: boolean;
  npcGroup?: NpcGroup;
  npcGroupLabel?: string;
  work?: { changes: number; chats: number; replies: number };
}

export interface OfficeSceneCallbacks {
  onSelectEmployee: (employee: EmployeeInfo | null, fromUser?: boolean) => void;
  onRosterChange?: (roster: EmployeeInfo[]) => void;
  onReady?: () => void;
  onContextLost?: (lost: boolean) => void;
}

interface Waypoint {
  x: number;
  z: number;
  wait: number;
  faceAngle: number;
  activity: string;
}

interface WorkerLabelHandle {
  sprite: THREE.Sprite;
  canvas: HTMLCanvasElement;
  ctx: CanvasRenderingContext2D;
  texture: THREE.CanvasTexture;
  material: THREE.SpriteMaterial;
  lastKey: string;
}

type ActionKind = "poke" | "coffee" | "water" | "chat" | "stretch" | "wave" | "peek";
type ActionState = "at_desk" | "walking_to_target" | "interacting" | "walking_back";

interface EmployeeAgent {
  spec: CharacterSpec;
  rig: CharacterRig;
  phase: number;
  mode: "typing" | "meeting_sit" | "presenter" | "walker";
  baseActivity: string;
  waypoints?: Waypoint[];
  wpIndex: number;
  waitTimer: number;
  activity: string;
  linkedBot: BotBubble | null;
  npcProfile: NpcProfile | null;
  personality: BotPersonality;
  label: WorkerLabelHandle;
  homePos: { x: number; z: number; rotY: number };
  actionState: ActionState;
  actionKind: ActionKind | null;
  actionCooldown: number;
  actionTimer: number;
  targetPos: { x: number; z: number } | null;
  actionPath: Array<{ x: number; z: number }>;
  returnPath: Array<{ x: number; z: number }>;
  targetAgentId: string | null;
  reactionTimer: number;
  reactionFromAngle: number;
  bubbleText: string | null;
  bubbleTimer: number;
}

function getStatusVisual(status: string | null, isAmbient: boolean): {
  color: string;
  hex: number;
  shortLabel: string;
} {
  if (status === "working") return { color: "#34d399", hex: 0x34d399, shortLabel: "ĐANG LÀM" };
  if (status === "waiting") return { color: "#fbbf24", hex: 0xfbbf24, shortLabel: "CHỜ PHẢN HỒI" };
  if (status === "blocked") return { color: "#f87171", hex: 0xf87171, shortLabel: "BỊ CHẶN" };
  if (status === "done") return { color: "#38bdf8", hex: 0x38bdf8, shortLabel: "HOÀN THÀNH" };
  if (!isAmbient) return { color: "#94a3b8", hex: 0x94a3b8, shortLabel: status ? status.toUpperCase() : "SẴN SÀNG" };
  return { color: "#60a5fa", hex: 0x60a5fa, shortLabel: "MÔ PHỎNG" };
}

function createWorkerLabel(maxAniso: number, seated: boolean): WorkerLabelHandle {
  const canvas = document.createElement("canvas");
  canvas.width = 320;
  canvas.height = 84;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("2D context unavailable");
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = Math.min(maxAniso, 4);
  const material = new THREE.SpriteMaterial({
    map: texture,
    transparent: true,
    depthTest: true,
    depthWrite: false,
  });
  const sprite = new THREE.Sprite(material);
  sprite.scale.set(1.62, 0.425, 1);
  sprite.position.set(0, seated ? 1.88 : 2.08, 0);
  sprite.renderOrder = 10;
  return { sprite, canvas, ctx, texture, material, lastKey: "" };
}

function updateWorkerLabel(
  label: WorkerLabelHandle,
  title: string,
  subtitle: string,
  dotColor: string,
  borderColor: string,
  isLive: boolean,
  badgeText?: string,
  gateCount = 0,
) {
  const key = `${title}|${subtitle}|${dotColor}|${borderColor}|${isLive ? 1 : 0}|${badgeText ?? ""}|${gateCount}`;
  if (label.lastKey === key) return;
  label.lastKey = key;

  const { ctx, canvas } = label;
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  // Rounded dark pill background
  const r = 18;
  ctx.fillStyle = isLive ? "rgba(10, 18, 32, 0.94)" : "rgba(15, 23, 42, 0.84)";
  ctx.beginPath();
  ctx.moveTo(r + 4, 6);
  ctx.lineTo(w - r - 4, 6);
  ctx.quadraticCurveTo(w - 4, 6, w - 4, r + 6);
  ctx.lineTo(w - 4, h - r - 6);
  ctx.quadraticCurveTo(w - 4, h - 6, w - r - 4, h - 6);
  ctx.lineTo(r + 4, h - 6);
  ctx.quadraticCurveTo(4, h - 6, 4, h - r - 6);
  ctx.lineTo(4, r + 6);
  ctx.quadraticCurveTo(4, 6, r + 4, 6);
  ctx.closePath();
  ctx.fill();

  ctx.strokeStyle = borderColor;
  ctx.lineWidth = isLive ? 4 : 2.5;
  ctx.stroke();

  // Status dot
  ctx.fillStyle = dotColor;
  ctx.beginPath();
  ctx.arc(32, h / 2, 10, 0, Math.PI * 2);
  ctx.fill();

  // Name / bot name (reserve right badge space if present)
  const hasRightBadge = gateCount > 0 || Boolean(badgeText);
  const maxTitleLen = hasRightBadge ? 13 : 17;
  ctx.fillStyle = "#f8fafc";
  ctx.font = "bold 24px system-ui, sans-serif";
  const clippedTitle = title.length > maxTitleLen ? `${title.slice(0, maxTitleLen - 1)}…` : title;
  ctx.fillText(clippedTitle, 54, 37);

  // Optional 3D desk pill badge (gate alert or task counts)
  if (gateCount > 0) {
    const bw = 54;
    const bh = 24;
    const bx = w - bw - 12;
    const by = 12;
    ctx.fillStyle = "#f43f5e";
    ctx.beginPath();
    ctx.roundRect(bx, by, bw, bh, 12);
    ctx.fill();
    ctx.fillStyle = "#ffffff";
    ctx.font = "bold 15px system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(`!${gateCount}`, bx + bw / 2, by + 17);
    ctx.textAlign = "left";
  } else if (badgeText) {
    const bw = Math.min(84, Math.max(46, badgeText.length * 11 + 14));
    const bh = 22;
    const bx = w - bw - 12;
    const by = 13;
    ctx.fillStyle = "rgba(14, 165, 233, 0.25)";
    ctx.strokeStyle = "rgba(56, 189, 248, 0.7)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.roundRect(bx, by, bw, bh, 11);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#bae6fd";
    ctx.font = "bold 13px system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(badgeText, bx + bw / 2, by + 15.5);
    ctx.textAlign = "left";
  }

  // Status / activity line
  ctx.fillStyle = isLive ? dotColor : "#cbd5e1";
  ctx.font = "bold 17px system-ui, sans-serif";
  const clippedSub = subtitle.length > 22 ? `${subtitle.slice(0, 21)}…` : subtitle;
  ctx.fillText(clippedSub, 54, 63);

  label.texture.needsUpdate = true;
}

const CAMERA_PRESETS: Record<
  Exclude<CameraPresetId, "follow">,
  { pos: THREE.Vector3; target: THREE.Vector3 }
> = {
  overview: { pos: new THREE.Vector3(22.5, 16.5, 29.5), target: new THREE.Vector3(0.0, 0.7, 0.2) },
  dev: { pos: new THREE.Vector3(-16.2, 6.8, 12.2), target: new THREE.Vector3(-11.6, 0.9, 1.2) },
  ai: { pos: new THREE.Vector3(7.2, 6.8, 13.8), target: new THREE.Vector3(4.2, 0.9, 1.6) },
  meeting: { pos: new THREE.Vector3(7.0, 5.8, 0.8), target: new THREE.Vector3(13.8, 1.1, -7.2) },
  cafe: { pos: new THREE.Vector3(6.5, 4.8, 14.5), target: new THREE.Vector3(14.2, 0.9, 6.2) },
};

function detectSoftwareGl(gl: WebGLRenderingContext | WebGL2RenderingContext): boolean {
  try {
    const ext = gl.getExtension("WEBGL_debug_renderer_info");
    const rendererStr = String(
      ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
    );
    return /SwiftShader|llvmpipe|softpipe|Software|Basic Render/i.test(rendererStr);
  } catch {
    return false;
  }
}

export class VirtualOfficeController {
  private readonly container: HTMLElement;
  private readonly callbacks: OfficeSceneCallbacks;
  private readonly renderer: THREE.WebGLRenderer;
  private readonly isSoftwareGl: boolean;
  private readonly scene: THREE.Scene;
  private readonly camera: THREE.PerspectiveCamera;
  private readonly controls: OrbitControls;
  private readonly pmrem: THREE.PMREMGenerator;
  private readonly envTarget: THREE.WebGLRenderTarget;
  private readonly textures: ReturnType<typeof createOfficeTextures>;
  private readonly mats: ReturnType<typeof createMaterialPalette>;
  private readonly agents: EmployeeAgent[] = [];
  private readonly hitProxies: THREE.Object3D[] = [];
  private readonly raycaster = new THREE.Raycaster();
  private readonly pointer = new THREE.Vector2();
  private readonly resizeObserver: ResizeObserver;

  // Lights & mood refs
  private readonly sunLight: THREE.DirectionalLight;
  private readonly hemiLight: THREE.HemisphereLight;
  private readonly rimLight: THREE.DirectionalLight;
  private readonly interiorWarmLight: THREE.PointLight;
  private readonly meetingPointLight: THREE.PointLight;
  private readonly skyMesh: THREE.Mesh;
  private readonly skyMat: THREE.MeshBasicMaterial;
  private readonly fog: THREE.Fog;

  // Runtime state
  private disposed = false;
  private hasEmittedReady = false;
  private rafId = 0;
  private softwareTimer = 0;
  private lastFrameTime = performance.now();
  private simTime = 0;
  private paused = false;
  private speed = 1;
  private currentMood: LightingMoodId = "day";
  private selectedId: string | null = null;
  private followMode = false;
  private labelsVisible = true;
  private lastHoverRaycast = 0;
  private pointerDownPos = { x: 0, y: 0 };
  private lastBots: BotBubble[] = [];
  private gateCounts: Record<string, number> = {};
  private npcCount = 18;
  private npcSeed = 20261228;
  private cachedNpcs: NpcProfile[] = generateRandomNpcs(18, 20261228);

  // Live boardroom choreography state
  private meetingBeatTimer = 1.6;
  private meetingBeatStep = 0;
  private meetingSpeakerId: string | null = null;
  private meetingApplauseTimer = 0;

  // Camera transition (cancelled immediately on user interaction)
  private camGoalPos: THREE.Vector3 | null = null;
  private camGoalTarget: THREE.Vector3 | null = null;

  // Pre-allocated scratch math objects (zero allocations inside render loop)
  private readonly scratchVecA = new THREE.Vector3();
  private readonly scratchVecB = new THREE.Vector3();

  constructor(container: HTMLElement, callbacks: OfficeSceneCallbacks) {
    this.container = container;
    this.callbacks = callbacks;

    const testCanvas = document.createElement("canvas");
    const gl = testCanvas.getContext("webgl2") || testCanvas.getContext("webgl");
    this.isSoftwareGl = gl ? detectSoftwareGl(gl) : false;

    this.renderer = new THREE.WebGLRenderer({
      antialias: !this.isSoftwareGl,
      powerPreference: "high-performance",
      alpha: false,
    });
    this.renderer.setPixelRatio(this.isSoftwareGl ? 1 : Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.04;
    this.renderer.shadowMap.enabled = !this.isSoftwareGl;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.domElement.style.display = "block";
    this.renderer.domElement.style.width = "100%";
    this.renderer.domElement.style.height = "100%";
    container.appendChild(this.renderer.domElement);

    const w = Math.max(container.clientWidth, 1);
    const h = Math.max(container.clientHeight, 1);
    this.renderer.setSize(w, h, false);

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0xdce6f2);
    this.fog = new THREE.Fog(0xdce6f2, 52, 130);
    this.scene.fog = this.fog;

    // Studio IBL environment
    this.pmrem = new THREE.PMREMGenerator(this.renderer);
    this.envTarget = this.pmrem.fromScene(new RoomEnvironment(), 0.04);
    this.scene.environment = this.envTarget.texture;
    this.scene.environmentIntensity = 0.65;

    const reduceMotion =
      typeof window !== "undefined" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    this.camera = new THREE.PerspectiveCamera(42, w / h, 0.5, 220);
    if (reduceMotion) {
      this.camera.position.copy(CAMERA_PRESETS.overview.pos);
    } else {
      this.camera.position.set(
        CAMERA_PRESETS.overview.pos.x + 5.0,
        CAMERA_PRESETS.overview.pos.y + 4.2,
        CAMERA_PRESETS.overview.pos.z + 6.5,
      );
      this.camGoalPos = CAMERA_PRESETS.overview.pos.clone();
      this.camGoalTarget = CAMERA_PRESETS.overview.target.clone();
    }

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = !this.isSoftwareGl;
    this.controls.dampingFactor = 0.06;
    this.controls.maxPolarAngle = Math.PI / 2 - 0.08;
    this.controls.minPolarAngle = 0.22;
    this.controls.minDistance = 4.2;
    this.controls.maxDistance = 64;
    if (reduceMotion) {
      this.controls.target.copy(CAMERA_PRESETS.overview.target);
    } else {
      this.controls.target.set(
        CAMERA_PRESETS.overview.target.x,
        CAMERA_PRESETS.overview.target.y + 0.6,
        CAMERA_PRESETS.overview.target.z,
      );
    }
    this.controls.update();

    this.controls.addEventListener("start", () => {
      this.camGoalPos = null;
      this.camGoalTarget = null;
      if (this.followMode) {
        this.followMode = false;
      }
    });

    // Textures & shared materials
    this.textures = createOfficeTextures(this.renderer);
    this.mats = createMaterialPalette(this.textures);

    // Lighting rig
    this.hemiLight = new THREE.HemisphereLight(0xd4e8ff, 0x8f7c66, 0.85);
    this.scene.add(this.hemiLight);

    this.sunLight = new THREE.DirectionalLight(0xfff1d6, 1.9);
    this.sunLight.position.set(20, 28, 18);
    this.sunLight.castShadow = !this.isSoftwareGl;
    if (!this.isSoftwareGl) {
      this.sunLight.shadow.mapSize.set(2048, 2048);
      this.sunLight.shadow.camera.near = 2;
      this.sunLight.shadow.camera.far = 82;
      this.sunLight.shadow.camera.left = -26;
      this.sunLight.shadow.camera.right = 26;
      this.sunLight.shadow.camera.top = 22;
      this.sunLight.shadow.camera.bottom = -22;
      this.sunLight.shadow.bias = -0.0003;
      this.sunLight.shadow.normalBias = 0.03;
    }
    this.scene.add(this.sunLight);

    this.rimLight = new THREE.DirectionalLight(0x9ec5ff, 0.55);
    this.rimLight.position.set(-20, 14, -22);
    this.scene.add(this.rimLight);

    this.interiorWarmLight = new THREE.PointLight(0xffcf88, 1.4, 42, 1.35);
    this.interiorWarmLight.position.set(-4.2, 3.6, 1.5);
    this.scene.add(this.interiorWarmLight);

    this.meetingPointLight = new THREE.PointLight(0xffe5b8, 1.1, 26, 1.4);
    this.meetingPointLight.position.set(13.8, 3.4, -7.2);
    this.scene.add(this.meetingPointLight);

    // Distant skyline backdrop plane visible through the panoramic window
    this.skyMat = new THREE.MeshBasicMaterial({
      map: this.textures.skyMaps.day,
      fog: false,
    });
    this.skyMesh = new THREE.Mesh(new THREE.PlaneGeometry(38, 9.6), this.skyMat);
    this.skyMesh.position.set(-5.2, 2.8, -17.6);
    this.scene.add(this.skyMesh);

    this.buildArchitecture();
    this.buildFurniture();
    this.applyMood("day");

    // Pre-compile on GPU only (avoid slow startup stall on software WebGL)
    if (!this.isSoftwareGl) {
      this.renderer.compile(this.scene, this.camera);
    }

    // Raycast config
    this.raycaster.layers.set(1);

    // Events
    const dom = this.renderer.domElement;
    dom.addEventListener("pointerdown", this.onPointerDown);
    dom.addEventListener("pointerup", this.onPointerUp);
    dom.addEventListener("pointermove", this.onPointerMove);
    dom.addEventListener("webglcontextlost", this.onWebGlContextLost);
    dom.addEventListener("webglcontextrestored", this.onWebGlContextRestored);

    this.resizeObserver = new ResizeObserver(() => this.handleResize());
    this.resizeObserver.observe(container);

    // Start loop
    this.scheduleNextFrame();
  }

  private buildArchitecture() {
    const allowShadow = !this.isSoftwareGl;

    // Ground plane outside plinth (soft studio pedestal floor)
    const groundMat = new THREE.MeshStandardMaterial({
      color: 0xcbd5e1,
      roughness: 0.96,
      metalness: 0.0,
    });
    const ground = new THREE.Mesh(new THREE.PlaneGeometry(260, 260), groundMat);
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -0.39;
    ground.receiveShadow = allowShadow;
    this.scene.add(ground);

    // Architectural diorama plinth slab (38m × 26m), top sits strictly below mainFloor bottom (-0.04)
    const plinth = new THREE.Mesh(new THREE.BoxGeometry(38.2, 0.32, 26.2), this.mats.matteCharcoal);
    plinth.position.y = -0.2;
    plinth.receiveShadow = allowShadow;
    this.scene.add(plinth);

    // Main warm oak floor (y: -0.04 .. 0.000)
    const oakMat = new THREE.MeshStandardMaterial({
      map: this.textures.oakFloorMap,
      roughnessMap: this.textures.oakFloorRoughness,
      roughness: 0.85,
      metalness: 0.02,
    });
    const mainFloor = new THREE.Mesh(new THREE.BoxGeometry(38, 0.04, 26), oakMat);
    mainFloor.position.y = -0.02;
    mainFloor.receiveShadow = allowShadow;
    this.scene.add(mainFloor);

    // Terrazzo zone inlay for expanded Coffee Bar & Lounge (right-front, X: 9.8 .. 18.8, y: 0.000 .. 0.010)
    const terrazzoMat = new THREE.MeshStandardMaterial({
      map: this.textures.terrazzoMap,
      roughnessMap: this.textures.terrazzoRoughness,
      roughness: 0.72,
      metalness: 0.04,
      polygonOffset: true,
      polygonOffsetFactor: -1,
      polygonOffsetUnits: -1,
    });
    const cafeFloor = new THREE.Mesh(new THREE.BoxGeometry(9.0, 0.01, 12.6), terrazzoMat);
    cafeFloor.position.set(14.3, 0.005, 6.2);
    cafeFloor.receiveShadow = allowShadow;
    this.scene.add(cafeFloor);

    // Shared rug material for the 9 workstation pods (X max = +7.8, strictly non-overlapping with terrazzo)
    const podRugMat = new THREE.MeshStandardMaterial({
      map: this.textures.rugSlateMap,
      roughness: 0.96,
      polygonOffset: true,
      polygonOffsetFactor: -2,
      polygonOffsetUnits: -2,
    });
    const podCentersX = [-12.6, -4.2, 4.2];
    const podCentersZ = [-4.8, 1.2, 7.2];
    for (const rz of podCentersZ) {
      for (const rx of podCentersX) {
        const rug = new THREE.Mesh(new THREE.BoxGeometry(7.2, 0.012, 4.6), podRugMat);
        rug.position.set(rx, 0.006, rz);
        rug.receiveShadow = allowShadow;
        this.scene.add(rug);
      }
    }

    // Lounge cream rug (sits on top of terrazzo inlay, y: 0.010 .. 0.020)
    const loungeRugMat = new THREE.MeshStandardMaterial({
      map: this.textures.rugCreamMap,
      roughness: 0.96,
      polygonOffset: true,
      polygonOffsetFactor: -3,
      polygonOffsetUnits: -3,
    });
    const loungeRug = new THREE.Mesh(new THREE.BoxGeometry(4.2, 0.01, 4.6), loungeRugMat);
    loungeRug.position.set(13.6, 0.015, 7.4);
    loungeRug.receiveShadow = allowShadow;
    this.scene.add(loungeRug);

    // North window focus lounge rug (strictly north of Row 1 rugs)
    const northLoungeRug = new THREE.Mesh(new THREE.BoxGeometry(6.8, 0.01, 3.6), loungeRugMat);
    northLoungeRug.position.set(-2.2, 0.015, -10.3);
    northLoungeRug.receiveShadow = allowShadow;
    this.scene.add(northLoungeRug);

    // Plaster left wall (x = -19)
    const plasterMat = new THREE.MeshStandardMaterial({
      map: this.textures.wallPlasterMap,
      roughness: 0.9,
      metalness: 0.0,
    });
    const leftWall = new THREE.Mesh(new THREE.BoxGeometry(0.26, 4.0, 26.2), plasterMat);
    leftWall.position.set(-19.13, 2.0, 0);
    leftWall.castShadow = allowShadow;
    leftWall.receiveShadow = allowShadow;
    this.scene.add(leftWall);

    // Back wall segments (z = -13): panoramic window bay left-center + wood slat wall right
    const slatMat = new THREE.MeshStandardMaterial({
      map: this.textures.wallSlatMap,
      roughness: 0.72,
      metalness: 0.04,
    });
    const sillWall = new THREE.Mesh(new THREE.BoxGeometry(27.6, 0.7, 0.26), plasterMat);
    sillWall.position.set(-5.2, 0.35, -13.13);
    sillWall.castShadow = allowShadow;
    sillWall.receiveShadow = allowShadow;
    this.scene.add(sillWall);

    const headerWall = new THREE.Mesh(new THREE.BoxGeometry(27.6, 0.46, 0.26), plasterMat);
    headerWall.position.set(-5.2, 3.77, -13.13);
    headerWall.castShadow = allowShadow;
    this.scene.add(headerWall);

    const windowGlass = new THREE.Mesh(new THREE.PlaneGeometry(27.4, 2.86), this.mats.glassTint);
    windowGlass.position.set(-5.2, 2.13, -13.1);
    this.scene.add(windowGlass);
    for (let i = 0; i <= 9; i++) {
      const mx = -18.9 + i * 3.04;
      const mullion = new THREE.Mesh(new THREE.BoxGeometry(0.08, 2.88, 0.14), this.mats.darkSteel);
      mullion.position.set(mx, 2.13, -13.1);
      mullion.castShadow = allowShadow;
      this.scene.add(mullion);
    }

    // Wood-slat accent back wall behind flagship Boardroom
    const slatBackWall = new THREE.Mesh(new THREE.BoxGeometry(10.6, 4.0, 0.28), slatMat);
    slatBackWall.position.set(13.9, 2.0, -13.13);
    slatBackWall.castShadow = allowShadow;
    slatBackWall.receiveShadow = allowShadow;
    this.scene.add(slatBackWall);

    // AgentOS glowing sign above window/boardroom boundary
    const signFrame = new THREE.Mesh(new THREE.BoxGeometry(4.8, 1.08, 0.08), this.mats.matteCharcoal);
    signFrame.position.set(2.0, 3.22, -12.92);
    this.scene.add(signFrame);
    const signScreen = new THREE.Mesh(
      new THREE.PlaneGeometry(4.62, 0.94),
      new THREE.MeshStandardMaterial({
        map: this.textures.agentOsSignMap,
        emissiveMap: this.textures.agentOsSignMap,
        emissive: 0xffffff,
        emissiveIntensity: 0.45,
        roughness: 0.3,
      }),
    );
    signScreen.position.set(2.0, 3.22, -12.87);
    this.scene.add(signScreen);

    // Low baseboard curbs along open cutaway edges (front/right)
    const frontCurb = new THREE.Mesh(new THREE.BoxGeometry(38.2, 0.1, 0.16), this.mats.darkSteel);
    frontCurb.position.set(0, 0.05, 13.08);
    this.scene.add(frontCurb);
    const rightCurb = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.1, 26.2), this.mats.darkSteel);
    rightCurb.position.set(19.08, 0.05, 0);
    this.scene.add(rightCurb);

    // Three Sprint Whiteboards along left wall
    for (const wz of [-5.8, -0.4, 5.0]) {
      const wbFrame = new THREE.Mesh(new THREE.BoxGeometry(0.08, 1.9, 3.6), this.mats.darkSteel);
      wbFrame.position.set(-18.96, 1.9, wz);
      this.scene.add(wbFrame);
      const wbFace = new THREE.Mesh(
        new THREE.PlaneGeometry(3.44, 1.74),
        new THREE.MeshStandardMaterial({ map: this.textures.whiteboardMap, roughness: 0.32 }),
      );
      wbFace.position.set(-18.91, 1.9, wz);
      wbFace.rotation.y = Math.PI / 2;
      this.scene.add(wbFace);
    }

    // Framed architectural posters along left front wall
    [0, 1, 0, 1].forEach((variant, i) => {
      const pz = 8.4 + i * 1.15;
      const pf = new THREE.Mesh(new THREE.BoxGeometry(0.06, 1.04, 0.82), this.mats.walnut);
      pf.position.set(-18.97, 1.9, pz);
      this.scene.add(pf);
      const art = new THREE.Mesh(
        new THREE.PlaneGeometry(0.72, 0.94),
        new THREE.MeshStandardMaterial({ map: this.textures.posterMaps[variant], roughness: 0.55 }),
      );
      art.position.set(-18.93, 1.9, pz);
      art.rotation.y = Math.PI / 2;
      this.scene.add(art);
    });

    // Flagship Glass-partitioned Boardroom (X: 8.8..18.8, Z: -12.9..-1.4)
    const addGlassWall = (x: number, z: number, w: number, rotY = 0) => {
      const g = new THREE.Group();
      g.position.set(x, 0, z);
      g.rotation.y = rotY;
      const topBar = new THREE.Mesh(new THREE.BoxGeometry(w, 0.08, 0.09), this.mats.darkSteel);
      topBar.position.y = 2.95;
      g.add(topBar);
      const botBar = new THREE.Mesh(new THREE.BoxGeometry(w, 0.1, 0.09), this.mats.darkSteel);
      botBar.position.y = 0.05;
      g.add(botBar);
      const pane = new THREE.Mesh(new THREE.PlaneGeometry(w, 2.82), this.mats.glassTint);
      pane.position.y = 1.48;
      g.add(pane);
      const cols = Math.max(2, Math.round(w / 1.8));
      for (let i = 0; i <= cols; i++) {
        const post = new THREE.Mesh(new THREE.BoxGeometry(0.06, 2.95, 0.08), this.mats.darkSteel);
        post.position.set(-w / 2 + (i / cols) * w, 1.475, 0);
        g.add(post);
      }
      this.scene.add(g);
    };
    addGlassWall(8.8, -8.3, 9.0, Math.PI / 2); // West glass wall (doorway south)
    addGlassWall(14.7, -1.4, 8.2, 0);          // South glass wall

    // Boardroom giant presentation TV
    const tvFrame = new THREE.Mesh(new THREE.BoxGeometry(4.4, 2.38, 0.08), this.mats.matteCharcoal);
    tvFrame.position.set(13.8, 2.15, -12.92);
    this.scene.add(tvFrame);
    const tvScreen = new THREE.Mesh(
      new THREE.PlaneGeometry(4.2, 2.2),
      new THREE.MeshStandardMaterial({
        map: this.textures.tvChartMap,
        emissiveMap: this.textures.tvChartMap,
        emissive: 0xffffff,
        emissiveIntensity: 0.42,
        roughness: 0.2,
      }),
    );
    tvScreen.position.set(13.8, 2.15, -12.87);
    this.scene.add(tvScreen);

    // Industrial overhead linear pendant lighting fixtures over all 9 pods
    for (const pz of podCentersZ) {
      for (const px of podCentersX) {
        const pw = 4.6;
        const fixture = new THREE.Mesh(new THREE.BoxGeometry(pw, 0.06, 0.14), this.mats.darkSteel);
        fixture.position.set(px, 3.42, pz);
        this.scene.add(fixture);
        const diffuser = new THREE.Mesh(new THREE.BoxGeometry(pw - 0.12, 0.03, 0.1), this.mats.pendantGlow);
        diffuser.position.set(px, 3.38, pz);
        this.scene.add(diffuser);
        for (const rx of [-pw * 0.36, pw * 0.36]) {
          const rod = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, 0.62, 6), this.mats.darkSteel);
          rod.position.set(px + rx, 3.72, pz);
          this.scene.add(rod);
        }
      }
    }

    // Large double halo pendant ring over the 12-seat boardroom table
    for (const radius of [1.55, 0.92]) {
      const halo = new THREE.Mesh(new THREE.TorusGeometry(radius, 0.04, 10, 40), this.mats.darkSteel);
      halo.rotation.x = Math.PI / 2;
      halo.position.set(13.8, 3.35, -7.2);
      this.scene.add(halo);
      const haloGlow = new THREE.Mesh(new THREE.TorusGeometry(radius, 0.022, 8, 40), this.mats.pendantGlow);
      haloGlow.rotation.x = Math.PI / 2;
      haloGlow.position.set(13.8, 3.32, -7.2);
      this.scene.add(haloGlow);
    }
  }

  private addDeskPod(xs: number[], centerZ: number, seedOffset: number, allowShadow: boolean) {
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const divW = maxX - minX + 1.6;
    const divider = new THREE.Mesh(new THREE.BoxGeometry(divW, 0.5, 0.06), this.mats.feltDivider);
    divider.position.set((minX + maxX) / 2, 1.0, centerZ);
    divider.castShadow = allowShadow;
    this.scene.add(divider);

    xs.forEach((dx, idx) => {
      const backDesk = buildWorkstationDesk(
        this.mats,
        this.textures.codeScreenMaps[(idx + seedOffset) % 6],
        this.textures.codeScreenMaps[(idx + seedOffset + 2) % 6],
        allowShadow,
        idx % 2 === 0,
      );
      backDesk.position.set(dx, 0, centerZ - 0.46);
      this.scene.add(backDesk);

      const backChair = buildOfficeChair(this.mats, (idx + seedOffset) % 2 === 0 ? 0x3b4452 : 0x334e68, allowShadow);
      backChair.position.set(dx, 0, centerZ - 1.3);
      this.scene.add(backChair);

      const frontDesk = buildWorkstationDesk(
        this.mats,
        this.textures.codeScreenMaps[(idx + seedOffset + 3) % 6],
        this.textures.codeScreenMaps[(idx + seedOffset + 5) % 6],
        allowShadow,
        idx % 2 === 1,
      );
      frontDesk.position.set(dx, 0, centerZ + 0.46);
      frontDesk.rotation.y = Math.PI;
      this.scene.add(frontDesk);

      const frontChair = buildOfficeChair(this.mats, (idx + seedOffset) % 2 === 0 ? 0x374151 : 0x3e4c59, allowShadow);
      frontChair.position.set(dx, 0, centerZ + 1.3);
      frontChair.rotation.y = Math.PI;
      this.scene.add(frontChair);
    });
  }

  private buildFurniture() {
    const allowShadow = !this.isSoftwareGl;

    // 1. Nine spacious workstation pods (3 cols × 3 rows) = 54 dual-monitor desks!
    const podRows: Array<{ z: number; seed: number }> = [
      { z: -4.8, seed: 0 },
      { z: 1.2, seed: 2 },
      { z: 7.2, seed: 4 },
    ];
    for (const row of podRows) {
      this.addDeskPod([-14.6, -12.6, -10.6], row.z, row.seed, allowShadow);
      this.addDeskPod([-6.2, -4.2, -2.2], row.z, row.seed + 1, allowShadow);
      this.addDeskPod([2.2, 4.2, 6.2], row.z, row.seed + 3, allowShadow);
    }

    // 2. Flagship Glass Boardroom — 6.2m walnut conference table & 12 chairs
    const tableGroup = new THREE.Group();
    tableGroup.position.set(13.8, 0, -7.2);
    const tableTop = new THREE.Mesh(new THREE.BoxGeometry(6.2, 0.06, 1.8), this.mats.walnut);
    tableTop.position.y = 0.74;
    tableTop.castShadow = allowShadow;
    tableTop.receiveShadow = allowShadow;
    tableGroup.add(tableTop);
    for (const tx of [-2.2, 0, 2.2]) {
      const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.065, 0.13, 0.72, 12), this.mats.darkSteel);
      leg.position.set(tx, 0.36, 0);
      leg.castShadow = allowShadow;
      tableGroup.add(leg);
      const basePlate = new THREE.Mesh(new THREE.CylinderGeometry(0.34, 0.36, 0.03, 14), this.mats.darkSteel);
      basePlate.position.set(tx, 0.015, 0);
      tableGroup.add(basePlate);
    }
    const laptopBase = new THREE.Mesh(new THREE.BoxGeometry(0.34, 0.018, 0.24), this.mats.brushedAlum);
    laptopBase.position.set(-1.3, 0.78, 0.38);
    tableGroup.add(laptopBase);
    const laptopLid = new THREE.Mesh(new THREE.BoxGeometry(0.34, 0.22, 0.014), this.mats.matteCharcoal);
    laptopLid.position.set(-1.3, 0.88, 0.26);
    laptopLid.rotation.x = -0.22;
    tableGroup.add(laptopLid);
    const carafe = new THREE.Mesh(new THREE.CylinderGeometry(0.045, 0.065, 0.22, 12), this.mats.glassTint);
    carafe.position.set(0.85, 0.88, 0);
    tableGroup.add(carafe);
    addContactShadow(tableGroup, this.mats, 6.6, 2.35);
    this.scene.add(tableGroup);

    const meetingChairPositions: [number, number, number][] = [
      [11.3, -8.38, 0],
      [12.55, -8.38, 0],
      [13.8, -8.38, 0],
      [15.05, -8.38, 0],
      [16.3, -8.38, 0],
      [11.3, -6.02, Math.PI],
      [12.55, -6.02, Math.PI],
      [13.8, -6.02, Math.PI],
      [15.05, -6.02, Math.PI],
      [16.3, -6.02, Math.PI],
      [10.35, -7.2, Math.PI / 2],
      [17.25, -7.2, -Math.PI / 2],
    ];
    for (const [cx, cz, ry] of meetingChairPositions) {
      const ch = buildMeetingChair(this.mats, allowShadow);
      ch.position.set(cx, 0, cz);
      ch.rotation.y = ry;
      this.scene.add(ch);
    }

    // 3. Expanded Coffee Bar & Dual-Sofa Lounge (right-front terrazzo)
    const coffeeBar = buildCoffeeBar(this.mats, allowShadow);
    coffeeBar.position.set(17.8, 0, 5.2);
    this.scene.add(coffeeBar);

    // Four sleek barstools along coffee bar counter
    for (const sz of [3.7, 4.7, 5.7, 6.7]) {
      const stool = new THREE.Group();
      stool.position.set(16.9, 0, sz);
      const seat = new THREE.Mesh(new THREE.CylinderGeometry(0.19, 0.18, 0.05, 16), this.mats.walnut);
      seat.position.y = 0.66;
      seat.castShadow = allowShadow;
      stool.add(seat);
      const post = new THREE.Mesh(new THREE.CylinderGeometry(0.025, 0.03, 0.64, 10), this.mats.darkSteel);
      post.position.y = 0.32;
      stool.add(post);
      const footBase = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.2, 0.025, 14), this.mats.darkSteel);
      footBase.position.y = 0.0125;
      stool.add(footBase);
      addContactShadow(stool, this.mats, 0.48, 0.48);
      this.scene.add(stool);
    }

    const addLoungePair = (cx: number, cz: number) => {
      const southSofa = buildSofa(this.mats, allowShadow);
      southSofa.position.set(cx, 0, cz + 1.45);
      southSofa.rotation.y = Math.PI;
      this.scene.add(southSofa);

      const northSofa = buildSofa(this.mats, allowShadow);
      northSofa.position.set(cx, 0, cz - 1.45);
      northSofa.rotation.y = 0;
      this.scene.add(northSofa);

      const cTable = new THREE.Group();
      cTable.position.set(cx, 0, cz);
      const cTop = new THREE.Mesh(new THREE.CylinderGeometry(0.62, 0.62, 0.04, 24), this.mats.walnut);
      cTop.position.y = 0.42;
      cTop.castShadow = allowShadow;
      cTable.add(cTop);
      for (let i = 0; i < 3; i++) {
        const a = (i / 3) * Math.PI * 2;
        const l = new THREE.Mesh(new THREE.CylinderGeometry(0.025, 0.018, 0.42, 8), this.mats.darkSteel);
        l.position.set(Math.cos(a) * 0.36, 0.21, Math.sin(a) * 0.36);
        cTable.add(l);
      }
      const vase = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.08, 0.16, 12), this.mats.ceramicTerracotta);
      vase.position.set(0.12, 0.52, -0.06);
      cTable.add(vase);
      addContactShadow(cTable, this.mats, 1.45, 1.45);
      this.scene.add(cTable);
    };

    // Main Café Lounge + North Panoramic Window Focus Lounge
    addLoungePair(13.6, 7.4);
    addLoungePair(-2.2, -10.3);

    // 4. Four AgentOS Server Racks (back-left corner)
    for (const rx of [-17.5, -16.5, -15.5, -14.5]) {
      const rack = buildServerRack(this.mats, allowShadow);
      rack.position.set(rx, 0, -11.6);
      this.scene.add(rack);
    }

    // 5. Two Water Dispensers (East near Café & West near Left Wall aisle)
    const waterEast = buildWaterDispenser(this.mats, allowShadow);
    waterEast.position.set(10.2, 0, 2.2);
    waterEast.rotation.y = -Math.PI / 2;
    this.scene.add(waterEast);

    const waterWest = buildWaterDispenser(this.mats, allowShadow);
    waterWest.position.set(-17.8, 0, 2.2);
    waterWest.rotation.y = Math.PI / 2;
    this.scene.add(waterWest);

    // 6. Lush studio potted plants framing corners & aisles
    const plants: [number, number, number, number][] = [
      [-17.8, -8.8, 1.25, 0],
      [-8.4, -11.6, 1.15, 1],
      [4.0, -11.6, 1.2, 2],
      [7.8, -11.6, 1.3, 3],
      [17.8, -11.6, 1.1, 4],
      [17.8, 0.8, 1.0, 5],
      [17.8, 11.4, 1.2, 0],
      [10.8, 11.6, 1.05, 1],
      [-17.6, 11.4, 1.25, 2],
      [-8.4, 11.4, 1.0, 3],
      [0.0, 11.4, 1.05, 4],
    ];
    for (const [px, pz, sc, v] of plants) {
      const p = buildPottedPlant(this.mats, sc, v, allowShadow);
      p.position.set(px, 0, pz);
      this.scene.add(p);
    }
  }

  private createBotAppearance(
    botId: string,
    seated: boolean,
    personality: BotPersonality,
  ): Omit<CharacterSpec, "id" | "name" | "role" | "zone" | "task" | "botId"> {
    let h = 2166136261;
    for (let i = 0; i < botId.length; i++) {
      h ^= botId.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    const pick = <T,>(arr: readonly T[], salt: number): T =>
      arr[Math.abs((h ^ (salt * 2654435761)) >>> 0) % arr.length];

    const skins = [0xf5d1b5, 0xf1c7a5, 0xe8b892, 0xe0ae86, 0xf7d6ba, 0xd8a178] as const;
    const shirts = [0x2563eb, 0x0f766e, 0x4f46e5, 0xbe185d, 0xb45309, 0x0284c7, 0x3f6212, 0x334155, 0xc2410c, 0x6d28d9] as const;
    const pants = [0x1e293b, 0x334155, 0x1f2937, 0x27272a, 0x0f172a] as const;
    const hairs = [0x1f242b, 0x271e1a, 0x171717, 0x332018, 0x3b2316] as const;
    const styles = ["short", "bun", "bob", "wavy", "cap"] as const;

    return {
      skin: pick(skins, 1),
      shirt: pick(shirts, 2),
      pants: pick(pants, 3),
      hair: pick(hairs, 4),
      hairStyle: pick(styles, 5),
      hasGlasses: personality.accessory.preferGlasses ?? ((h >>> 3) & 3) === 0,
      hasHeadphones: personality.accessory.preferHeadphones ?? ((h >>> 5) & 3) === 1,
      hasMug: !seated && (personality.accessory.preferMug ?? ((h >>> 7) & 1) === 0),
      seated,
    };
  }

  private getSlotForIndex(index: number): {
    zone: string;
    pos: [number, number, number];
    rotY: number;
    mode: EmployeeAgent["mode"];
    seated: boolean;
    waypoints?: Waypoint[];
  } {
    const slots: Array<{
      zone: string;
      pos: [number, number, number];
      rotY: number;
      mode: EmployeeAgent["mode"];
      seated: boolean;
      waypoints?: Waypoint[];
    }> = [];

    const podDefs: Array<{ name: string; xs: number[]; z: number }> = [
      { name: "Khu Dev A", xs: [-14.6, -12.6, -10.6], z: -4.8 },
      { name: "Khu Dev B", xs: [-14.6, -12.6, -10.6], z: 1.2 },
      { name: "Khu Backend", xs: [-6.2, -4.2, -2.2], z: -4.8 },
      { name: "Khu AI Core", xs: [2.2, 4.2, 6.2], z: -4.8 },
      { name: "Khu QA & Ops", xs: [-6.2, -4.2, -2.2], z: 1.2 },
      { name: "Khu Platform", xs: [2.2, 4.2, 6.2], z: 1.2 },
      { name: "Khu Frontend", xs: [-14.6, -12.6, -10.6], z: 7.2 },
      { name: "Khu Security", xs: [-6.2, -4.2, -2.2], z: 7.2 },
      { name: "Khu Data & ML", xs: [2.2, 4.2, 6.2], z: 7.2 },
    ];

    let deskNum = 1;
    for (const pod of podDefs) {
      for (const dx of pod.xs) {
        slots.push({
          zone: `${pod.name} • Bàn ${deskNum++}`,
          pos: [dx, 0, pod.z - 1.3],
          rotY: 0,
          mode: "typing",
          seated: true,
        });
      }
      for (const dx of pod.xs) {
        slots.push({
          zone: `${pod.name} • Bàn ${deskNum++}`,
          pos: [dx, 0, pod.z + 1.3],
          rotY: Math.PI,
          mode: "typing",
          seated: true,
        });
      }
    }

    // Phòng họp flagship (12 seats)
    const boardroomSeats: Array<[number, number, number]> = [
      [11.3, -6.02, Math.PI],
      [12.55, -6.02, Math.PI],
      [13.8, -6.02, Math.PI],
      [15.05, -6.02, Math.PI],
      [16.3, -6.02, Math.PI],
      [11.3, -8.38, 0],
      [12.55, -8.38, 0],
      [13.8, -8.38, 0],
      [15.05, -8.38, 0],
      [16.3, -8.38, 0],
      [10.35, -7.2, Math.PI / 2],
      [17.25, -7.2, -Math.PI / 2],
    ];
    boardroomSeats.forEach(([x, z, ry], i) => {
      slots.push({
        zone: `Phòng họp • Ghế ${i + 1}`,
        pos: [x, 0, z],
        rotY: ry,
        mode: "meeting_sit",
        seated: true,
      });
    });

    // Presenter spot
    slots.push({
      zone: "Phòng họp • Bảng TV",
      pos: [13.8, 0, -10.8],
      rotY: 0,
      mode: "presenter",
      seated: false,
    });

    // Slot 67: HR / Lounge walker (paths strictly around sofas & coffee table)
    slots.push({
      zone: "Quầy café & Lounge",
      pos: [15.6, 0, 3.4],
      rotY: Math.PI / 2,
      mode: "walker",
      seated: false,
      waypoints: [
        { x: 15.6, z: 3.4, wait: 3.6, faceAngle: Math.PI / 2, activity: "Đang ghé Quầy café" },
        { x: 15.6, z: 7.4, wait: 2.8, faceAngle: -Math.PI / 2, activity: "Đang trò chuyện bên Lounge" },
        { x: 15.6, z: 10.2, wait: 0.4, faceAngle: -Math.PI / 2, activity: "Đang đi vòng khu Lounge" },
        { x: 11.4, z: 10.2, wait: 0.4, faceAngle: Math.PI, activity: "Đang đi qua sảnh café" },
        { x: 11.4, z: 7.4, wait: 3.2, faceAngle: Math.PI / 2, activity: "Đang hỏi thăm góc Lounge" },
        { x: 8.6, z: 3.2, wait: 3.0, faceAngle: -Math.PI / 2, activity: "Đang ở sảnh trung tâm" },
        { x: 8.3, z: -1.8, wait: 2.8, faceAngle: -Math.PI / 2, activity: "Đang dạo qua các đội nhóm" },
        { x: 8.3, z: 3.2, wait: 0.4, faceAngle: Math.PI / 2, activity: "Đang quay lại Quầy café" },
      ],
    });

    // Slot 68: Plant-Care Specialist (Gardener) patrolling potted plants strictly along aisles
    slots.push({
      zone: "Chăm sóc cây xanh",
      pos: [-8.4, 0, -10.5],
      rotY: Math.PI,
      mode: "walker",
      seated: false,
      waypoints: [
        { x: -8.4, z: -10.5, wait: 4.0, faceAngle: Math.PI, activity: "Đang tưới cây cạnh cửa kính" },
        { x: -16.6, z: -8.8, wait: 4.0, faceAngle: -Math.PI / 2, activity: "Đang chăm chậu cây góc Tây" },
        { x: -16.6, z: 10.6, wait: 3.8, faceAngle: -Math.PI / 4, activity: "Đang tỉa lá chậu góc trước" },
        { x: -8.4, z: 10.6, wait: 3.6, faceAngle: 0, activity: "Đang kiểm tra độ ẩm đất" },
        { x: 0.0, z: 10.6, wait: 3.8, faceAngle: 0, activity: "Đang lau lá xanh bóng mượt" },
        { x: 10.8, z: 10.6, wait: 3.8, faceAngle: 0, activity: "Đang chăm cây khu Café" },
        { x: 8.3, z: 10.6, wait: 0.3, faceAngle: Math.PI, activity: "Đang đi sang hành lang Đông" },
        { x: 8.3, z: 2.2, wait: 0.3, faceAngle: Math.PI / 2, activity: "Đang đi qua khu café" },
        { x: 16.5, z: 2.2, wait: 0.3, faceAngle: Math.PI, activity: "Đang tiến tới cửa phòng họp" },
        { x: 16.9, z: 0.8, wait: 4.0, faceAngle: Math.PI / 2, activity: "Đang tưới cây cửa phòng họp" },
        { x: 16.5, z: -0.6, wait: 0.3, faceAngle: -Math.PI / 2, activity: "Đang đi dọc sảnh" },
        { x: 8.3, z: -0.6, wait: 0.3, faceAngle: Math.PI, activity: "Đang vòng qua hành lang Bắc" },
        { x: 8.3, z: -8.1, wait: 0.3, faceAngle: Math.PI, activity: "Đang đi lên phía cửa kính" },
        { x: 7.8, z: -10.5, wait: 3.8, faceAngle: Math.PI, activity: "Đang chăm cây cạnh bảng hiệu" },
        { x: 7.8, z: -8.1, wait: 0.3, faceAngle: -Math.PI / 2, activity: "Đang quay lại hành lang Bắc" },
        { x: -8.4, z: -8.1, wait: 0.3, faceAngle: Math.PI, activity: "Đang quay lại khu cửa kính" },
      ],
    });

    if (index < slots.length) return slots[index];
    const extra = index - slots.length;
    return {
      zone: "Khu mở rộng",
      pos: [-15.8 + (extra % 16) * 1.45, 0, 10.6 + Math.floor(extra / 16) * 0.95],
      rotY: Math.PI,
      mode: "presenter",
      seated: false,
    };
  }

  private describeBotActivity(bot: BotBubble): string {
    if (bot.status === "working") return `Đang xử lý (${bot.repo})`;
    if (bot.status === "waiting") return `Đang chờ phản hồi (${bot.repo})`;
    if (bot.status === "blocked") return `Đang bị chặn (${bot.repo})`;
    if (bot.status === "done") return `Đã xong việc (${bot.repo})`;
    return `Chưa gắn phiên (${bot.repo})`;
  }

  private disposeAgent(agent: EmployeeAgent) {
    this.scene.remove(agent.rig.root);
    const proxyIdx = this.hitProxies.indexOf(agent.rig.hitProxy);
    if (proxyIdx >= 0) this.hitProxies.splice(proxyIdx, 1);
    agent.rig.root.traverse((obj) => {
      const m = obj as THREE.Mesh;
      if (m.geometry) m.geometry.dispose();
    });
    agent.label.texture.dispose();
    agent.label.material.dispose();
    agent.rig.dispose();
  }

  public setGateCounts(counts: Record<string, number>) {
    this.gateCounts = { ...counts };
    for (const a of this.agents) {
      if (a.linkedBot) {
        this.refreshAgentVisual(a);
      }
    }
  }

  private refreshAgentVisual(agent: EmployeeAgent) {
    const bubble = agent.bubbleTimer > 0 && agent.bubbleText ? agent.bubbleText : null;
    if (agent.linkedBot) {
      const bot = agent.linkedBot;
      const visual = getStatusVisual(bot.status, false);
      const gateCount = this.gateCounts[bot.id] ?? 0;
      const tc = bot.taskCounts;
      const taskBadge =
        tc && (tc.active > 0 || tc.queued > 0)
          ? [tc.active > 0 ? `▶${tc.active}` : null, tc.queued > 0 ? `⏳${tc.queued}` : null]
              .filter(Boolean)
              .join(" ")
          : undefined;
      agent.rig.liveBeacon.visible = true;
      const bm = agent.rig.liveBeacon.material as THREE.MeshStandardMaterial;
      const beaconHex = gateCount > 0 ? 0xf43f5e : visual.hex;
      bm.color.setHex(beaconHex);
      bm.emissive.setHex(beaconHex);
      updateWorkerLabel(
        agent.label,
        bot.name,
        bubble ?? `${agent.personality.shortLabel} • ${visual.shortLabel}`,
        bubble ? "#fde047" : visual.color,
        bubble ? "#fde047" : gateCount > 0 ? "#fb7185" : agent.personality.color,
        true,
        taskBadge,
        gateCount,
      );
      agent.label.sprite.visible = this.labelsVisible;
    } else if (agent.npcProfile) {
      const npc = agent.npcProfile;
      agent.rig.liveBeacon.visible = npc.npcGroup !== "staff";
      if (agent.rig.liveBeacon.visible) {
        const bm = agent.rig.liveBeacon.material as THREE.MeshStandardMaterial;
        const hex = parseInt(npc.badgeColor.replace("#", ""), 16);
        bm.color.setHex(hex);
        bm.emissive.setHex(hex);
      }
      const tag = npc.npcGroup === "client" ? "KHÁCH" : npc.groupLabel;
      updateWorkerLabel(
        agent.label,
        npc.name,
        bubble ?? `${tag} • ${agent.personality.shortLabel}`,
        bubble ? "#fde047" : npc.badgeColor,
        bubble ? "#fde047" : npc.badgeColor,
        npc.npcGroup !== "staff" || Boolean(bubble),
      );
      agent.label.sprite.visible = this.labelsVisible;
    }
  }

  private setBubble(agent: EmployeeAgent, text: string, duration: number) {
    agent.bubbleText = text;
    agent.bubbleTimer = duration;
    this.refreshAgentVisual(agent);
  }

  private getCooldownForPersonality(personalityId: string): number {
    const jitter = 0.7 + Math.random() * 0.9;
    switch (personalityId) {
      case "energetic": return 6.5 * jitter;
      case "curious": return 7.5 * jitter;
      case "coffee": return 8.0 * jitter;
      case "mentor": return 8.5 * jitter;
      case "speedster": return 10.5 * jitter;
      case "perfectionist": return 12.0 * jitter;
      case "calm": return 13.0 * jitter;
      case "focus":
      default: return 19.0 * jitter;
    }
  }

  private pickActionForPersonality(personalityId: string): ActionKind {
    const r = Math.random();
    if (personalityId === "energetic") {
      if (r < 0.4) return "poke";
      if (r < 0.62) return "wave";
      if (r < 0.8) return "water";
      if (r < 0.92) return "chat";
      return "stretch";
    }
    if (personalityId === "coffee") {
      if (r < 0.55) return "coffee";
      if (r < 0.78) return "water";
      if (r < 0.9) return "chat";
      return "stretch";
    }
    if (personalityId === "curious") {
      if (r < 0.38) return "peek";
      if (r < 0.64) return "poke";
      if (r < 0.82) return "water";
      return "chat";
    }
    if (personalityId === "perfectionist") {
      if (r < 0.5) return "peek";
      if (r < 0.76) return "water";
      if (r < 0.9) return "stretch";
      return "coffee";
    }
    if (personalityId === "mentor") {
      if (r < 0.42) return "chat";
      if (r < 0.68) return "poke";
      if (r < 0.84) return "water";
      return "wave";
    }
    if (personalityId === "speedster") {
      if (r < 0.35) return "water";
      if (r < 0.6) return "coffee";
      if (r < 0.8) return "poke";
      return "stretch";
    }
    if (personalityId === "calm") {
      if (r < 0.38) return "water";
      if (r < 0.66) return "coffee";
      if (r < 0.85) return "chat";
      return "stretch";
    }
    // focus
    if (r < 0.45) return "stretch";
    if (r < 0.78) return "water";
    return "coffee";
  }

  private nearestAisleZ(z: number): number {
    const aisles = [-8.1, -1.8, 4.2, 10.2];
    let best = aisles[0];
    let bestD = Math.abs(z - best);
    for (let i = 1; i < aisles.length; i++) {
      const d = Math.abs(z - aisles[i]);
      if (d < bestD) {
        best = aisles[i];
        bestD = d;
      }
    }
    return best;
  }

  private nearestAisleX(x1: number, x2: number): number {
    const aisles = [-16.6, -8.4, 0.0, 8.3];
    const mid = (x1 + x2) * 0.5;
    let best = aisles[0];
    let bestD = Math.abs(mid - best);
    for (let i = 1; i < aisles.length; i++) {
      const d = Math.abs(mid - aisles[i]);
      if (d < bestD) {
        best = aisles[i];
        bestD = d;
      }
    }
    return best;
  }

  private getExitPoints(
    agent: EmployeeAgent,
    fromHome = false,
  ): { points: Array<{ x: number; z: number }>; aisleZ: number } {
    const useHome = fromHome || (agent.actionState === "at_desk" && agent.mode !== "walker");
    const sx = useHome ? agent.homePos.x : agent.rig.root.position.x;
    const sz = useHome ? agent.homePos.z : agent.rig.root.position.z;

    if (agent.mode === "meeting_sit" || agent.mode === "presenter") {
      const inBoardroom = useHome || (sx > 8.6 && sz < -1.4);
      if (inBoardroom) {
        if (agent.mode === "presenter" && useHome) {
          return {
            points: [
              { x: 10.1, z: -10.2 },
              { x: 10.1, z: -2.5 },
              { x: 8.3, z: -2.5 },
              { x: 8.3, z: -1.8 },
            ],
            aisleZ: -1.8,
          };
        }
        const exitZ = sz < -7.2 ? -9.8 : -4.2;
        return {
          points: [
            { x: sx, z: exitZ },
            { x: 10.1, z: exitZ },
            { x: 10.1, z: -2.5 },
            { x: 8.3, z: -2.5 },
            { x: 8.3, z: -1.8 },
          ],
          aisleZ: -1.8,
        };
      }
      const aisleZ = this.nearestAisleZ(sz);
      return { points: [{ x: sx, z: aisleZ }], aisleZ };
    }

    if (!useHome || agent.mode === "walker") {
      const aisleZ = this.nearestAisleZ(sz);
      return { points: [{ x: sx, z: aisleZ }], aisleZ };
    }

    // Seated desk worker: step straight backward away from desk into nearest horizontal aisle
    const behindOffset = Math.abs(agent.homePos.rotY) < 0.5 ? -1.4 : 1.4;
    const aisleZ = this.nearestAisleZ(sz + behindOffset);
    return { points: [{ x: sx, z: aisleZ }], aisleZ };
  }

  private buildCorridorRoute(
    agent: EmployeeAgent,
    dest: { x: number; z: number },
    destAisleZ: number,
    destEntryAisleX?: number,
    fromHome = false,
  ): Array<{ x: number; z: number }> {
    const startX = fromHome ? agent.homePos.x : agent.rig.root.position.x;
    const { points: exitPts, aisleZ: startAisleZ } = this.getExitPoints(agent, fromHome);
    const lastExit = exitPts[exitPts.length - 1];
    const pts: Array<{ x: number; z: number }> = [...exitPts];

    if (destEntryAisleX !== undefined) {
      if (Math.abs(lastExit.x - destEntryAisleX) > 0.15) {
        pts.push({ x: destEntryAisleX, z: startAisleZ });
      }
      if (Math.abs(startAisleZ - dest.z) > 0.15) {
        pts.push({ x: destEntryAisleX, z: dest.z });
      }
      pts.push(dest);
      return pts;
    }

    if (Math.abs(startAisleZ - destAisleZ) < 0.15) {
      if (Math.abs(lastExit.x - dest.x) > 0.15) {
        pts.push({ x: dest.x, z: destAisleZ });
      }
    } else {
      const aisleX = this.nearestAisleX(startX, dest.x);
      pts.push({ x: aisleX, z: startAisleZ });
      pts.push({ x: aisleX, z: destAisleZ });
      if (Math.abs(aisleX - dest.x) > 0.15) {
        pts.push({ x: dest.x, z: destAisleZ });
      }
    }
    pts.push(dest);
    return pts;
  }

  private startAction(agent: EmployeeAgent, kind: ActionKind): boolean {
    // Real bots always stay seated at their desk; only NPCs walk around the office
    if (agent.linkedBot && kind !== "stretch" && kind !== "wave") {
      return false;
    }
    if (kind === "stretch") {
      if (agent.actionState !== "at_desk" && agent.actionKind !== "stretch" && agent.actionKind !== "wave") {
        return false;
      }
      agent.actionState = "interacting";
      agent.actionKind = "stretch";
      agent.actionTimer = 3.2;
      this.setBubble(agent, "Vươn vai thư giãn!", 3.2);
      return true;
    }
    if (kind === "wave") {
      if (agent.actionState !== "at_desk" && agent.actionKind !== "stretch" && agent.actionKind !== "wave") {
        return false;
      }
      agent.actionState = "interacting";
      agent.actionKind = "wave";
      agent.actionTimer = 3.0;
      this.setBubble(agent, "Chào cả nhà nhé!", 3.0);
      return true;
    }
    if (kind === "coffee") {
      const dest = {
        x: 15.6 + (Math.random() - 0.5) * 0.8,
        z: 3.1 + (Math.random() - 0.5) * 0.5,
      };
      const path = this.buildCorridorRoute(agent, dest, 3.1, 8.3);
      const returnSource =
        agent.actionState === "at_desk" ? path : this.buildCorridorRoute(agent, dest, 3.1, 8.3, true);
      agent.actionPath = path;
      agent.returnPath = [...returnSource.slice(0, -1).reverse(), { x: agent.homePos.x, z: agent.homePos.z }];
      agent.targetPos = agent.actionPath.shift() ?? dest;
      agent.actionState = "walking_to_target";
      agent.actionKind = "coffee";
      agent.targetAgentId = null;
      this.setBubble(agent, "Đi lấy café đây!", 2.8);
      return true;
    }
    if (kind === "water") {
      // Pick the closer of the two water dispensers and route strictly along aisles!
      const eastX = 9.45;
      const westX = -17.05;
      const dEast = Math.abs(agent.rig.root.position.x - eastX);
      const dWest = Math.abs(agent.rig.root.position.x - westX);
      const useEast = dEast <= dWest;
      const dest = {
        x: useEast ? eastX : westX,
        z: 2.2 + (Math.random() - 0.5) * 0.35,
      };
      const entryX = useEast ? 8.3 : -16.6;
      const path = this.buildCorridorRoute(agent, dest, 2.2, entryX);
      const returnSource =
        agent.actionState === "at_desk" ? path : this.buildCorridorRoute(agent, dest, 2.2, entryX, true);
      agent.actionPath = path;
      agent.returnPath = [...returnSource.slice(0, -1).reverse(), { x: agent.homePos.x, z: agent.homePos.z }];
      agent.targetPos = agent.actionPath.shift() ?? dest;
      agent.actionState = "walking_to_target";
      agent.actionKind = "water";
      agent.targetAgentId = null;
      this.setBubble(agent, "Đi lấy nước mát!", 2.8);
      return true;
    }

    // Social interactions pick nearby desk coworkers and always approach from behind their chair
    const candidates = this.agents.filter(
      (other) => other.spec.id !== agent.spec.id && other.mode === "typing",
    );
    if (candidates.length === 0) return false;
    candidates.sort((a, b) => {
      const da = Math.hypot(a.homePos.x - agent.rig.root.position.x, a.homePos.z - agent.rig.root.position.z);
      const db = Math.hypot(b.homePos.x - agent.rig.root.position.x, b.homePos.z - agent.rig.root.position.z);
      return da - db;
    });
    const poolSize = Math.min(candidates.length, 6);
    const target = candidates[Math.floor(Math.random() * poolSize)];
    const tx = target.homePos.x;
    const tz = target.homePos.z;
    // Always stand behind target's chair (never on the desk side!)
    const targetBehindSign = Math.abs(target.homePos.rotY) < 0.5 ? -1 : 1;
    const dest = {
      x: tx + (Math.random() - 0.5) * 0.25,
      z: tz + targetBehindSign * 0.92,
    };
    const destAisleZ = this.nearestAisleZ(tz + targetBehindSign * 1.4);
    const path = this.buildCorridorRoute(agent, dest, destAisleZ);
    const returnSource =
      agent.actionState === "at_desk" ? path : this.buildCorridorRoute(agent, dest, destAisleZ, undefined, true);

    agent.actionPath = path;
    agent.returnPath = [...returnSource.slice(0, -1).reverse(), { x: agent.homePos.x, z: agent.homePos.z }];
    agent.targetPos = agent.actionPath.shift() ?? dest;
    agent.actionState = "walking_to_target";
    agent.actionKind = kind;
    agent.targetAgentId = target.spec.id;
    const msg =
      kind === "poke"
        ? "Qua chọc bạn chút!"
        : kind === "peek"
          ? "Qua ngó màn hình..."
          : "Qua tám chuyện tí!";
    this.setBubble(agent, msg, 2.6);
    return true;
  }

  public triggerAction(id: string, kind: "poke" | "coffee" | "water" | "stretch" | "wave") {
    const agent = this.agents.find((a) => a.spec.id === id || a.spec.botId === id);
    if (!agent) return;
    agent.reactionTimer = 0;
    this.startAction(agent, kind);
  }

  public sparkMeetingApplause() {
    this.meetingApplauseTimer = 3.2;
    this.meetingSpeakerId = null;
    const shouts = ["Hoan hô!", "Quá đỉnh!", "Chốt đơn!", "Tuyệt vời!", "Đồng ý 100%!"];
    let idx = 0;
    for (const a of this.agents) {
      if (a.mode === "presenter") {
        this.setBubble(a, "Cảm ơn cả nhà rất nhiều!", 3.2);
      } else if (a.mode === "meeting_sit") {
        this.setBubble(a, shouts[idx % shouts.length], 2.8);
        idx++;
      }
    }
  }

  public setBotPersonality(id: string, personalityId: string) {
    const next = getPersonalityById(personalityId);
    if (!next) return;
    const agent = this.agents.find((a) => a.spec.id === id || a.spec.botId === id);
    if (!agent) return;
    if (agent.linkedBot) {
      savePersonalityOverride(agent.linkedBot.id, personalityId);
    } else if (agent.npcProfile) {
      agent.npcProfile.personality = next;
    }
    agent.personality = next;
    this.refreshAgentVisual(agent);
    this.callbacks.onRosterChange?.(this.getRoster());
    if (this.selectedId === agent.spec.id) {
      this.callbacks.onSelectEmployee(this.toEmployeeInfo(agent));
    }
  }

  public setNpcCount(count: number) {
    const clamped = Math.max(0, Math.min(48, count));
    this.npcCount = clamped;
    this.cachedNpcs = generateRandomNpcs(clamped, this.npcSeed);
    this.syncBots(this.lastBots);
  }

  public randomizeNpcs() {
    this.npcSeed = Math.floor(Math.random() * 1_000_000) + 1;
    this.cachedNpcs = generateRandomNpcs(this.npcCount, this.npcSeed);
    this.syncBots(this.lastBots);
  }

  private buildScatteredDeskSlots(startIndex: number, seed: number): number[] {
    const pods: number[][] = Array.from({ length: 9 }, () => []);
    for (let idx = Math.max(0, startIndex); idx < 54; idx++) {
      const podIdx = Math.floor(idx / 6);
      pods[podIdx].push(idx);
    }

    let state = (seed ^ Math.imul(startIndex + 1, 2654435761)) >>> 0;
    const nextRand = () => {
      state |= 0;
      state = (state + 0x6d2b79f5) | 0;
      let t = Math.imul(state ^ (state >>> 15), 1 | state);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
    const shuffle = <T,>(arr: T[]) => {
      for (let i = arr.length - 1; i > 0; i--) {
        const j = Math.floor(nextRand() * (i + 1));
        const tmp = arr[i];
        arr[i] = arr[j];
        arr[j] = tmp;
      }
    };

    for (const pod of pods) shuffle(pod);
    const podOrder = [0, 1, 2, 3, 4, 5, 6, 7, 8];
    shuffle(podOrder);

    const scattered: number[] = [];
    let added = true;
    while (added) {
      added = false;
      for (const podIdx of podOrder) {
        const seat = pods[podIdx].shift();
        if (seat !== undefined) {
          scattered.push(seat);
          added = true;
        }
      }
    }
    return scattered;
  }

  public syncBots(bots: BotBubble[]) {
    this.lastBots = bots;
    const allowShadow = !this.isSoftwareGl;
    const maxAniso = this.renderer.capabilities.getMaxAnisotropy();

    const byId = new Map<string, EmployeeAgent>();
    for (const a of this.agents) {
      byId.set(a.spec.id, a);
    }

    const activeNpcs = this.cachedNpcs;
    const nextIds = new Set<string>([
      ...bots.map((b) => b.id),
      ...activeNpcs.map((n) => n.id),
    ]);

    // Remove agents that are no longer present
    for (let i = this.agents.length - 1; i >= 0; i--) {
      const a = this.agents[i];
      if (!nextIds.has(a.spec.id)) {
        if (this.selectedId === a.spec.id) {
          this.selectedId = null;
          this.followMode = false;
          this.callbacks.onSelectEmployee(null);
        }
        this.disposeAgent(a);
        this.agents.splice(i, 1);
      }
    }

    // 1. Add or update every real bot first (highest slot priority)
    const ordered: EmployeeAgent[] = [];
    bots.forEach((bot, idx) => {
      const rawSlot = this.getSlotForIndex(idx);
      const slot =
        rawSlot.mode === "walker" || rawSlot.mode === "presenter"
          ? { ...rawSlot, mode: "typing" as const, seated: true, waypoints: undefined }
          : rawSlot;
      const existing = byId.get(bot.id);
      if (existing) {
        existing.linkedBot = bot;
        existing.npcProfile = null;
        existing.personality = pickBotPersonality(bot.id);
        existing.spec.name = bot.name;
        existing.spec.role = `${bot.kind === "terminal" ? "Terminal Bot" : "Chat Bot"} • ${bot.repo}`;
        existing.spec.zone = slot.zone;
        existing.spec.task = this.describeBotActivity(bot);
        existing.spec.botId = bot.id;
        existing.activity = this.describeBotActivity(bot);
        existing.mode = slot.mode;
        existing.waypoints = undefined;
        existing.rig.root.position.set(slot.pos[0], slot.pos[1], slot.pos[2]);
        existing.rig.root.rotation.y = slot.rotY;
        existing.homePos = { x: slot.pos[0], z: slot.pos[2], rotY: slot.rotY };
        this.refreshAgentVisual(existing);
        ordered.push(existing);
      } else {
        const personality = pickBotPersonality(bot.id);
        const appearance = this.createBotAppearance(bot.id, slot.seated, personality);
        const spec: CharacterSpec = {
          id: bot.id,
          name: bot.name,
          role: `${bot.kind === "terminal" ? "Terminal Bot" : "Chat Bot"} • ${bot.repo}`,
          zone: slot.zone,
          task: this.describeBotActivity(bot),
          botId: bot.id,
          ...appearance,
        };
        const rig = buildCharacter(spec, this.mats, allowShadow);
        rig.root.position.set(slot.pos[0], slot.pos[1], slot.pos[2]);
        rig.root.rotation.y = slot.rotY;
        const label = createWorkerLabel(maxAniso, slot.seated);
        label.sprite.visible = this.labelsVisible;
        rig.root.add(label.sprite);
        this.scene.add(rig.root);
        this.hitProxies.push(rig.hitProxy);
        const agent: EmployeeAgent = {
          spec,
          rig,
          phase: idx * 1.13,
          mode: slot.mode,
          baseActivity: this.describeBotActivity(bot),
          waypoints: slot.waypoints,
          wpIndex: 0,
          waitTimer: slot.waypoints ? slot.waypoints[0].wait * personality.motion.waitScale : 0,
          activity: this.describeBotActivity(bot),
          linkedBot: bot,
          npcProfile: null,
          personality,
          label,
          homePos: { x: slot.pos[0], z: slot.pos[2], rotY: slot.rotY },
          actionState: "at_desk",
          actionKind: null,
          actionCooldown: 3.5 + Math.random() * 5.0,
          actionTimer: 0,
          targetPos: null,
          actionPath: [],
          returnPath: [],
          targetAgentId: null,
          reactionTimer: 0,
          reactionFromAngle: 0,
          bubbleText: null,
          bubbleTimer: 0,
        };
        this.refreshAgentVisual(agent);
        ordered.push(agent);
      }
    });

    // 2. Scatter ambient NPCs naturally across all 9 desk pods, while keeping Boss, HR, Gardener, Clients & a few staff in special areas
    const npcStartIdx = bots.length;
    const scatteredDeskSlots = this.buildScatteredDeskSlots(npcStartIdx, this.npcSeed);
    const totalStaffCount = activeNpcs.filter((n) => n.npcGroup === "staff").length;
    const boardroomStaffQuota =
      totalStaffCount >= 12 ? 4 : totalStaffCount >= 8 ? 3 : totalStaffCount >= 4 ? 2 : 0;
    const spacedBoardroomSeats = [59, 62, 57, 65, 60, 58, 63, 61, 64, 56];
    let clientSlotCursor = 0;
    let deskSlotCursor = 0;
    let boardroomExtraCursor = 0;
    activeNpcs.forEach((npc, i) => {
      let slotIndex = npcStartIdx + deskSlotCursor;
      if (npc.npcGroup === "boss") {
        slotIndex = 66; // Boardroom presenter spot in front of giant TV
      } else if (npc.npcGroup === "hr") {
        slotIndex = 67; // Roaming café, lounge & central aisle welcoming staff
      } else if (npc.npcGroup === "gardener") {
        slotIndex = 68; // Roaming potted plants watering & trimming leaves
      } else if (npc.npcGroup === "client") {
        slotIndex = clientSlotCursor === 0 ? 54 : 56; // VIP seats spaced apart facing Boss & table inside glass Boardroom
        clientSlotCursor++;
      } else if (boardroomExtraCursor < boardroomStaffQuota) {
        slotIndex = spacedBoardroomSeats[boardroomExtraCursor];
        boardroomExtraCursor++;
      } else {
        if (deskSlotCursor < scatteredDeskSlots.length) {
          slotIndex = scatteredDeskSlots[deskSlotCursor];
        } else {
          slotIndex = Math.max(69, npcStartIdx + deskSlotCursor + 15);
        }
        deskSlotCursor++;
      }
      if (slotIndex < 0) slotIndex = npcStartIdx + i;

      const slot = this.getSlotForIndex(slotIndex);
      const existing = byId.get(npc.id);
      if (existing) {
        existing.npcProfile = npc;
        existing.spec.zone = slot.zone;
        existing.mode = slot.mode;
        existing.waypoints = slot.waypoints;
        if (slot.mode !== "walker" && existing.actionState === "at_desk") {
          existing.rig.root.position.set(slot.pos[0], slot.pos[1], slot.pos[2]);
          existing.rig.root.rotation.y = slot.rotY;
        }
        existing.homePos = { x: slot.pos[0], z: slot.pos[2], rotY: slot.rotY };
        this.refreshAgentVisual(existing);
        ordered.push(existing);
      } else {
        const spec: CharacterSpec = {
          id: npc.id,
          name: npc.name,
          role: `${npc.role} • ${npc.repo}`,
          zone: slot.zone,
          task: npc.activity,
          botId: npc.id,
          skin: npc.skin,
          shirt: npc.shirt,
          pants: npc.pants,
          hair: npc.hair,
          hairStyle: npc.hairStyle,
          hasGlasses: npc.personality.accessory.preferGlasses ?? (i % 3 === 0),
          hasHeadphones: npc.personality.accessory.preferHeadphones ?? (i % 4 === 1),
          hasMug: !slot.seated && (npc.personality.accessory.preferMug ?? (i % 2 === 0)),
          seated: slot.seated,
        };
        const rig = buildCharacter(spec, this.mats, allowShadow);
        rig.root.position.set(slot.pos[0], slot.pos[1], slot.pos[2]);
        rig.root.rotation.y = slot.rotY;
        const label = createWorkerLabel(maxAniso, slot.seated);
        label.sprite.visible = this.labelsVisible;
        rig.root.add(label.sprite);
        this.scene.add(rig.root);
        this.hitProxies.push(rig.hitProxy);
        const agent: EmployeeAgent = {
          spec,
          rig,
          phase: (npcStartIdx + i) * 1.37,
          mode: slot.mode,
          baseActivity: npc.activity,
          waypoints: slot.waypoints,
          wpIndex: 0,
          waitTimer: slot.waypoints ? slot.waypoints[0].wait * npc.personality.motion.waitScale : 0,
          activity: npc.activity,
          linkedBot: null,
          npcProfile: npc,
          personality: npc.personality,
          label,
          homePos: { x: slot.pos[0], z: slot.pos[2], rotY: slot.rotY },
          actionState: "at_desk",
          actionKind: null,
          actionCooldown: 2.5 + Math.random() * 10.0,
          actionTimer: 0,
          targetPos: null,
          actionPath: [],
          returnPath: [],
          targetAgentId: null,
          reactionTimer: 0,
          reactionFromAngle: 0,
          bubbleText: null,
          bubbleTimer: 0,
        };
        this.refreshAgentVisual(agent);
        ordered.push(agent);
      }
    });

    this.agents.length = 0;
    this.agents.push(...ordered);
    this.updateSelectionVisuals();
    this.callbacks.onRosterChange?.(this.getRoster());
    if (this.selectedId) {
      const sel = this.agents.find((a) => a.spec.id === this.selectedId);
      if (sel) this.callbacks.onSelectEmployee(this.toEmployeeInfo(sel), false);
    }
  }

  public setLabelsVisible(visible: boolean) {
    this.labelsVisible = visible;
    for (const a of this.agents) {
      a.label.sprite.visible = visible;
    }
  }

  public getRoster(): EmployeeInfo[] {
    return this.agents.map((a) => this.toEmployeeInfo(a));
  }

  public focusEmployee(empId: string, notifyUser = true) {
    const agent = this.agents.find((a) => a.spec.id === empId || a.linkedBot?.id === empId);
    if (!agent) return;
    this.selectedId = agent.spec.id;
    this.followMode = false;
    this.updateSelectionVisuals();
    this.callbacks.onSelectEmployee(this.toEmployeeInfo(agent), notifyUser);
    const sx = agent.mode === "walker" ? agent.rig.root.position.x : agent.homePos.x;
    const sz = agent.mode === "walker" ? agent.rig.root.position.z : agent.homePos.z;
    this.camGoalTarget = new THREE.Vector3(sx, 0.95, sz);
    this.camGoalPos = new THREE.Vector3(sx + 2.9, 2.75, sz + 3.4);
  }

  public setPreset(preset: CameraPresetId) {
    if (preset === "follow") {
      const targetAgent =
        this.agents.find((a) => a.spec.id === this.selectedId) ??
        this.agents.find((a) => a.mode === "walker") ??
        this.agents[0];
      if (!targetAgent) return;
      this.selectedId = targetAgent.spec.id;
      this.updateSelectionVisuals();
      this.followMode = true;
      this.callbacks.onSelectEmployee(this.toEmployeeInfo(targetAgent));
      return;
    }
    this.followMode = false;
    const cfg = CAMERA_PRESETS[preset];
    this.camGoalPos = cfg.pos.clone();
    this.camGoalTarget = cfg.target.clone();
  }

  public applyMood(mood: LightingMoodId) {
    this.currentMood = mood;
    if (mood === "day") {
      this.scene.background = new THREE.Color(0xdce6f2);
      this.fog.color.setHex(0xdce6f2);
      this.skyMat.map = this.textures.skyMaps.day;
      this.skyMat.needsUpdate = true;
      this.sunLight.color.setHex(0xfff1d6);
      this.sunLight.intensity = 1.9;
      this.sunLight.position.set(11, 16, 10);
      this.hemiLight.color.setHex(0xd4e8ff);
      this.hemiLight.groundColor.setHex(0x8f7c66);
      this.hemiLight.intensity = 0.85;
      this.rimLight.color.setHex(0x9ec5ff);
      this.rimLight.intensity = 0.55;
      this.interiorWarmLight.intensity = 0.9;
      this.meetingPointLight.intensity = 0.7;
      this.mats.pendantGlow.emissiveIntensity = 0.45;
      this.mats.lampGlow.emissiveIntensity = 0.55;
      this.renderer.toneMappingExposure = 1.04;
      this.scene.environmentIntensity = 0.65;
    } else if (mood === "sunset") {
      this.scene.background = new THREE.Color(0xe6b89c);
      this.fog.color.setHex(0xd8a892);
      this.skyMat.map = this.textures.skyMaps.sunset;
      this.skyMat.needsUpdate = true;
      this.sunLight.color.setHex(0xffb470);
      this.sunLight.intensity = 1.75;
      this.sunLight.position.set(14, 7, 6);
      this.hemiLight.color.setHex(0xffcfad);
      this.hemiLight.groundColor.setHex(0x524558);
      this.hemiLight.intensity = 0.68;
      this.rimLight.color.setHex(0x8da2e6);
      this.rimLight.intensity = 0.65;
      this.interiorWarmLight.intensity = 1.9;
      this.meetingPointLight.intensity = 1.4;
      this.mats.pendantGlow.emissiveIntensity = 0.95;
      this.mats.lampGlow.emissiveIntensity = 1.15;
      this.renderer.toneMappingExposure = 1.0;
      this.scene.environmentIntensity = 0.52;
    } else {
      this.scene.background = new THREE.Color(0x111827);
      this.fog.color.setHex(0x111827);
      this.skyMat.map = this.textures.skyMaps.night;
      this.skyMat.needsUpdate = true;
      this.sunLight.color.setHex(0x7aa2f7);
      this.sunLight.intensity = 0.65;
      this.sunLight.position.set(-10, 14, -8);
      this.hemiLight.color.setHex(0x283556);
      this.hemiLight.groundColor.setHex(0x181c28);
      this.hemiLight.intensity = 0.55;
      this.rimLight.color.setHex(0x60a5fa);
      this.rimLight.intensity = 0.55;
      this.interiorWarmLight.intensity = 4.6;
      this.meetingPointLight.intensity = 3.2;
      this.mats.pendantGlow.emissiveIntensity = 1.35;
      this.mats.lampGlow.emissiveIntensity = 1.6;
      this.renderer.toneMappingExposure = 1.12;
      this.scene.environmentIntensity = 0.28;
    }
  }

  public getMood(): LightingMoodId {
    return this.currentMood;
  }

  public setPaused(p: boolean) {
    this.paused = p;
  }

  public setSpeed(s: number) {
    this.speed = s;
  }

  public clearSelection() {
    this.selectedId = null;
    this.followMode = false;
    this.updateSelectionVisuals();
    this.callbacks.onSelectEmployee(null);
  }

  private toEmployeeInfo(agent: EmployeeAgent): EmployeeInfo {
    if (agent.linkedBot) {
      const bot = agent.linkedBot;
      return {
        id: agent.spec.id,
        name: bot.name,
        role: agent.spec.role,
        zone: agent.spec.zone,
        task: agent.spec.task,
        activity: agent.activity,
        botId: bot.id,
        botName: bot.name,
        botStatus: bot.status,
        botKind: bot.kind,
        repo: bot.repo,
        personality: agent.personality,
        isNpc: false,
        work: bot.work,
      };
    }
    const npc = agent.npcProfile!;
    return {
      id: agent.spec.id,
      name: npc.name,
      role: npc.role,
      zone: agent.spec.zone,
      task: npc.activity,
      activity: agent.activity,
      botId: npc.id,
      botName: npc.name,
      botStatus: npc.status,
      botKind: "terminal",
      repo: npc.repo,
      personality: agent.personality,
      isNpc: true,
      npcGroup: npc.npcGroup,
      npcGroupLabel: npc.groupLabel,
    };
  }

  private updateSelectionVisuals() {
    for (const a of this.agents) {
      a.rig.selectRing.visible = a.spec.id === this.selectedId;
    }
  }

  private onPointerDown = (e: PointerEvent) => {
    this.pointerDownPos = { x: e.clientX, y: e.clientY };
  };

  private onPointerUp = (e: PointerEvent) => {
    const dx = e.clientX - this.pointerDownPos.x;
    const dy = e.clientY - this.pointerDownPos.y;
    if (dx * dx + dy * dy > 36) return; // drag, not click

    const rect = this.renderer.domElement.getBoundingClientRect();
    this.pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    this.pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
    this.raycaster.setFromCamera(this.pointer, this.camera);
    const hits = this.raycaster.intersectObjects(this.hitProxies, false);
    if (hits.length > 0) {
      const empId = hits[0].object.userData.employeeId as string | undefined;
      if (empId) {
        this.focusEmployee(empId, true);
      }
    }
  };

  private onPointerMove = (e: PointerEvent) => {
    const now = performance.now();
    if (now - this.lastHoverRaycast < 75) return;
    this.lastHoverRaycast = now;
    const rect = this.renderer.domElement.getBoundingClientRect();
    this.pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    this.pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
    this.raycaster.setFromCamera(this.pointer, this.camera);
    const hits = this.raycaster.intersectObjects(this.hitProxies, false);
    this.renderer.domElement.style.cursor = hits.length > 0 ? "pointer" : "grab";
  };

  private onWebGlContextLost = (e: Event) => {
    e.preventDefault();
    this.callbacks.onContextLost?.(true);
  };

  private onWebGlContextRestored = () => {
    this.callbacks.onContextLost?.(false);
  };

  private handleResize() {
    if (this.disposed) return;
    const w = Math.max(this.container.clientWidth, 1);
    const h = Math.max(this.container.clientHeight, 1);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h, false);
  }

  private scheduleNextFrame() {
    if (this.disposed) return;
    if (this.isSoftwareGl) {
      this.softwareTimer = window.setTimeout(() => {
        if (!this.disposed) {
          this.rafId = requestAnimationFrame(this.tick);
        }
      }, 80);
    } else {
      this.rafId = requestAnimationFrame(this.tick);
    }
  }

  private tick = (now: number) => {
    if (this.disposed) return;
    const rawDt = Math.min((now - this.lastFrameTime) / 1000, 0.05);
    this.lastFrameTime = now;
    const dt = this.paused ? 0 : rawDt * this.speed;
    this.simTime += dt;

    this.updateEmployees(dt);
    this.updateCamera(rawDt);
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
    if (!this.hasEmittedReady) {
      this.hasEmittedReady = true;
      this.callbacks.onReady?.();
    }

    this.scheduleNextFrame();
  };

  private updateMeetingDirector(dt: number) {
    const presenters = this.agents.filter((a) => a.mode === "presenter" && a.actionState === "at_desk");
    const sitters = this.agents.filter((a) => a.mode === "meeting_sit" && a.actionState === "at_desk");
    if (presenters.length === 0 && sitters.length === 0) return;

    if (this.meetingApplauseTimer > 0) {
      this.meetingApplauseTimer -= dt;
    }

    this.meetingBeatTimer -= dt;
    if (this.meetingBeatTimer > 0) return;

    this.meetingBeatTimer = 3.4 + Math.random() * 1.1;
    this.meetingBeatStep = (this.meetingBeatStep + 1) % 6;

    if (this.meetingBeatStep === 5) {
      // Periodic enthusiastic team applause!
      this.sparkMeetingApplause();
      return;
    }

    if (this.meetingBeatStep % 2 === 0 && presenters.length > 0) {
      // Boss / Presenter leads the pitch
      const boss = presenters[0];
      this.meetingSpeakerId = boss.spec.id;
      const bossLines = [
        "Mục tiêu quý này tăng 3x!",
        "Xem biểu đồ realtime nè!",
        "Ý kiến anh chị sao ạ?",
        "Tiến độ vượt mong đợi!",
        "Team chuẩn bị ra mắt nhé!",
      ];
      this.setBubble(boss, bossLines[Math.floor(Math.random() * bossLines.length)], 3.2);
      return;
    }

    if (sitters.length > 0) {
      // Alternate between VIP clients and staff speaking up!
      const clients = sitters.filter((s) => s.npcProfile?.npcGroup === "client");
      const staff = sitters.filter((s) => s.npcProfile?.npcGroup !== "client");
      const pickPool = this.meetingBeatStep === 1 && clients.length > 0 ? clients : staff.length > 0 ? staff : sitters;
      const speaker = pickPool[Math.floor(Math.random() * pickPool.length)];
      this.meetingSpeakerId = speaker.spec.id;
      const isClient = speaker.npcProfile?.npcGroup === "client";
      const lines = isClient
        ? [
            "Giao diện 3D quá ấn tượng!",
            "Chốt ký hợp đồng này luôn!",
            "Demo chạy siêu mượt!",
            "Rất hài lòng với tiến độ!",
          ]
        : [
            "Em vừa deploy bản mới ạ!",
            "API đang chạy cực ổn định!",
            "Ý tưởng này quá hay luôn!",
            "Để team em xử lý phần này!",
            "Số liệu tăng trưởng đẹp quá!",
          ];
      this.setBubble(speaker, lines[Math.floor(Math.random() * lines.length)], 3.2);
    }
  }

  private updateEmployees(dt: number) {
    const t = this.simTime;
    this.updateMeetingDirector(dt);
    for (const a of this.agents) {
      const { rig, phase } = a;
      const m = a.personality.motion;

      // Update temporary floating bubble label timer
      if (a.bubbleTimer > 0) {
        a.bubbleTimer -= dt;
        if (a.bubbleTimer <= 0) {
          a.bubbleText = null;
          this.refreshAgentVisual(a);
        }
      }

      // Rotate live beacon gently if visible; pulse crimson beacon faster when bot has pending gates
      if (rig.liveBeacon.visible) {
        const hasGate = Boolean(a.linkedBot && (this.gateCounts[a.linkedBot.id] ?? 0) > 0);
        rig.liveBeacon.rotation.y = t * (hasGate ? 3.2 : 1.4) + phase;
        rig.liveBeacon.position.y =
          (a.spec.seated ? 1.62 : 1.82) + Math.sin(t * (hasGate ? 5.0 : 2.5) + phase) * 0.04;
        const pulse = hasGate ? 1.15 + Math.sin(t * 6.0 + phase) * 0.22 : 1.0;
        rig.liveBeacon.scale.setScalar(pulse);
      }

      // Reaction animation when poked by a coworker!
      if (a.reactionTimer > 0 && a.actionState === "at_desk") {
        a.reactionTimer -= dt;
        const jump = Math.max(0, Math.sin(a.reactionTimer * 9.0)) * 0.09;
        rig.body.position.y = (a.spec.seated ? -0.14 : 0.02) + jump;
        rig.head.rotation.y = Math.sin(t * 14 + phase) * 0.35 + a.reactionFromAngle * 0.35;
        rig.head.rotation.x = -0.12;
        rig.leftArm.rotation.x = -1.45 + Math.sin(t * 16) * 0.18;
        rig.rightArm.rotation.x = -1.45 + Math.cos(t * 16) * 0.18;
        rig.leftArm.rotation.z = 0.25;
        rig.rightArm.rotation.z = -0.25;
        continue;
      }

      // Handle active autonomous personality action states (walking along aisles, poking, peeking, coffee, water, stretching, waving)
      if (a.actionState === "walking_to_target" && a.targetPos) {
        const dx = a.targetPos.x - rig.root.position.x;
        const dz = a.targetPos.z - rig.root.position.z;
        const dist = Math.hypot(dx, dz);
        if (dist < 0.16) {
          if (a.actionPath.length > 0) {
            a.targetPos = a.actionPath.shift()!;
            continue;
          }
          a.actionState = "interacting";
          a.actionTimer = a.actionKind === "poke" ? 2.4 : a.actionKind === "coffee" ? 4.2 : 3.2;
          if (a.actionKind === "poke" && a.targetAgentId) {
            const victim = this.agents.find((o) => o.spec.id === a.targetAgentId);
            if (victim) {
              victim.reactionTimer = 2.6;
              victim.reactionFromAngle = Math.atan2(
                rig.root.position.x - victim.rig.root.position.x,
                rig.root.position.z - victim.rig.root.position.z,
              );
              const reply =
                victim.personality.id === "focus"
                  ? "Ơ đang tập trung!"
                  : victim.personality.id === "energetic"
                    ? "Haha chọc lại nhé!"
                    : "Ơ gì thế?!";
              this.setBubble(victim, reply, 2.6);
            }
            this.setBubble(a, "Chọc vai cái!", 2.4);
          } else if (a.actionKind === "coffee") {
            this.setBubble(a, "Nhâm nhi café~", 4.0);
          } else if (a.actionKind === "water") {
            this.setBubble(a, "Rót nước mát~", 3.4);
          } else if (a.actionKind === "peek") {
            this.setBubble(a, "Code xịn đấy!", 3.2);
          } else if (a.actionKind === "chat") {
            this.setBubble(a, "Này bàn chút nhé!", 3.2);
          }
        } else {
          const walkSpeed = 1.65 * m.walkSpeed;
          const step = Math.min(dist, walkSpeed * dt);
          rig.root.position.x += (dx / dist) * step;
          rig.root.position.z += (dz / dist) * step;
          const desiredYaw = Math.atan2(dx, dz);
          let diff = desiredYaw - rig.root.rotation.y;
          diff = Math.atan2(Math.sin(diff), Math.cos(diff));
          rig.root.rotation.y += diff * Math.min(1, dt * 8);

          const sf = 7.8 * m.walkSpeed;
          const stride = Math.sin(t * sf + phase) * 0.52;
          rig.leftLeg.rotation.x = stride;
          rig.rightLeg.rotation.x = -stride;
          rig.leftArm.rotation.x = -stride * 0.72;
          rig.rightArm.rotation.x = stride * 0.72;
          rig.leftArm.rotation.z = 0;
          rig.rightArm.rotation.z = 0;
          rig.body.position.y = Math.abs(Math.sin(t * sf + phase)) * 0.04;
          rig.head.rotation.y *= Math.max(0, 1 - dt * 6);
        }
        continue;
      }

      if (a.actionState === "interacting") {
        a.actionTimer -= dt;
        // Face target if poking/peeking/chatting
        if (a.targetAgentId) {
          const target = this.agents.find((o) => o.spec.id === a.targetAgentId);
          if (target) {
            const desiredYaw = Math.atan2(
              target.rig.root.position.x - rig.root.position.x,
              target.rig.root.position.z - rig.root.position.z,
            );
            let diff = desiredYaw - rig.root.rotation.y;
            diff = Math.atan2(Math.sin(diff), Math.cos(diff));
            rig.root.rotation.y += diff * Math.min(1, dt * 7);
          }
        }
        rig.leftLeg.rotation.x *= Math.max(0, 1 - dt * 8);
        rig.rightLeg.rotation.x *= Math.max(0, 1 - dt * 8);

        if (a.actionKind === "poke") {
          // Playful poking jab with right arm!
          rig.body.position.y = Math.sin(t * 6 + phase) * 0.015;
          rig.rightArm.rotation.x = -1.52 + Math.sin(t * 11) * 0.28;
          rig.rightArm.rotation.z = -0.1;
          rig.leftArm.rotation.x = -0.35;
          rig.head.rotation.x = 0.08;
          rig.head.rotation.y = Math.sin(t * 5) * 0.14;
        } else if (a.actionKind === "stretch") {
          // Big overhead stretch
          const baseY = a.spec.seated ? -0.16 : 0;
          rig.body.position.y = baseY + Math.max(0, Math.sin(t * 2.2)) * 0.04;
          rig.leftArm.rotation.x = -2.65 + Math.sin(t * 3.0) * 0.15;
          rig.rightArm.rotation.x = -2.65 + Math.sin(t * 3.0) * 0.15;
          rig.leftArm.rotation.z = 0.24;
          rig.rightArm.rotation.z = -0.24;
          rig.head.rotation.x = -0.18;
        } else if (a.actionKind === "wave") {
          // Enthusiastic wave
          const baseY = a.spec.seated ? -0.16 : 0;
          rig.body.position.y = baseY + Math.abs(Math.sin(t * 5.0)) * 0.03;
          rig.rightArm.rotation.x = -2.45;
          rig.rightArm.rotation.z = -0.45 + Math.sin(t * 12) * 0.36;
          rig.leftArm.rotation.x = -0.2;
          rig.head.rotation.y = Math.sin(t * 4.5) * 0.22;
        } else if (a.actionKind === "coffee" || a.actionKind === "water") {
          // Face the dispenser/bar when drinking water or coffee
          const targetYaw =
            a.actionKind === "water"
              ? rig.root.position.x > 0
                ? Math.PI / 2
                : -Math.PI / 2
              : Math.atan2(17.8 - rig.root.position.x, 5.2 - rig.root.position.z);
          let diff = targetYaw - rig.root.rotation.y;
          diff = Math.atan2(Math.sin(diff), Math.cos(diff));
          rig.root.rotation.y += diff * Math.min(1, dt * 7);
          // Relaxed drinking / filling cup pose
          rig.body.position.y = Math.sin(t * 2.0 + phase) * 0.01;
          rig.rightArm.rotation.x = -1.25 + Math.sin(t * 2.8) * 0.24;
          rig.leftArm.rotation.x = -0.35;
          rig.head.rotation.x = -0.06 + Math.sin(t * 2.6) * 0.08;
        } else if (a.actionKind === "peek") {
          // Leaning in inspecting coworker's monitors
          rig.body.position.y = Math.sin(t * 2.2 + phase) * 0.012;
          rig.head.rotation.x = 0.18;
          rig.head.rotation.y = Math.sin(t * 2.4) * 0.36;
          rig.leftArm.rotation.x = -0.6;
          rig.rightArm.rotation.x = -0.6;
        } else {
          // Friendly chat gestures
          rig.body.position.y = Math.sin(t * 3.0 + phase) * 0.015;
          rig.leftArm.rotation.x = -0.8 + Math.sin(t * 5.2) * 0.25;
          rig.rightArm.rotation.x = -0.9 + Math.cos(t * 4.8) * 0.28;
          rig.head.rotation.y = Math.sin(t * 2.5) * 0.25;
        }

        if (a.actionTimer <= 0) {
          if (a.actionKind === "stretch" || a.actionKind === "wave") {
            a.actionState = "at_desk";
            a.actionKind = null;
            a.actionCooldown = this.getCooldownForPersonality(a.personality.id);
            rig.leftArm.rotation.z = 0;
            rig.rightArm.rotation.z = 0;
          } else {
            a.actionState = "walking_back";
            a.targetPos = a.returnPath.shift() ?? { x: a.homePos.x, z: a.homePos.z };
            a.targetAgentId = null;
          }
        }
        continue;
      }

      if (a.actionState === "walking_back" && a.targetPos) {
        const dx = a.targetPos.x - rig.root.position.x;
        const dz = a.targetPos.z - rig.root.position.z;
        const dist = Math.hypot(dx, dz);
        if (dist < 0.14) {
          if (a.returnPath.length > 0) {
            a.targetPos = a.returnPath.shift()!;
            continue;
          }
          rig.root.position.x = a.homePos.x;
          rig.root.position.z = a.homePos.z;
          rig.root.rotation.y = a.homePos.rotY;
          rig.leftLeg.rotation.x = a.spec.seated ? -Math.PI / 2 : 0;
          rig.rightLeg.rotation.x = a.spec.seated ? -Math.PI / 2 : 0;
          rig.leftArm.rotation.z = 0;
          rig.rightArm.rotation.z = 0;
          a.actionState = "at_desk";
          a.actionKind = null;
          a.targetPos = null;
          a.actionPath = [];
          a.returnPath = [];
          a.actionCooldown = this.getCooldownForPersonality(a.personality.id);
        } else {
          const walkSpeed = 1.65 * m.walkSpeed;
          const step = Math.min(dist, walkSpeed * dt);
          rig.root.position.x += (dx / dist) * step;
          rig.root.position.z += (dz / dist) * step;
          const desiredYaw = Math.atan2(dx, dz);
          let diff = desiredYaw - rig.root.rotation.y;
          diff = Math.atan2(Math.sin(diff), Math.cos(diff));
          rig.root.rotation.y += diff * Math.min(1, dt * 8);

          const sf = 7.8 * m.walkSpeed;
          const stride = Math.sin(t * sf + phase) * 0.52;
          rig.leftLeg.rotation.x = stride;
          rig.rightLeg.rotation.x = -stride;
          rig.leftArm.rotation.x = -stride * 0.72;
          rig.rightArm.rotation.x = stride * 0.72;
          rig.leftArm.rotation.z = 0;
          rig.rightArm.rotation.z = 0;
          rig.body.position.y = Math.abs(Math.sin(t * sf + phase)) * 0.04;
        }
        continue;
      }

      // Autonomous walking triggers apply to NPCs only; real bots stay seated working at their desk
      if (a.mode === "typing" && !a.linkedBot) {
        a.actionCooldown -= dt;
        if (a.actionCooldown <= 0) {
          const kind = this.pickActionForPersonality(a.personality.id);
          this.startAction(a, kind);
          continue;
        }
      }

      if (a.mode === "typing") {
        rig.leftArm.rotation.z = 0;
        rig.rightArm.rotation.z = 0;
        const st = a.linkedBot?.status ?? a.npcProfile?.status ?? "working";
        if (st === "working") {
          // Brisk active typing modulated by bot personality
          rig.body.position.y = -0.17 + Math.sin(t * 2.4 * m.typingSpeed + phase) * 0.008 * m.bodyBounce;
          rig.head.rotation.y = Math.sin(t * 0.8 * m.headTurnSpeed + phase) * 0.24 * m.headTurnAmp;
          rig.head.rotation.x = 0.08 + m.posturePitch + Math.sin(t * 1.4 * m.typingSpeed + phase) * 0.04 * m.bodyBounce;
          rig.leftArm.rotation.x = -1.08 + Math.sin(t * 15 * m.typingSpeed + phase) * 0.07 * m.typingAmp;
          rig.rightArm.rotation.x = -1.08 + Math.cos(t * 17 * m.typingSpeed + phase) * 0.07 * m.typingAmp;
        } else if (st === "waiting") {
          rig.body.position.y = -0.17 + Math.sin(t * 1.4 + phase) * 0.006 * m.bodyBounce;
          rig.head.rotation.y = Math.sin(t * 0.55 * m.headTurnSpeed + phase) * 0.36 * m.headTurnAmp;
          rig.head.rotation.x = -0.02 + m.posturePitch * 0.35;
          rig.leftArm.rotation.x = -0.82;
          rig.rightArm.rotation.x = -0.82;
        } else if (st === "blocked") {
          rig.body.position.y = -0.175 + Math.sin(t * 3.0 + phase) * 0.006 * m.bodyBounce;
          rig.head.rotation.y = Math.sin(t * 1.1 * m.headTurnSpeed + phase) * 0.28 * m.headTurnAmp;
          rig.head.rotation.x = -0.06;
          rig.leftArm.rotation.x = -0.62;
          rig.rightArm.rotation.x = -0.62;
        } else {
          rig.body.position.y = -0.17 + Math.sin(t * 1.2 + phase) * 0.005 * m.bodyBounce;
          rig.head.rotation.y = Math.sin(t * 0.4 * m.headTurnSpeed + phase) * 0.18 * m.headTurnAmp;
          rig.head.rotation.x = m.posturePitch * 0.2;
          rig.leftArm.rotation.x = -0.7;
          rig.rightArm.rotation.x = -0.7;
        }
      } else if (a.mode === "meeting_sit") {
        if (this.meetingApplauseTimer > 0) {
          // Enthusiastic clapping & nodding during applause!
          rig.body.position.y = -0.15 + Math.abs(Math.sin(t * 7.5 + phase)) * 0.02;
          rig.head.rotation.y = Math.sin(t * 2.4 + phase) * 0.22;
          rig.head.rotation.x = Math.sin(t * 6.0 + phase) * 0.1;
          rig.leftArm.rotation.x = -1.32;
          rig.rightArm.rotation.x = -1.32;
          rig.leftArm.rotation.z = -0.22 + Math.sin(t * 16 + phase) * 0.16;
          rig.rightArm.rotation.z = 0.22 - Math.sin(t * 16 + phase) * 0.16;
        } else if (this.meetingSpeakerId === a.spec.id) {
          // Active seated speaker: raises hand, leans in, gestures expressively!
          rig.body.position.y = -0.155 + Math.sin(t * 3.8 + phase) * 0.012;
          rig.head.rotation.y = Math.sin(t * 2.2 + phase) * 0.36;
          rig.head.rotation.x = -0.06 + Math.sin(t * 4.5 + phase) * 0.09;
          rig.rightArm.rotation.x = -1.85 + Math.sin(t * 6.0 + phase) * 0.32;
          rig.rightArm.rotation.z = -0.22 + Math.cos(t * 4.2 + phase) * 0.16;
          rig.leftArm.rotation.x = -1.05 + Math.sin(t * 4.5 + phase) * 0.2;
          rig.leftArm.rotation.z = 0.12;
        } else {
          // Engaged listeners: nodding, glancing at speaker/TV, taking notes
          rig.body.position.y = -0.17 + Math.sin(t * 2.0 + phase) * 0.008 * m.bodyBounce;
          rig.head.rotation.y = Math.sin(t * 0.9 * m.headTurnSpeed + phase) * 0.42 * m.headTurnAmp;
          rig.head.rotation.x = Math.sin(t * 3.2 + phase) * 0.09;
          rig.leftArm.rotation.x = -0.95 + Math.sin(t * 3.0 * m.typingSpeed + phase) * 0.16 * m.typingAmp;
          rig.rightArm.rotation.x = -1.0 + Math.cos(t * 2.4 * m.typingSpeed + phase) * 0.12 * m.typingAmp;
          rig.leftArm.rotation.z = 0.12;
          rig.rightArm.rotation.z = -0.12;
        }
      } else if (a.mode === "presenter") {
        // Boss paces dynamically across the presentation stage & interacts with TV + audience!
        const paceX = a.homePos.x + Math.sin(t * 0.55) * 1.45;
        const paceZ = a.homePos.z + Math.cos(t * 0.4) * 0.32;
        rig.root.position.x = paceX;
        rig.root.position.z = paceZ;
        const stride = Math.sin(t * 3.2) * 0.22;
        rig.leftLeg.rotation.x = stride;
        rig.rightLeg.rotation.x = -stride;

        if (this.meetingApplauseTimer > 0) {
          rig.root.rotation.y = Math.sin(t * 1.2) * 0.3;
          rig.body.position.y = Math.abs(Math.sin(t * 5.0)) * 0.025;
          rig.leftArm.rotation.x = -2.35 + Math.sin(t * 9) * 0.18;
          rig.rightArm.rotation.x = -2.35 + Math.cos(t * 9) * 0.18;
          rig.leftArm.rotation.z = 0.28;
          rig.rightArm.rotation.z = -0.28;
          rig.head.rotation.y = Math.sin(t * 3.2) * 0.35;
        } else {
          // Alternate facing table and glancing back at giant TV chart
          const glanceTv = Math.sin(t * 0.45) > 0.65;
          rig.root.rotation.y = glanceTv ? Math.PI * 0.82 : Math.sin(t * 0.7) * 0.42;
          rig.body.position.y = Math.abs(Math.sin(t * 3.2)) * 0.016;
          rig.head.rotation.y = Math.sin(t * 1.4 + phase) * 0.42;
          rig.head.rotation.x = Math.sin(t * 3.2) * 0.06;
          rig.rightArm.rotation.x = -1.25 + Math.sin(t * 4.2) * 0.42;
          rig.rightArm.rotation.z = -0.26 + Math.cos(t * 2.8) * 0.18;
          rig.leftArm.rotation.x = -0.85 + Math.cos(t * 3.5) * 0.28;
          rig.leftArm.rotation.z = 0.18;
        }
      } else if (a.mode === "walker" && a.waypoints && a.waypoints.length > 0) {
        const wp = a.waypoints[a.wpIndex];
        const dx = wp.x - rig.root.position.x;
        const dz = wp.z - rig.root.position.z;
        const dist = Math.hypot(dx, dz);

        if (dist < 0.08) {
          if (!a.linkedBot && a.activity !== wp.activity) {
            a.activity = wp.activity;
            this.refreshAgentVisual(a);
          }
          // Smoothly turn to target idle orientation
          let angleDiff = wp.faceAngle - rig.root.rotation.y;
          angleDiff = Math.atan2(Math.sin(angleDiff), Math.cos(angleDiff));
          rig.root.rotation.y += angleDiff * Math.min(1, dt * 4.5);

          // Gentle idle motion
          rig.leftLeg.rotation.x *= Math.max(0, 1 - dt * 8);
          rig.rightLeg.rotation.x *= Math.max(0, 1 - dt * 8);
          rig.leftArm.rotation.x *= Math.max(0, 1 - dt * 8);
          if (a.npcProfile?.npcGroup === "gardener") {
            // Gardener gently tilts arm like watering potted plants!
            rig.rightArm.rotation.x = -1.15 + Math.sin(t * 3.8 + phase) * 0.24;
            rig.leftArm.rotation.x = -0.55;
            rig.head.rotation.x = 0.14;
            if (a.bubbleTimer <= 0) {
              this.setBubble(a, "Tưới cây xanh~", 3.4);
            }
          } else {
            rig.rightArm.rotation.x = a.spec.hasMug
              ? -0.75 + Math.sin(t * 1.5 + phase) * 0.05
              : rig.rightArm.rotation.x * Math.max(0, 1 - dt * 8);
          }
          rig.head.rotation.y = Math.sin(t * 0.9 * m.headTurnSpeed + phase) * 0.25 * m.headTurnAmp;
          rig.body.position.y = Math.sin(t * 2.0 + phase) * 0.008 * m.bodyBounce;

          a.waitTimer -= dt;
          if (a.waitTimer <= 0) {
            a.wpIndex = (a.wpIndex + 1) % a.waypoints.length;
            a.waitTimer = a.waypoints[a.wpIndex].wait * m.waitScale;
          }
        } else {
          // Walk cleanly toward next waypoint at personality speed
          const walkSpeed = 1.18 * m.walkSpeed;
          const step = Math.min(dist, walkSpeed * dt);
          rig.root.position.x += (dx / dist) * step;
          rig.root.position.z += (dz / dist) * step;

          const desiredYaw = Math.atan2(dx, dz);
          let diff = desiredYaw - rig.root.rotation.y;
          diff = Math.atan2(Math.sin(diff), Math.cos(diff));
          rig.root.rotation.y += diff * Math.min(1, dt * 7);

          const strideFreq = 6.5 * m.walkSpeed;
          const stride = Math.sin(t * strideFreq + phase) * 0.48;
          rig.leftLeg.rotation.x = stride;
          rig.rightLeg.rotation.x = -stride;
          rig.leftArm.rotation.x = -stride * 0.72;
          rig.rightArm.rotation.x = a.spec.hasMug ? -0.7 : stride * 0.72;
          rig.body.position.y = Math.abs(Math.sin(t * strideFreq + phase)) * 0.032 * m.bodyBounce;
          rig.head.rotation.y *= Math.max(0, 1 - dt * 6);
        }
      }
    }
  }

  private updateCamera(rawDt: number) {
    const k = 1 - Math.exp(-5.0 * rawDt);
    if (this.followMode && this.selectedId) {
      const targetAgent = this.agents.find((a) => a.spec.id === this.selectedId);
      if (targetAgent) {
        const p = targetAgent.rig.root.position;
        this.scratchVecA.set(p.x, 1.05, p.z);
        this.scratchVecB.set(p.x + 4.4, 3.6, p.z + 5.0);
        this.controls.target.lerp(this.scratchVecA, k);
        this.camera.position.lerp(this.scratchVecB, k);
      }
      return;
    }
    if (this.camGoalPos && this.camGoalTarget) {
      this.camera.position.lerp(this.camGoalPos, k);
      this.controls.target.lerp(this.camGoalTarget, k);
      if (
        this.camera.position.distanceTo(this.camGoalPos) < 0.05 &&
        this.controls.target.distanceTo(this.camGoalTarget) < 0.05
      ) {
        this.camGoalPos = null;
        this.camGoalTarget = null;
      }
    }
  }

  public dispose() {
    this.disposed = true;
    if (this.rafId) cancelAnimationFrame(this.rafId);
    if (this.softwareTimer) clearTimeout(this.softwareTimer);
    this.resizeObserver.disconnect();

    const dom = this.renderer.domElement;
    dom.removeEventListener("pointerdown", this.onPointerDown);
    dom.removeEventListener("pointerup", this.onPointerUp);
    dom.removeEventListener("pointermove", this.onPointerMove);
    dom.removeEventListener("webglcontextlost", this.onWebGlContextLost);
    dom.removeEventListener("webglcontextrestored", this.onWebGlContextRestored);

    this.agents.forEach((a) => {
      a.label.texture.dispose();
      a.label.material.dispose();
      a.rig.dispose();
    });
    this.scene.traverse((obj) => {
      const mesh = obj as THREE.Mesh;
      if (mesh.geometry) mesh.geometry.dispose();
      if (mesh.material) {
        if (Array.isArray(mesh.material)) {
          mesh.material.forEach((m) => m.dispose());
        } else {
          mesh.material.dispose();
        }
      }
    });

    this.mats.dispose();
    this.textures.dispose();
    this.envTarget.dispose();
    this.pmrem.dispose();
    this.controls.dispose();
    this.renderer.dispose();
    if (dom.parentElement === this.container) {
      this.container.removeChild(dom);
    }
  }
}
