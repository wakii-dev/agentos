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
        <h3 id="teach-wiring-title" className="text-sm font-semibold text-ink">Nối các bước</h3>
      </header>
      <form className="flex flex-col gap-2" onSubmit={submit}>
        <label htmlFor="teach-wiring-text" className="text-xs text-muted">
          Nói thứ tự bằng chữ cái hoặc tên bước, ví dụ “A rồi B; C và D song song; khi có B và D thì E đối soát”.
        </label>
        <textarea
          id="teach-wiring-text"
          name="wiring"
          rows={2}
          className="rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        />
        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="ghost" className="px-3 py-1.5 text-xs" disabled={busy}>Đọc cách nối</Button>
          <Button type="button" variant="ghost" className="px-3 py-1.5 text-xs" disabled={busy} onClick={() => onPropose(null)}>
            Nhờ Tím đề xuất
          </Button>
        </div>
      </form>
      {proposal && (
        <div className="flex flex-col gap-2" data-testid="wiring-proposal" data-confirmed={proposal.confirmed ? "true" : "false"}>
          <p className="text-xs text-muted">{WIRING_SOURCE_COPY[proposal.source] ?? ""}</p>
          <p className="text-sm text-ink" data-testid="wiring-readback">{proposal.readback}</p>
          <TeachProcessGraph skills={view.skills} edges={proposal.edges} label="Đồ thị theo đề xuất nối dây" />
          <ul className="flex flex-col gap-1" aria-label="Kết quả kiểm cách nối">
            {proposal.checks.map((check) => (
              <li key={check.code} className={`text-xs leading-5 ${check.ok ? "text-status-ok" : "text-status-err"}`} data-check={check.code} data-ok={check.ok ? "true" : "false"}>
                {check.ok ? "✓" : "✗"} {check.text}
              </li>
            ))}
          </ul>
          {proposal.confirmed ? (
            <p className="text-xs font-semibold text-status-ok" role="status">Đã xác nhận cách nối này.</p>
          ) : (
            <Button className="self-start px-3 py-1.5 text-xs" disabled={busy || !confirmable} onClick={() => onConfirm(proposal.proposal_digest)}>
              {unlocks.length > 0 ? `Xác nhận — sẽ mở khoá ${unlocks.join(", ")}` : "Xác nhận cách nối"}
            </Button>
          )}
          {unlocks.length > 0 && !proposal.confirmed && (
            <p className="text-xs leading-5 text-status-warn" data-testid="wiring-unlocks">
              Cách nối này đổi dữ liệu vào của bước đã khoá {unlocks.join(", ")} — xác nhận sẽ mở khoá và anh/chị cần kiểm tra lại các bước đó.
            </p>
          )}
        </div>
      )}
    </section>
  );
}
