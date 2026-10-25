/**
 * The host decision window in site-grant mode (spec cowork-sheet-row-enrich Q1,
 * B-P0-5): "may Cowork READ this site in your Chrome?". The origin shown is the
 * one the host validated and emitted, never one the chat window handed over;
 * "Cho phép" makes the host store a READ-only grant for exactly that origin.
 */
import { useState } from "react";
import { Globe } from "lucide-react";

import { Button, Card, ErrorNote } from "@/components/ui";

import { type SiteGrantPrompt, siteGrantDecisionFromHostWindow } from "../ipcSiteGrant";

/** Plain-Vietnamese reason a decision did not go through. */
export function describeSiteGrantError(error: unknown): string {
  const raw = String(error);
  if (raw.includes("site_grant_not_pending")) {
    return "Câu hỏi này không còn chờ — có thể đã được trả lời. Anh chị đóng cửa sổ này giúp em.";
  }
  if (raw.includes("not_authenticated") || raw.includes("status_401")) {
    return "Phiên đăng nhập đã hết. Anh chị đăng nhập lại rồi cho phép giúp em.";
  }
  if (raw.includes("status_409")) {
    return "Anh chị đã cho phép quá nhiều trang. Gỡ bớt trang không dùng nữa rồi thử lại giúp em.";
  }
  return `Chưa ghi được lựa chọn (${raw}). Anh chị thử lại giúp em.`;
}

export function SiteGrantDecision({ prompt }: {
  /** `null` when the host sent something this window cannot read. */
  prompt: SiteGrantPrompt | null;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const decide = (allow: boolean) => {
    if (!prompt) return;
    setBusy(true);
    setError("");
    void siteGrantDecisionFromHostWindow(prompt, allow)
      .then(async () => {
        const { getCurrentWindow } = await import("@tauri-apps/api/window");
        await getCurrentWindow().close();
      })
      .catch((e: unknown) => setError(describeSiteGrantError(e)))
      .finally(() => setBusy(false));
  };

  return (
    <main className="min-h-screen bg-bg p-5">
      <Card>
        <h1 id="site-grant-title" className="flex items-center gap-2 text-lg font-semibold text-ink">
          <Globe className="h-5 w-5 text-accent" aria-hidden="true" />Cho phép đọc trang
        </h1>
        {!prompt && <div className="mt-3"><ErrorNote message="Không đọc được câu hỏi này." /></div>}
        {prompt && (
          <div data-testid="site-grant-row" className="mt-3 flex flex-col gap-3 text-sm">
            <p className="text-ink">
              Cho phép Cowork <strong>đọc</strong>{" "}
              <strong data-testid="site-grant-origin" className="break-all">{prompt.origin}</strong>{" "}
              trên Chrome của anh chị?
            </p>
            <ul className="flex list-disc flex-col gap-1 pl-5 text-muted">
              <li>Cowork chỉ mở và đọc trang, không bấm thích, bình luận hay đăng gì.</li>
              <li>Chỉ trang này, chỉ cho tài khoản của anh chị.</li>
            </ul>
          </div>
        )}
        {error && <div className="mt-3"><ErrorNote message={error} /></div>}
        <div className="mt-4 flex gap-2" role="group" aria-labelledby="site-grant-title">
          <Button data-testid="site-grant-allow" disabled={!prompt || busy} onClick={() => decide(true)}>
            Cho phép trang này
          </Button>
          <Button variant="ghost" data-testid="site-grant-deny" disabled={!prompt || busy} onClick={() => decide(false)}>
            Không
          </Button>
        </div>
      </Card>
    </main>
  );
}
