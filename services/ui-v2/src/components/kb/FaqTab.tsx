/**
 * Tab "FAQ" — xem/sửa/thêm/gỡ FAQ do cổng tự sinh (spec R-24, R-28 · T-21).
 *
 * Không có hàng chờ duyệt (B 2026-10-07), nên danh sách này hiện CẢ nội dung cổng đã
 * từ chối và nội dung đã gỡ — đó là cách duy nhất quản trị KB thấy cổng đang làm gì.
 * Quyền sửa là `kb.faq.edit` (mặc định bằng `kb.admin`); backend vẫn là nơi chốt.
 */
import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { faqErrorMessage, faqStatusLabel, kbFaqApi } from "@/lib/kbFaqApi";
import type { KbFaq } from "@/lib/kbFaqTypes";
import { fmtDateTime } from "@/lib/format";
import { Badge, Button, EmptyState, ErrorNote, Spinner, TextInput } from "@/components/ui";
import { FaqEditDialog } from "@/components/kb/FaqEditDialog";

const STATUS_FILTERS = [
  { id: "", label: "Tất cả" },
  { id: "published", label: "Đang xuất bản" },
  { id: "rejected", label: "Cổng từ chối" },
  { id: "retracted", label: "Đã gỡ" },
] as const;

const STATUS_TONE: Record<string, string> = {
  published: "bg-status-ok-bg text-status-ok",
  rejected: "bg-status-err-bg text-status-err",
  retracted: "bg-status-warn-bg text-status-warn",
  candidate: "bg-card-2 text-muted",
  archived: "bg-card-2 text-muted",
};

function FaqRowActions({ row, onEdit }: { row: KbFaq; onEdit: (id: number) => void }) {
  const qc = useQueryClient();
  const [error, setError] = useState("");

  const FALLBACKS: Record<string, string> = {
    retract: "Không gỡ được FAQ.",
    // Khôi phục CHẠY LẠI cổng, nên 422 ở đây là lý do thật (nguồn hết hiệu lực,
    // đáp án không còn khớp nguồn, hoặc đang mâu thuẫn) — phải hiện nguyên văn.
    restore: "Không khôi phục được FAQ.",
    acknowledge: "Không xác nhận được FAQ.",
  };

  const act = useMutation({
    mutationFn: (kind: "retract" | "restore" | "acknowledge") => {
      if (kind === "retract") return kbFaqApi.retractFaq(row.id);
      if (kind === "restore") return kbFaqApi.restoreFaq(row.id);
      return kbFaqApi.acknowledgeFaq(row.id);
    },
    onMutate: () => setError(""),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["kb", "faq"] });
      qc.invalidateQueries({ queryKey: ["kb", "gate-log"] });
    },
    onError: (err, kind) => setError(faqErrorMessage(err, FALLBACKS[kind])),
  });

  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap gap-1">
        <Button variant="ghost" className="px-2 py-1 text-xs" onClick={() => onEdit(row.id)}>
          Sửa
        </Button>
        {row.status === "published" && (
          <Button
            variant="ghost"
            className="px-2 py-1 text-xs"
            disabled={act.isPending}
            onClick={() => act.mutate("retract")}
          >
            Gỡ
          </Button>
        )}
        {(row.status === "retracted" || row.status === "rejected") && (
          <Button
            variant="ghost"
            className="px-2 py-1 text-xs"
            disabled={act.isPending}
            onClick={() => act.mutate("restore")}
          >
            Khôi phục
          </Button>
        )}
        {row.needs_review && (
          <Button
            variant="ghost"
            className="px-2 py-1 text-xs"
            disabled={act.isPending}
            onClick={() => act.mutate("acknowledge")}
          >
            Xác nhận vẫn đúng
          </Button>
        )}
      </div>
      {error && <p className="max-w-xs text-xs text-status-err">{error}</p>}
    </div>
  );
}

