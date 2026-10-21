/**
 * Thẻ `run_result` trong hội thoại dạy việc (spec `teach-recorded-workflow-e2e` R-14 · D-12).
 *
 * Nguồn sự thật = `GET /runs/{id}/summary` (bảng `run_summaries`); thẻ đi kèm sự kiện
 * `chat_turn` chỉ là bản xem trước tới sớm (lịch sử chat khi mở lại phiên không mang thẻ —
 * khi đó mã lượt chạy lấy từ `turn_id` của lượt `run_result`).
 *
 * Luật hiển thị (fail-closed hai phía với `validate_card` ở server):
 *   • Bảng số là số TẤT ĐỊNH — luôn hiện.
 *   • Câu kể CHỈ hiện khi `narrative_status === "verified"`; bị giữ ⇒ nói rõ, chỉ hiện bảng số.
 *   • Tải file: xin link ký sẵn ngắn hạn qua API có kiểm chủ — không có URL công khai.
 */
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Download, FileCheck2 } from "lucide-react";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import {
  countLabel, teachRunResultApi, verifiedNarrative, type RunSummary,
} from "@/lib/teachRunResultApi";
import { teachErrorMessage } from "@/lib/teachApi";

/** Thẻ đi kèm sự kiện có đúng hình `run_result` không (chỉ dùng làm bản xem trước). */
function previewFromCard(card: Record<string, unknown> | null | undefined, runId: string): RunSummary | undefined {
  if (!card || card.card !== "run_result" || card.run_id !== runId) return undefined;
  const numbers = card.numbers as RunSummary["numbers"] | undefined;
  if (!numbers || typeof numbers.counts !== "object") return undefined;
  const status = card.narrative_status;
  return {
    run_id: runId,
    numbers,
    narrative: typeof card.narrative === "string" ? card.narrative : null,
    narrative_status: status === "verified" || status === "held" ? status : "none",
    artifacts: Array.isArray(card.artifacts) ? (card.artifacts as RunSummary["artifacts"]) : [],
  };
}

export function TeachRunResultCard({
  runId, card,
}: { runId: string; card?: Record<string, unknown> | null }) {
  const query = useQuery({
    queryKey: ["run-summary", runId],
    queryFn: () => teachRunResultApi.summary(runId),
    placeholderData: previewFromCard(card, runId),
  });
  const download = useMutation({
    mutationFn: (artifact: { name: string; object_key: string }) => teachRunResultApi.downloadUrl(runId, artifact),
    // Link ký sẵn của kho file (bên ngoài app) — mở tab mới, không phải điều hướng trong app (§3.7).
    onSuccess: (url) => { window.open(url, "_blank", "noopener"); },
  });
  const summary = query.data;
  const narrative = summary ? verifiedNarrative(summary) : null;

  return (
    <section className="w-full max-w-[85%] rounded-2xl border border-accent/30 bg-card px-4 py-3" aria-label="Kết quả lượt chạy" data-testid="teach-run-result">
      <header className="flex items-center gap-2">
        <FileCheck2 className="h-4 w-4 text-accent" aria-hidden="true" />
        <h3 className="text-sm font-semibold text-ink">Kết quả lượt chạy</h3>
        <Link to={`/runs/${encodeURIComponent(runId)}`} className="ml-auto text-xs text-accent underline">Xem lượt chạy</Link>
      </header>
      {!summary && query.isLoading && <Spinner label="Đang tải tóm tắt…" />}
      {!summary && query.isError && <ErrorNote message="Chưa đọc được tóm tắt lượt chạy." />}
      {summary && (
        <div className="mt-2 flex flex-col gap-2">
          <table className="text-sm">
            <caption className="sr-only">Số liệu tính tất định từ kết quả lượt chạy</caption>
            <tbody>
              {Object.entries(summary.numbers.counts).map(([key, value]) => (
                <tr key={key} className="border-t border-line-soft first:border-t-0">
                  <th scope="row" className="py-1 pr-4 text-left font-normal text-muted">{countLabel(key)}</th>
                  <td className="py-1 text-right font-mono text-ink">{value.toLocaleString("vi-VN")}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {(summary.numbers.rules ?? []).length > 0 && (
            <ul className="text-xs text-muted" aria-label="Tác động từng quy tắc">
              {(summary.numbers.rules ?? []).map((rule) => (
                <li key={rule.rule_id}>{rule.label}: {rule.rows_before.toLocaleString("vi-VN")} → {rule.rows_after.toLocaleString("vi-VN")} dòng</li>
              ))}
            </ul>
          )}
          {narrative && <p className="whitespace-pre-wrap text-sm leading-6 text-ink">{narrative}</p>}
          {summary.narrative_status === "held" && (
            <p className="text-xs text-muted">Phần tóm tắt bằng lời đã bị giữ lại vì chưa khớp số đã tính — chỉ hiện bảng số.</p>
          )}
          {(summary.artifacts ?? []).length > 0 && (
            <div className="flex flex-wrap gap-2">
              {(summary.artifacts ?? []).map((artifact) => (
                <Button key={artifact.object_key} variant="ghost" disabled={download.isPending}
                  onClick={() => download.mutate(artifact)}>
                  <Download className="h-4 w-4" aria-hidden="true" /> Tải {artifact.name}
                </Button>
              ))}
            </div>
          )}
          {download.isError && <ErrorNote message={teachErrorMessage(download.error, "Không lấy được link tải file — thử lại.")} />}
        </div>
      )}
    </section>
  );
}
