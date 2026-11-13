/**
 * Logo files (demo/brands.ts) as textures for the 3D signs. The file goes into a canvas at its own
 * pixel size and aspect ratio, never recoloured or cropped. One texture per file, shared and kept for the
 * session. A file that fails to load resolves to null, and the sign falls back to its text plate.
 */
import { useEffect, useState } from "react";
import * as THREE from "three";
import { PLATE_WHITE, logoUrl, type LogoFile } from "@/demo/brands";

/** Width of a board's canvas (a board is drawn, a logo beside it is the file's own pixels): crisp on a sign that fills a 4K frame. */
export const LOGO_TEXTURE_PX = 2048;

const cache = new Map<string, Promise<THREE.CanvasTexture | null>>();
const images = new Map<string, Promise<HTMLImageElement | null>>();

export type LogoStatus = "pending" | "loaded" | "failed";

/** Load state per logo file (path under public/), for the DEV handle the look e2e reads. */
export const logoStatus = new Map<string, LogoStatus>();

declare global {
  interface Window {
    /** Dev-only: load state of each logo file the 3D signs asked for. */
    __livingEnterpriseLogos?: () => Record<string, LogoStatus>;
  }
}
if (import.meta.env.DEV && typeof window !== "undefined") window.__livingEnterpriseLogos = () => Object.fromEntries(logoStatus);

function rasterise(img: HTMLImageElement, logo: LogoFile): THREE.CanvasTexture | null {
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.min(img.naturalWidth, LOGO_TEXTURE_PX));
  canvas.height = Math.max(1, Math.round(canvas.width / logo.aspect));
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  tex.generateMipmaps = true;
  tex.minFilter = THREE.LinearMipmapLinearFilter;
  return tex;
}

/** The logo file decoded, once per file; null when it failed (the sign falls back to text). Its state is `logoStatus`. */
export function loadLogoImage(logo: LogoFile): Promise<HTMLImageElement | null> {
  const url = logoUrl(logo);
  let pending = images.get(url);
  if (!pending) {
    logoStatus.set(logo.file, "pending");
    pending = new Promise<HTMLImageElement | null>((resolve) => {
      const img = new Image();
      img.decoding = "async";
      img.onload = () => resolve(img);
      img.onerror = () => {
        console.warn("logo file did not load, keeping the text sign", url);
        resolve(null);
      };
      img.src = url;
    }).then((img) => { logoStatus.set(logo.file, img ? "loaded" : "failed"); return img; });
    images.set(url, pending);
  }
  return pending;
}

export function loadLogoTexture(logo: LogoFile): Promise<THREE.CanvasTexture | null> {
  const url = logoUrl(logo);
  let pending = cache.get(url);
  if (!pending) {
    pending = loadLogoImage(logo).then((img) => {
      if (!img) return null;
      try {
        return rasterise(img, logo);
      } catch (err) {
        logoStatus.set(logo.file, "failed");
        console.warn("logo texture failed, keeping the text sign", url, err);
        return null;
      }
    });
    cache.set(url, pending);
  }
  return pending;
}

/** The texture once loaded; null while loading or when the file failed (render the text plate). */
export function useLogoTexture(logo: LogoFile): THREE.CanvasTexture | null {
  const [tex, setTex] = useState<THREE.CanvasTexture | null>(null);
  useEffect(() => {
    let alive = true;
    void loadLogoTexture(logo).then((t) => { if (alive) setTex(t); });
    return () => { alive = false; };
  }, [logo]);
  return tex;
}

/** A logo centred on a canvas, sized by height, at its own aspect: where it is drawn, in canvas px. */
export function centredLogo(canvas: { w: number; h: number }, aspect: number, logoH: number): { x: number; y: number; w: number; h: number } {
  const w = logoH * aspect;
  return { x: (canvas.w - w) / 2, y: (canvas.h - logoH) / 2, w, h: logoH };
}

const BOARD_INK = "#1f2a44";
const BOARD_FONT = "-apple-system, BlinkMacSystemFont, 'SF Pro Display', 'Segoe UI', Roboto, 'Helvetica Neue', sans-serif";
/** The logo's height, a share of the canvas's height; the rest is clear space. The name's size when it stands in for the logo. */
const BOARD_LOGO_H = 0.84;
const BOARD_TEXT_H = 0.5;

/**
 * A company board's face (BrandWall.Board): one canvas, so the board is one draw call. White, the official logo as it is (it is drawn
 * for white and holds the company's name); null when the file failed, and the name stands alone, as a text plate. Mipmapped and
 * anisotropic: at the default camera it is minified about tenfold.
 */
export function makeBoardTexture(name: string, logo: { image: CanvasImageSource; aspect: number } | null, aspect: number): THREE.CanvasTexture | null {
  const canvas = document.createElement("canvas");
  canvas.width = LOGO_TEXTURE_PX;
  canvas.height = Math.round(LOGO_TEXTURE_PX / aspect);
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  const c = { w: canvas.width, h: canvas.height };
  ctx.fillStyle = PLATE_WHITE;
  ctx.fillRect(0, 0, c.w, c.h);
  if (logo) {
    const at = centredLogo(c, logo.aspect, c.h * BOARD_LOGO_H);
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(logo.image, at.x, at.y, at.w, at.h);
  } else {
    ctx.font = `700 ${Math.round(c.h * BOARD_TEXT_H)}px ${BOARD_FONT}`;
    ctx.textBaseline = "middle";
    ctx.textAlign = "center";
    ctx.fillStyle = BOARD_INK;
    ctx.fillText(name, c.w / 2, c.h / 2);
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  tex.generateMipmaps = true;
  tex.minFilter = THREE.LinearMipmapLinearFilter;
  return tex;
}
