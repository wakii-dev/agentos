/**
 * Tab "FAQ" — xem/sửa/duyệt câu hỏi đáp (spec R-24, R-28 + kb-feedback-wave **R-6**
 * + wave-4 **R-25** / **R-32**).
 *
 * Vòng đời người duyệt thấy trên màn (R-6 / #9):
 *  `candidate` Chờ duyệt → **Duyệt** (`/restore`, chạy LẠI cổng) → `published` Đã duyệt
 *  bất kỳ → **Yêu cầu chỉnh sửa** (bắt buộc ghi chú) → `changes_requested`
 *  `changes_requested` → người soạn **Sửa** + Lưu → về `candidate` (chờ duyệt lại)
 *
 * "Duyệt" vẫn qua cổng: đáp án mất căn cứ ⇒ 422 kèm câu tiếng Việt, nên không bao
 * giờ xuất bản được nội dung không chứng minh được từ văn bản nguồn.
 *
 * Lỗi hiện theo MÃ (#10): thiếu `kb.faq.edit` ra "chưa có quyền sửa FAQ", không còn
 * bị gộp thành "không lưu được" như trước.
 *
 * **R-25 (wave-4): các nút của một hàng đến TỪ SERVER.** Mỗi hàng mang
 * `allowed_actions` do Governance tính (trạng thái vòng đời + chuỗi duyệt). Màn
 * **render đúng tập đó** và **không suy quyền từ `status`** — nên không còn cảnh
 * "bấm xong mới 422". `delete` (R-32) chỉ hiện khi server đưa vào tập này.
 */
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import {
  faqErrorMessage, faqSectionLabel, faqStatusLabel, faqStatusTone,
  kbFaqApi, type KbFaqFilters,
} from "@/lib/kbFaqApi";
import { kbApi } from "@/lib/kbApi";
import type { KbFaq } from "@/lib/kbFaqTypes";
import { fmtDateTime } from "@/lib/format";
import { Badge, Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { Linkify } from "@/components/kb/Linkify";
import { FaqEditDialog } from "@/components/kb/FaqEditDialog";
import { FaqApprovalBar } from "@/components/kb/FaqApprovalBar";
import { FaqFilters } from "@/components/kb/FaqFilters";
import { FaqDupBadge } from "@/components/kb/FaqDupBadge";
import { FaqRequestChangesDialog } from "@/components/kb/FaqRequestChangesDialog";
import { FaqRowActions } from "@/components/kb/FaqRowActions";

/** Từ vựng dự phòng khi backend chưa gửi `statuses` (bản trước R-6). */
const FALLBACK_STATUSES = [
  "candidate", "published", "rejected", "changes_requested", "retracted", "archived",
];

/**
 * Trạng thái mà một FAQ ĐỊNH phục vụ, nên thiếu embedding là điều đáng báo "chưa
 * nhúng". Chỉ là GỢI Ý HIỂN THỊ (không phải suy quyền — quyền ở `allowed_actions`):
 * tách thành hằng tập để tránh so sánh trạng thái bằng literal rải trong JSX.
 */
const SERVING_STATUSES = ["published"];

export function FaqTab() {
  const [filters, setFilters] = useState<KbFaqFilters>({});
  const [editing, setEditing] = useState<number | null | undefined>(undefined);
  const [sendingBack, setSendingBack] = useState<KbFaq | null>(null);

  const list = useQuery({
    queryKey: ["kb", "faq", "list", filters],
    queryFn: () => kbFaqApi.listFaq(filters),
  });
  const categories = useQuery({
    queryKey: ["kb", "categories"],
    queryFn: () => kbApi.listCategories(),
  });

  const rows = useMemo(() => list.data?.faq ?? [], [list.data]);
  const needsReview = rows.filter((r) => r.needs_review).length;
  const statuses = list.data?.statuses ?? FALLBACK_STATUSES;

  return (
    <div className="flex flex-col gap-4">
      {/* R-19 — hàng chờ phê duyệt theo từng bước. Tự ẩn khi tenant chưa cấu hình
          chuỗi, nên màn FAQ cũ không đổi hành vi. Dùng lại đúng hai hộp thoại của
          tab này (Sửa · Yêu cầu chỉnh sửa) thay vì dựng bề mặt thứ hai. */}
      <FaqApprovalBar
        onEdit={(id) => setEditing(id)}
        onRequestChanges={(row) => setSendingBack(row)}
      />

      <FaqFilters
        value={filters}
        onChange={setFilters}
        statuses={statuses}
        categories={(categories.data?.categories ?? []).filter((c) => c.status === "active")}
      />

      <div className="flex">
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

      {sendingBack && (
        <FaqRequestChangesDialog faq={sendingBack} onClose={() => setSendingBack(null)} />
      )}

      {list.isLoading && <Spinner label="Đang tải FAQ…" />}
      {list.isError && (
        <ErrorNote message={faqErrorMessage(list.error, "Không tải được danh sách FAQ — có thể bạn thiếu quyền kb.admin.")} />
      )}

      {!list.isLoading && !list.isError && rows.length === 0 && (
        <EmptyState
          title="Không có FAQ nào khớp"
          hint="FAQ được sinh tự động sau khi nạp văn bản và chỉ xuất bản khi qua đủ 5 điều kiện của cổng. Bạn cũng có thể thêm thủ công."
        />
      )}

      {rows.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-line" data-testid="faq-table">
          <table className="w-full min-w-[60rem] text-left text-sm">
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
                <tr
                  key={row.id}
                  className="border-t border-line-soft align-top"
                  data-testid={`faq-row-${row.id}`}
                >
                  <td className="px-4 py-3">
                    <p className="font-medium text-ink">{row.question}</p>
                    <p className="mt-1 line-clamp-2 text-xs text-muted">
                      {/* R-14: URL trong đáp án FAQ phải bấm được. */}
                      <Linkify text={row.answer} />
                    </p>
                    {(row.reject_reason || row.retract_reason) && (
                      <p className="mt-1 text-xs text-status-err">
                        {row.reject_reason || row.retract_reason}
                      </p>
                    )}
                    {/* R-11: nghi trùng với FAQ khác — cả hai vẫn trả lời, HR quyết. */}
                    <FaqDupBadge row={row} />
                    {/* R-6: ghi chú của người duyệt — người soạn phải thấy để sửa đúng chỗ. */}
                    {row.review_note && (
                      <p className="mt-1 rounded-lg bg-status-warn-bg px-2 py-1 text-xs text-status-warn">
                        Yêu cầu chỉnh sửa: <Linkify text={row.review_note} />
                      </p>
                    )}
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">
                    <p>{row.doc_code || row.document_title || "—"}</p>
                    <p>{faqSectionLabel(row.section_label, row.section_path) || "—"}</p>
                    {row.category_label && <p className="mt-1 text-ink">{row.category_label}</p>}
                  </td>
                  <td className="px-4 py-3" data-testid={`faq-status-${row.id}`}>
                    <Badge className={faqStatusTone(row.status)}>
                      {faqStatusLabel(row.status)}
                    </Badge>
                    <p className="mt-1 text-xs text-muted">
                      {row.origin === "manual" ? "sửa tay" : "tự sinh"}
                      {row.needs_review && " · cần xem lại"}
                      {!row.has_embedding && SERVING_STATUSES.includes(row.status) && " · chưa nhúng"}
                    </p>
                    {row.unhelpful_total > 0 && (
                      <p className="text-xs text-status-warn">{row.unhelpful_total} 👎</p>
                    )}
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">{fmtDateTime(row.updated_at)}</td>
                  <td className="px-4 py-3">
                    <FaqRowActions
                      row={row}
                      onEdit={(id) => setEditing(id)}
                      onRequestChanges={(r) => setSendingBack(r)}
                    />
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
