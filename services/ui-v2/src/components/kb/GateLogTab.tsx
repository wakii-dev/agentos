/**
 * Tab "Nhật ký cổng" — mọi quyết định tự động của cổng xuất bản + mâu thuẫn đang mở
 * (spec R-24, R-25, R-27 · T-17, T-20).
 *
 * Vì KHÔNG có người duyệt từng FAQ (B 2026-10-07), đây là bề mặt giám sát duy nhất:
 * cổng xuất bản/từ chối/gỡ cái gì, vì lý do gì, phiên bản cổng nào. Mâu thuẫn hiện
 * ngay bên dưới vì đó là việc cần người xử lý — hệ thống cố tình KHÔNG tự chọn bên
 * nào (không có quy tắc ưu tiên ngầm, ADR-0054).
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  conflictKindLabel, faqErrorMessage, gateDecisionLabel, gateReasonLabel, kbFaqApi,
} from "@/lib/kbFaqApi";
import { fmtDateTime } from "@/lib/format";
import { Badge, Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";

const DECISION_TONE: Record<string, string> = {
  published: "bg-status-ok-bg text-status-ok",
  rejected: "bg-status-err-bg text-status-err",
  retracted: "bg-status-warn-bg text-status-warn",
  restored: "bg-status-ok-bg text-status-ok",
  superseded: "bg-card-2 text-muted",
  // R-22 — vòng đời văn bản: thông tin (info), không phải cổng duyệt/từ chối.
  created: "bg-status-info-bg text-status-info",
  reingested: "bg-status-info-bg text-status-info",
  recategorized: "bg-status-info-bg text-status-info",
};

/**
 * `kb_gate_log.subject_kind` → tiếng Việt. Bảng TRA thay cho ternary nhị phân
 * `fact ? … : FAQ`: nhật ký nay ghi cả vòng đời VĂN BẢN (R-22,
 * `subject_kind='document'`), nên một ternary hai nhánh sẽ dán nhãn "FAQ" cho mọi
 * dòng văn bản. Một loại lạ hiện nguyên trạng, không bịa nhãn.
 */
const SUBJECT_KIND_LABELS: Record<string, string> = {
  faq: "FAQ",
  fact: "Dữ kiện",
  document: "Văn bản",
};

const subjectKindLabel = (v: string): string => SUBJECT_KIND_LABELS[v] ?? v;

/**
 * R-22 — nhãn cho verdict/reason_code của NHẬT KÝ VÒNG ĐỜI VĂN BẢN. Từ vựng này
 * sống ở migration `kb_governance_wave4` + `doc_lifecycle_journal` (BE), nhưng nhãn
 * tiếng Việt thuộc bề mặt này (tab Nhật ký cổng), nên để MỘT chỗ ở đây rồi fall
 * back về nhãn FAQ dùng chung (`gateDecisionLabel`/`gateReasonLabel`) cho năm
 * verdict văn bản tái dùng tên của FAQ. Một bảng tra, không ternary.
 */
const DOC_DECISION_LABELS: Record<string, string> = {
  created: "Tạo mới",
  reingested: "Nạp lại",
  recategorized: "Đổi danh mục",
};

const DOC_REASON_LABELS: Record<string, string> = {
  document_created: "Văn bản được tạo",
  document_reingested: "Nạp lại nội dung văn bản",
  document_recategorized: "Đổi danh mục văn bản",
  document_archived: "Gỡ văn bản",
  document_restored: "Khôi phục văn bản",
  document_superseded: "Văn bản bị thay thế",
  document_ocr_approved: "Duyệt bản OCR",
  document_ocr_rejected: "Từ chối bản OCR",
};

const decisionLabel = (v: string): string => DOC_DECISION_LABELS[v] ?? gateDecisionLabel(v);
const reasonLabel = (v: string): string => DOC_REASON_LABELS[v] ?? gateReasonLabel(v);

const DECISION_FILTERS = [
  { id: "", label: "Tất cả" },
  { id: "published", label: "Xuất bản" },
  { id: "rejected", label: "Từ chối" },
  { id: "retracted", label: "Gỡ" },
] as const;

