/**
 * Global setup: open the test browser once with the lane's flags, read the unmasked WebGL renderer,
 * print it (the run's record of what it drew with), and stop the run when it does not fit the lane.
 */
import { chromium } from "@playwright/test";
import { checkRenderer, glArgs, glLane } from "./glLane";

export default async function globalSetup(): Promise<void> {
  const lane = glLane();
  const browser = await chromium.launch({ args: glArgs(lane) });
  try {
    const page = await browser.newPage();
    const renderer = await page.evaluate(() => {
      const gl = document.createElement("canvas").getContext("webgl2");
      if (!gl) return null;
      const info = gl.getExtension("WEBGL_debug_renderer_info");
      return info ? String(gl.getParameter(info.UNMASKED_RENDERER_WEBGL)) : String(gl.getParameter(gl.RENDERER));
    });
    console.log(`[e2e] GL lane ${lane}: ${renderer ?? "none"} (Chromium ${browser.version()})`);
    const problem = checkRenderer(lane, renderer);
    if (problem) throw new Error(problem);
  } finally {
    await browser.close();
  }
}
