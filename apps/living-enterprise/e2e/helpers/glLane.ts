/**
 * Which WebGL the test browser draws with (Gate 6B harness). The full scene runs at ~0.8 fps on
 * SwiftShader (software WebGL), on the degraded and the low tier alike, and the app's clock advances
 * once per frame with a 250 ms clamp (src/engine/clock.ts): the page's main thread is busy for
 * seconds at a time and a mission plays ~5x slower than the wall clock. So the e2e lane runs on the
 * machine's GPU through ANGLE by default, and SwiftShader stays selectable for a runner with no GPU.
 *
 * `LE_E2E_GL` = `gpu` (default) | `swiftshader`. The GPU lane fails loud in global setup when the
 * browser ends up on a software renderer anyway, so a run never silently measures SwiftShader.
 */
import { isSoftwareRenderer } from "../../src/scene/adaptiveQuality";

export type GlLane = "gpu" | "swiftshader";

export function glLane(value: string | undefined = process.env.LE_E2E_GL): GlLane {
  if (!value || value === "gpu") return "gpu";
  if (value === "swiftshader") return "swiftshader";
  throw new Error(`LE_E2E_GL=${value}: expected "gpu" or "swiftshader"`);
}

/** ANGLE's native backend per OS; ANGLE picks for any other platform. Verified on Windows (D3D11) only. */
const ANGLE_BACKEND: Partial<Record<NodeJS.Platform, string>> = { win32: "d3d11", darwin: "metal" };

/** Chromium launch flags for the lane. */
export function glArgs(lane: GlLane, platform: NodeJS.Platform = process.platform): string[] {
  if (lane === "swiftshader") return ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"];
  return ["--use-gl=angle", `--use-angle=${ANGLE_BACKEND[platform] ?? "default"}`, "--enable-gpu", "--ignore-gpu-blocklist"];
}

/** The lane's renderer must match it: a GPU lane on a software renderer (or with no WebGL) is an error. */
export function checkRenderer(lane: GlLane, renderer: string | null): string | null {
  if (!renderer) return `no WebGL2 renderer in the test browser (lane ${lane})`;
  if (lane === "gpu" && isSoftwareRenderer(renderer)) {
    return `the GPU lane got a software renderer: ${renderer}. Run with LE_E2E_GL=swiftshader on a machine with no GPU.`;
  }
  return null;
}
