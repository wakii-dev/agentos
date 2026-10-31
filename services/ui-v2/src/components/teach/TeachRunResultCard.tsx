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
import { teachRunResultApi, type RunSummary, type RunSummaryArtifact } from "@/lib/teachRunResultApi";
import { RunSummaryNumbers } from "@/components/runs/RunSummaryNumbers";
import { teachErrorMessage } from "@/lib/teachApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "teach.run-result-card.title", defaultMessage: "Kết quả lượt chạy", description: "Tiêu đề + nhãn vùng thẻ kết quả lượt chạy trong hội thoại" },
  view: { id: "teach.run-result-card.view", defaultMessage: "Xem lượt chạy", description: "Liên kết mở trang lượt chạy" },
  loading: { id: "teach.run-result-card.loading", defaultMessage: "Đang tải tóm tắt…", description: "Spinner khi tải tóm tắt" },
  loadError: { id: "teach.run-result-card.load-error", defaultMessage: "Chưa đọc được tóm tắt lượt chạy.", description: "Lỗi đọc tóm tắt lượt chạy" },
  download: { id: "teach.run-result-card.download", defaultMessage: "Tải {name}", description: "Nút tải file kết quả; {name} = tên file" },
  downloadError: { id: "teach.run-result-card.download-error", defaultMessage: "Không lấy được link tải file — thử lại.", description: "Lỗi khi xin link tải file" },
});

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
  // Link ký sẵn của kho file (bên ngoài app) — tab mới, không phải điều hướng trong app (§3.7).
  // Tab mở NGAY trong cú bấm (còn "user activation"), link gán khi có: mở sau hai lần chờ API
  // thì trình chặn popup chặn im lặng (review UI-10). Lỗi ⇒ đóng tab, hiện lỗi.
  const download = useMutation({
    mutationFn: async ({ artifact, tab }: { artifact: RunSummaryArtifact; tab: Window | null }) => {
      try {
        const url = await teachRunResultApi.downloadUrl(artifact);
        if (tab) tab.location.href = url;
        else if (!window.open(url, "_blank", "noopener")) throw new Error("popup_blocked");
      } catch (error) {
        tab?.close();
        throw error;
      }
    },
  });
  const startDownload = (artifact: RunSummaryArtifact) => {
    const tab = window.open("about:blank", "_blank");
    if (tab) tab.opener = null;
    download.mutate({ artifact, tab });
  };
  const summary = query.data;

  return (
    <section className="w-full max-w-[85%] rounded-2xl border border-accent/30 bg-card px-4 py-3" aria-label={t(MSG.title)} data-testid="teach-run-result">
      <header className="flex items-center gap-2">
        <FileCheck2 className="h-4 w-4 text-accent" aria-hidden="true" />
        <h3 className="text-sm font-semibold text-ink">{t(MSG.title)}</h3>
        <Link to={`/runs/${encodeURIComponent(runId)}`} className="ml-auto text-xs text-accent underline">{t(MSG.view)}</Link>
      </header>
      {!summary && query.isLoading && <Spinner label={t(MSG.loading)} />}
      {!summary && query.isError && <ErrorNote message={t(MSG.loadError)} />}
      {summary && (
        <div className="mt-2 flex flex-col gap-2">
          <RunSummaryNumbers summary={summary} />
          {(summary.artifacts ?? []).length > 0 && (
            <div className="flex flex-wrap gap-2">
              {(summary.artifacts ?? []).map((artifact) => (
                <Button key={artifact.artifact_id} variant="ghost" disabled={download.isPending}
                  onClick={() => startDownload(artifact)}>
                  <Download className="h-4 w-4" aria-hidden="true" /> {t(MSG.download, { name: artifact.name })}
                </Button>
              ))}
            </div>
          )}
          {download.isError && <ErrorNote message={teachErrorMessage(download.error, t(MSG.downloadError))} />}
        </div>
      )}
    </section>
  );
}
