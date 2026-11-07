/**
 * Logo files (demo/brands.ts) as textures for the 3D signs. The file is drawn into a canvas at a
 * high resolution at its own aspect ratio (an SVG would otherwise rasterise at its tiny intrinsic
 * size and blur), never recoloured or cropped. One texture per file, shared and kept for the
 * session. A file that fails to load resolves to null, and the sign falls back to its text plate.
 */
import { useEffect, useState } from "react";
import * as THREE from "three";
import { logoUrl, type LogoFile } from "@/demo/brands";

/** Canvas width the artwork is rasterised at; crisp on a sign that fills a 4K frame. */
export const LOGO_TEXTURE_PX = 2048;

const cache = new Map<string, Promise<THREE.CanvasTexture | null>>();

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
  canvas.width = LOGO_TEXTURE_PX;
  canvas.height = Math.max(1, Math.round(LOGO_TEXTURE_PX / logo.aspect));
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

export function loadLogoTexture(logo: LogoFile): Promise<THREE.CanvasTexture | null> {
  const url = logoUrl(logo);
  let pending = cache.get(url);
  if (!pending) {
    logoStatus.set(logo.file, "pending");
    pending = new Promise<THREE.CanvasTexture | null>((resolve) => {
      const img = new Image();
      img.decoding = "async";
      img.onload = () => {
        try {
          resolve(rasterise(img, logo));
        } catch (err) {
          console.warn("logo texture failed, keeping the text sign", url, err);
          resolve(null);
        }
      };
      img.onerror = () => {
        console.warn("logo file did not load, keeping the text sign", url);
        resolve(null);
      };
      img.src = url;
    }).then((tex) => { logoStatus.set(logo.file, tex ? "loaded" : "failed"); return tex; });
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