export function FaqTab() {
  const [status, setStatus] = useState<string>("");
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<number | null | undefined>(undefined);

  const list = useQuery({
    queryKey: ["kb", "faq", "list", status, search],
    queryFn: () => kbFaqApi.listFaq({ status: status || undefined, q: search || undefined }),
  });

  const rows = useMemo(() => list.data?.faq ?? [], [list.data]);
  const needsReview = rows.filter((r) => r.needs_review).length;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <div role="tablist" aria-label="Lọc theo trạng thái" className="flex gap-1">
          {STATUS_FILTERS.map((f) => (
            <button
              key={f.id || "all"}
              type="button"
              role="tab"
              aria-selected={status === f.id}
              onClick={() => setStatus(f.id)}
              className={
                "rounded-xl px-3 py-1.5 text-xs font-semibold transition focus:outline-none " +
                "focus-visible:ring-2 focus-visible:ring-accent " +
                (status === f.id ? "bg-gradient-ai text-on-ai" : "bg-card text-muted hover:text-ink")
              }
            >
              {f.label}
            </button>
          ))}
        </div>
        <TextInput
          aria-label="Tìm trong câu hỏi hoặc đáp án"
          placeholder="Tìm câu hỏi / đáp án…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="min-w-52"
        />
        <Button className="ml-auto" onClick={() => setEditing(null)}>
          <Plus className="h-4 w-4" aria-hidden="true" /> Thêm FAQ
        </Button>
      </div>

      {needsReview > 0 && (
        <ErrorNote
          message={`${needsReview} FAQ sửa tay đang chờ xem lại vì mục văn bản nguồn đã thay đổi — các FAQ này tạm không được dùng để trả lời nhanh.`}
        />
      )}

      {editing !== undefined && (
        <FaqEditDialog faqId={editing} onClose={() => setEditing(undefined)} />
      )}

      {list.isLoading && <Spinner label="Đang tải FAQ…" />}
      {list.isError && (
        <ErrorNote message="Không tải được danh sách FAQ — có thể bạn thiếu quyền kb.admin." />
      )}

      {!list.isLoading && !list.isError && rows.length === 0 && (
        <EmptyState
          title="Chưa có FAQ nào"
          hint="FAQ được sinh tự động sau khi nạp văn bản và chỉ xuất bản khi qua đủ 5 điều kiện của cổng. Bạn cũng có thể thêm thủ công."
        />
      )}

      {rows.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-line">
          <table className="w-full min-w-[56rem] text-left text-sm">
            <caption className="sr-only">Danh sách FAQ của kho văn bản</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                <th scope="col" className="px-4 py-3">Câu hỏi / đáp án</th>
                <th scope="col" className="px-4 py-3">Nguồn</th>
                <th scope="col" className="px-4 py-3">Trạng thái</th>
                <th scope="col" className="px-4 py-3">Cập nhật</th>
                <th scope="col" className="px-4 py-3">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} className="border-t border-line-soft align-top">
                  <td className="px-4 py-3">
                    <p className="font-medium text-ink">{row.question}</p>
                    <p className="mt-1 line-clamp-2 text-xs text-muted">{row.answer}</p>
                    {(row.reject_reason || row.retract_reason) && (
                      <p className="mt-1 text-xs text-status-err">
                        {row.reject_reason || row.retract_reason}
                      </p>
                    )}
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">
                    <p>{row.doc_code || row.document_title || "—"}</p>
                    <p>{row.section_path || "—"}</p>
                  </td>
                  <td className="px-4 py-3">
                    <Badge className={STATUS_TONE[row.status] ?? "bg-card-2 text-muted"}>
                      {faqStatusLabel(row.status)}
                    </Badge>
                    <p className="mt-1 text-xs text-muted">
                      {row.origin === "manual" ? "sửa tay" : "tự sinh"}
                      {row.needs_review && " · cần xem lại"}
                      {!row.has_embedding && row.status === "published" && " · chưa nhúng"}
                    </p>
                    {row.unhelpful_total > 0 && (
                      <p className="text-xs text-status-warn">{row.unhelpful_total} 👎</p>
                    )}
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">{fmtDateTime(row.updated_at)}</td>
                  <td className="px-4 py-3">
                    <FaqRowActions row={row} onEdit={(id) => setEditing(id)} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
