/**
 * Bước nối dây của bài dạy (spec `teach-compose-v2` R-22 · R-31; D-26 · D-35).
 *
 * Người dạy nói cách nối bằng chữ cái/tên ("A rồi B; C và D song song; khi có B và D thì E đối
 * soát") hoặc nhờ Tím đề xuất từ cạnh hiện có. Đề xuất hiện thành đồ thị + câu đọc lại tất định +
 * kết quả từng kiểm; chỉ xác nhận được khi MỌI kiểm đạt. Đề xuất do LLM gợi ý không bao giờ tự áp —
 * phải bấm xác nhận. Đề xuất đổi đầu vào của bước đã khoá ⇒ nút xác nhận nói rõ "sẽ mở khoá C".
 *
 * Ô nhập là form KHÔNG điều khiển (đọc `FormData` lúc gửi) ⇒ không có `useState` song song (INV-1).
 */
import type { FormEvent } from "react";
import { GitBranch } from "lucide-react";
import { Button } from "@/components/ui";
import type { TeachLoopView } from "@/lib/teachLessonApi";
import { WIRING_SOURCE_COPY, wiringConfirmable, wiringUnlocks } from "@/components/teach/teachLessonModel";
import { TeachProcessGraph } from "@/components/teach/TeachProcessGraph";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "teach.wiring-panel.title", defaultMessage: "Nối các bước", description: "Tiêu đề khung nối các bước" },
  label: { id: "teach.wiring-panel.label", defaultMessage: "Nói thứ tự bằng chữ cái hoặc tên bước, ví dụ “A rồi B; C và D song song; khi có B và D thì E đối soát”.", description: "Nhãn ô nhập cách nối bước" },
  read: { id: "teach.wiring-panel.read", defaultMessage: "Đọc cách nối", description: "Nút gửi cách nối để hệ thống đọc" },
  suggest: { id: "teach.wiring-panel.suggest", defaultMessage: "Nhờ Tím đề xuất", description: "Nút nhờ Tím đề xuất cách nối" },
  graph: { id: "teach.wiring-panel.graph", defaultMessage: "Đồ thị theo đề xuất nối dây", description: "Nhãn đồ thị theo đề xuất" },
  checks: { id: "teach.wiring-panel.checks", defaultMessage: "Kết quả kiểm cách nối", description: "Nhãn danh sách kết quả kiểm cách nối" },
  confirmed: { id: "teach.wiring-panel.confirmed", defaultMessage: "Đã xác nhận cách nối này.", description: "Khi đã xác nhận cách nối" },
  confirmUnlock: { id: "teach.wiring-panel.confirm-unlock", defaultMessage: "Xác nhận — sẽ mở khoá {steps}", description: "Nút xác nhận kèm mở khoá các bước; {steps} = chữ cái các bước" },
  confirm: { id: "teach.wiring-panel.confirm", defaultMessage: "Xác nhận cách nối", description: "Nút xác nhận cách nối" },
  unlockWarning: { id: "teach.wiring-panel.unlock-warning", defaultMessage: "Cách nối này đổi dữ liệu vào của bước đã khoá {steps} — xác nhận sẽ mở khoá và anh/chị cần kiểm tra lại các bước đó.", description: "Cảnh báo cách nối đổi đầu vào của bước đã khoá" },
});

export interface TeachWiringPanelProps {
  view: TeachLoopView;
  busy: boolean;
  onPropose: (text: string | null) => void;
  onConfirm: (proposalDigest: string) => void;
}

export function TeachWiringPanel({ view, busy, onPropose, onConfirm }: TeachWiringPanelProps) {
  const proposal = view.wiring;
  const unlocks = wiringUnlocks(view, proposal);
  const confirmable = wiringConfirmable(proposal);

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const text = String(new FormData(event.currentTarget).get("wiring") ?? "").trim();
    if (text) onPropose(text);
  };

  return (
    <section className="flex flex-col gap-3 rounded-2xl border border-line bg-card p-4" aria-labelledby="teach-wiring-title" data-testid="wiring-panel">
      <header className="flex items-center gap-2">
        <GitBranch className="h-4 w-4 text-accent" aria-hidden="true" />
        <h3 id="teach-wiring-title" className="text-sm font-semibold text-ink">{t(MSG.title)}</h3>
      </header>
      <form className="flex flex-col gap-2" onSubmit={submit}>
        <label htmlFor="teach-wiring-text" className="text-xs text-muted">
          {t(MSG.label)}
        </label>
        <textarea
          id="teach-wiring-text"
          name="wiring"
          rows={2}
          className="rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        />
        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="ghost" className="px-3 py-1.5 text-xs" disabled={busy}>{t(MSG.read)}</Button>
          <Button type="button" variant="ghost" className="px-3 py-1.5 text-xs" disabled={busy} onClick={() => onPropose(null)}>
            {t(MSG.suggest)}
          </Button>
        </div>
      </form>
      {proposal && (
        <div className="flex flex-col gap-2" data-testid="wiring-proposal" data-confirmed={proposal.confirmed ? "true" : "false"}>
          <p className="text-xs text-muted">{WIRING_SOURCE_COPY[proposal.source] ?? ""}</p>
          <p className="text-sm text-ink" data-testid="wiring-readback" data-i18n="user-content">{proposal.readback}</p>
          <TeachProcessGraph skills={view.skills} edges={proposal.edges} label={t(MSG.graph)} />
          <ul className="flex flex-col gap-1" aria-label={t(MSG.checks)}>
            {proposal.checks.map((check) => (
              <li key={check.code} className={`text-xs leading-5 ${check.ok ? "text-status-ok" : "text-status-err"}`} data-check={check.code} data-ok={check.ok ? "true" : "false"}>
                {check.ok ? "✓" : "✗"} {check.text}
              </li>
            ))}
          </ul>
          {proposal.confirmed ? (
            <p className="text-xs font-semibold text-status-ok" role="status">{t(MSG.confirmed)}</p>
          ) : (
            <Button className="self-start px-3 py-1.5 text-xs" disabled={busy || !confirmable} onClick={() => onConfirm(proposal.proposal_digest)}>
              {unlocks.length > 0 ? t(MSG.confirmUnlock, { steps: unlocks.join(", ") }) : t(MSG.confirm)}
            </Button>
          )}
          {unlocks.length > 0 && !proposal.confirmed && (
            <p className="text-xs leading-5 text-status-warn" data-testid="wiring-unlocks">
              {t(MSG.unlockWarning, { steps: unlocks.join(", ") })}
            </p>
          )}
        </div>
      )}
    </section>
  );
}