function ConflictsPanel() {
  const qc = useQueryClient();
  const [error, setError] = useState("");
  const conflicts = useQuery({
    queryKey: ["kb", "conflicts"],
    queryFn: () => kbFaqApi.listConflicts(),
  });

  const resolve = useMutation({
    mutationFn: (id: number) => kbFaqApi.resolveConflict(id),
    onMutate: () => setError(""),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["kb", "conflicts"] }),
    onError: (err) => setError(faqErrorMessage(err, "Không đánh dấu được mâu thuẫn.")),
  });

  if (conflicts.isLoading) return <Spinner label="Đang tải mâu thuẫn…" />;
  if (conflicts.isError) return <ErrorNote message="Không tải được danh sách mâu thuẫn." />;

  const rows = conflicts.data ?? [];
  if (rows.length === 0) {
    return (
      <EmptyState
        title="Không có mâu thuẫn nào đang mở"
        hint="Mâu thuẫn xuất hiện khi hai nguồn đang hiệu lực nói khác nhau cùng một phạm vi, hoặc khi hai bản văn bản không xếp được thứ tự theo ngày ghi trong văn bản."
      />
    );
  }

  return (
    <div className="flex flex-col gap-2">
      {error && <ErrorNote message={error} />}
      <div className="overflow-x-auto rounded-2xl border border-line">
        <table className="w-full min-w-[48rem] text-left text-sm">
          <caption className="sr-only">Mâu thuẫn nội dung đang mở</caption>
          <thead className="bg-card-2 text-xs uppercase text-muted">
            <tr>
              <th scope="col" className="px-4 py-3">Loại</th>
              <th scope="col" className="px-4 py-3">Đối tượng</th>
              <th scope="col" className="px-4 py-3">Chi tiết</th>
              <th scope="col" className="px-4 py-3">Phạm vi</th>
              <th scope="col" className="px-4 py-3">Thời điểm</th>
              <th scope="col" className="px-4 py-3">Thao tác</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id} className="border-t border-line-soft align-top">
                <td className="px-4 py-3 text-xs text-ink">{conflictKindLabel(row.kind)}</td>
                <td className="px-4 py-3 text-xs text-muted">
                  <p>{row.subject_a}</p>
                  <p>{row.subject_b}</p>
                </td>
                <td className="px-4 py-3 text-xs text-ink">{row.detail || row.attribute}</td>
                <td className="px-4 py-3 text-xs text-muted">{row.scope_label || "—"}</td>
                <td className="px-4 py-3 text-xs text-muted">{fmtDateTime(row.created_at)}</td>
                <td className="px-4 py-3">
                  <Button
                    variant="ghost"
                    className="px-2 py-1 text-xs"
                    disabled={resolve.isPending}
                    onClick={() => resolve.mutate(row.id)}
                  >
                    Đã xử lý
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-muted">
        Đánh dấu "đã xử lý" chỉ đóng việc theo dõi — nội dung chỉ trở lại câu trả lời
        nhanh khi văn bản nguồn được sửa và chạy lại qua cổng.
      </p>
    </div>
  );
}

export function GateLogTab() {
  const [decision, setDecision] = useState<string>("");
  const log = useQuery({
    queryKey: ["kb", "gate-log", decision],
    queryFn: () => kbFaqApi.listGateLog({ decision: decision || undefined }),
  });

  return (
    <div className="flex flex-col gap-5">
      <section className="flex flex-col gap-3">
        <div role="tablist" aria-label="Lọc theo quyết định" className="flex gap-1">
          {DECISION_FILTERS.map((f) => (
            <button
              key={f.id || "all"}
              type="button"
              role="tab"
              aria-selected={decision === f.id}
              onClick={() => setDecision(f.id)}
              className={
                "rounded-xl px-3 py-1.5 text-xs font-semibold transition focus:outline-none " +
                "focus-visible:ring-2 focus-visible:ring-accent " +
                (decision === f.id ? "bg-gradient-ai text-on-ai" : "bg-card text-muted hover:text-ink")
              }
            >
              {f.label}
            </button>
          ))}
        </div>

        {log.isLoading && <Spinner label="Đang tải nhật ký cổng…" />}
        {log.isError && (
          <ErrorNote message="Không tải được nhật ký cổng — có thể bạn thiếu quyền kb.admin." />
        )}
        {!log.isLoading && !log.isError && (log.data ?? []).length === 0 && (
          <EmptyState
            title="Chưa có quyết định nào"
            hint="Nhật ký ghi lại mọi lần cổng xuất bản, từ chối, gỡ hoặc khôi phục một FAQ/dữ kiện."
          />
        )}
        {(log.data ?? []).length > 0 && (
          <div className="overflow-x-auto rounded-2xl border border-line">
            <table className="w-full min-w-[52rem] text-left text-sm">
              <caption className="sr-only">Nhật ký cổng xuất bản</caption>
              <thead className="bg-card-2 text-xs uppercase text-muted">
                <tr>
                  <th scope="col" className="px-4 py-3">Quyết định</th>
                  <th scope="col" className="px-4 py-3">Đối tượng</th>
                  <th scope="col" className="px-4 py-3">Lý do</th>
                  <th scope="col" className="px-4 py-3">Cổng / người</th>
                  <th scope="col" className="px-4 py-3">Thời điểm</th>
                </tr>
              </thead>
              <tbody>
                {(log.data ?? []).map((row) => (
                  <tr key={row.id} className="border-t border-line-soft align-top">
                    <td className="px-4 py-3">
                      <Badge className={DECISION_TONE[row.decision] ?? "bg-card-2 text-muted"}>
                        {decisionLabel(row.decision)}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">
                      <p>
                        {subjectKindLabel(row.subject_kind)}
                        {row.subject_id != null && ` #${row.subject_id}`}
                      </p>
                      <p>{row.section_path || (row.document_id ? `văn bản #${row.document_id}` : "—")}</p>
                    </td>
                    <td className="px-4 py-3 text-xs text-ink">
                      <p>{reasonLabel(row.reason_code)}</p>
                      {row.detail && <p className="text-muted">{row.detail}</p>}
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">
                      {row.gate_version ? `cổng ${row.gate_version}` : "—"}
                      {row.actor && ` · ${row.actor}`}
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">{fmtDateTime(row.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="flex flex-col gap-3">
        <h3 className="text-sm font-semibold text-ink">Mâu thuẫn cần xử lý</h3>
        <ConflictsPanel />
      </section>
    </div>
  );
}
