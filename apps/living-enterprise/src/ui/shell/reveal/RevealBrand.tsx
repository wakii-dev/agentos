/**
 * The chain the mission served (FPT Shop / Long Châu), as its official logo, small, above the reveal's title (owner decision
 * 2026-11-07; mapping in demo/brands.ts). On the dark card it stands on its plate (Long Châu's file brings its own navy, FPT Shop's a
 * white plate), at its own aspect ratio in a fixed box, so the layout does not move when it loads. Company-wide missions have no chain
 * and show nothing; a file that fails to load shows nothing either.
 */
import { useState } from "react";
import { brandOfMission, logoUrl } from "@/demo/brands";
import { t } from "@/i18n";

/** The plate's height, and the clear space on a plate the file does not fill. */
const PLATE_H = 32;
const PAD = 6;

export function RevealBrand({ missionId }: { missionId: string }) {
  const brand = brandOfMission(missionId);
  const [failedFor, setFailedFor] = useState<string | null>(null);
  if (!brand || failedFor === brand.id) return null;
  const pad = brand.ownGround ? 0 : PAD;
  const height = PLATE_H - pad * 2;
  const width = Math.round(height * brand.logo.aspect);
  return (
    <div className="flex shrink-0 justify-center pb-0.5">
      <div className="overflow-hidden rounded" style={{ background: brand.plate, padding: `${pad}px ${pad * 1.5}px` }}>
        <img
          src={logoUrl(brand.logo)}
          alt={t(brand.alt)}
          width={width}
          height={height}
          draggable={false}
          onError={() => setFailedFor(brand.id)}
          data-testid="reveal-brand"
          data-brand={brand.id}
          className="block select-none"
          style={{ width, height }}
        />
      </div>
    </div>
  );
}
