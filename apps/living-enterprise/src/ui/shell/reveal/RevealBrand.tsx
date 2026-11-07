/**
 * The chain the mission served (FPT Shop / Long Châu), as its real logo, small, above the reveal's
 * title (owner decision 2026-11-07; mapping in demo/brands.ts). White artwork on the dark card, at
 * its own aspect ratio in a fixed box, so the layout does not move when it loads. Company-wide
 * missions have no chain and show nothing; a file that fails to load shows nothing either.
 */
import { useState } from "react";
import { brandOfMission, logoUrl } from "@/demo/brands";
import { t } from "@/i18n";

const LOGO_H = 20;

export function RevealBrand({ missionId }: { missionId: string }) {
  const brand = brandOfMission(missionId);
  const [failedFor, setFailedFor] = useState<string | null>(null);
  if (!brand || failedFor === brand.id) return null;
  const width = Math.round(LOGO_H * brand.onDark.aspect);
  return (
    <div className="flex shrink-0 justify-center pb-0.5">
      <img
        src={logoUrl(brand.onDark)}
        alt={t(brand.alt)}
        width={width}
        height={LOGO_H}
        draggable={false}
        onError={() => setFailedFor(brand.id)}
        data-testid="reveal-brand"
        data-brand={brand.id}
        className="block select-none opacity-90"
        style={{ width, height: LOGO_H }}
      />
    </div>
  );
}
