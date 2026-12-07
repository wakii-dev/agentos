/**
 * Hai khối của hộp chi tiết "Chạy lỗi" (spec approvals-rejected-block-failed-runs R-4, #2352):
 * «Đã tra được» (các lời gọi công cụ thành công của ca làm) và «Hệ thống đã giữ lại (chưa gửi)»
 * (lệnh ghi / chuyển giao bị giữ sau lỗi hệ thống). Khối «Lỗi» ở `FailedRunDetailDialog`.
 *
 * Nội dung lệnh bị giữ hiện NGUYÊN VĂN (đã che dữ liệu nhạy cảm ở máy chủ) trong khối chữ chọn
 * được, để AMS sao chép và làm tay — vd câu comment lẽ ra ghi lên Jira. Chỉ đọc.
 */
import { Badge } from "@/components/ui";
import { FAILED_MSG } from "@/components/approvals/FailedRunsPanel.messages";
import { fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { FAILED_RUN_LIST_MAX, type FailedRunDetail, type FailedRunHeldWrite } from "@/lib/failedRunsApi";

const HEADING = "mb-2 text-sm font-semibold text-ink";
const TEXT_BLOCK =
  "max-h-64 scrollbar-ui overflow-auto whitespace-pre-wrap break-words rounded-lg border border-line bg-card px-3 py-2 " +
  "font-mono text-xs leading-5 text-ink [overflow-wrap:anywhere]";

const asText = (value: unknown): string =>
  typeof value === "string" ? value : (JSON.stringify(value, null, 2) ?? "");

function ListCut({ cut }: { cut: boolean }) {
  return cut ? <p className="mt-1 text-xs text-muted">{t(FAILED_MSG.listCut, { max: FAILED_RUN_LIST_MAX })}</p> : null;
}

export function ReadResults({ detail }: { detail: FailedRunDetail }) {
  return (
    <section>
      <h3 className={HEADING}>{t(FAILED_MSG.readsHeading)}</h3>
      {detail.read_results.length === 0 ? (
        <p className="text-sm text-muted">{t(FAILED_MSG.readsEmpty)}</p>
      ) : (
        <ul aria-label={t(FAILED_MSG.readsListAria)} className="flex flex-col gap-1.5 text-sm">
          {detail.read_results.map((r, i) => (
            <li key={`${r.step_id}|${i}`} className="rounded-xl bg-card-2 px-3 py-2">
              <div className="flex flex-wrap items-center gap-2">
                <code>{r.step_id}</code>
                <code className="break-all text-muted">{[r.server, r.tool].filter(Boolean).join(".")}</code>
                {r.write === true && (
                  <Badge className="bg-status-warn-bg text-status-warn">{t(FAILED_MSG.readsWritten)}</Badge>
                )}
              </div>
              {r.summary && (
                <p className="mt-1 break-words font-mono text-xs text-muted [overflow-wrap:anywhere]" data-i18n="user-content">
                  {r.summary}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
      <ListCut cut={detail.read_results_cut} />
    </section>
  );
}

function Payload({ payload }: { payload: unknown }) {
  if (payload && typeof payload === "object" && !Array.isArray(payload)) {
    const entries = Object.entries(payload as Record<string, unknown>);
    return (
      <dl className="mt-2 flex flex-col gap-2">
        {entries.map(([key, value]) => (
          <div key={key}>
            <dt className="text-xs text-muted"><code data-i18n="user-content">{key}</code></dt>
            <dd className="mt-0.5"><pre className={TEXT_BLOCK} data-i18n="user-content">{asText(value)}</pre></dd>
          </div>
        ))}
      </dl>
    );
  }
  return <pre className={`mt-2 ${TEXT_BLOCK}`} data-i18n="user-content">{asText(payload)}</pre>;
}

function heldTitle(h: FailedRunHeldWrite): string {
  const step = h.step_id || "—";
  if (h.kind === "handoff") return t(FAILED_MSG.heldHandoff, { step, workflow: h.target_workflow || "—" });
  return t(FAILED_MSG.heldWrite, { step, tool: [h.server, h.tool].filter(Boolean).join(".") || "—" });
}

export function HeldWrites({ detail }: { detail: FailedRunDetail }) {
  return (
    <section>
      <h3 className={HEADING}>{t(FAILED_MSG.heldHeading)}</h3>
      {detail.held_writes.length === 0 ? (
        <p className="text-sm text-muted">{t(FAILED_MSG.heldEmpty)}</p>
      ) : (
        <>
          <p className="mb-2 text-sm text-muted">{t(FAILED_MSG.heldIntro)}</p>
          <ul aria-label={t(FAILED_MSG.heldHeading)} className="flex flex-col gap-2 text-sm">
            {detail.held_writes.map((h, i) => (
              <li key={`${h.kind}|${h.step_id}|${i}`} className="rounded-xl border border-line bg-card-2 px-3 py-2">
                <p className="break-words font-medium text-ink [overflow-wrap:anywhere]" data-i18n="user-content">
                  {heldTitle(h)}
                </p>
                <p className="text-xs text-muted">{t(FAILED_MSG.heldAt, { time: fmtDateTime(h.held_at) })}</p>
                <Payload payload={h.payload_redacted} />
                {h.payload_truncated && <p className="mt-1 text-xs text-muted">{t(FAILED_MSG.cutNote)}</p>}
              </li>
            ))}
          </ul>
        </>
      )}
      <ListCut cut={detail.held_writes_cut} />
    </section>
  );
}
