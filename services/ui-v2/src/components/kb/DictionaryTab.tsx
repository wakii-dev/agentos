/**
 * Tab "Từ điển" — viết tắt + đồng nghĩa của nhân viên (spec kb-feedback-wave **R-8**, #2;
 * kb-quality-wave-2 **R-18** nhập hàng loạt · **R-27** đề xuất đồng nghĩa từ kho;
 * kb-harness-wave-4 **R-24** ô tìm + chọn policy nhập · **R-23** hiện NHÓM đồng nghĩa).
 *
 * Hai `kind` là HAI HÀNH VI khác nhau ở retrieval, không phải nhãn trang trí:
 *  - **Viết tắt** THAY từ trong câu hỏi ("ksk" → "khám sức khoẻ");
 *  - **Đồng nghĩa** THÊM cách gọi khác vào lúc tìm, giữ nguyên chữ nhân viên gõ.
 * Vì chọn sai kind làm câu hỏi bị viết lại sai, mô tả đi kèm ngay ô chọn
 * (`SHORTHAND_KINDS.hint`).
 *
 * **R-23** — đồng nghĩa là NHÓM VÔ HƯỚNG, không phải cặp có hướng: khi đang xem
 * `kind='synonym'`, các dòng được gom thành thành phần liên thông của cạnh
 * `(term, expansion)` (`groupSynonyms`) và hiện mỗi nhóm MỘT lần (`SynonymGroupList`),
 * thay vì hai dòng ngược chiều cho một cặp.
 *
 * **R-24** — ô tìm (hôm nay 0 `<input>`): gõ để lọc theo TỪ hoặc NGHĨA, debounce
 * rồi mới gọi backend `?q=`. Và khi nhập hàng loạt, admin chọn POLICY (giữ nghĩa
 * đang dùng — mặc định — hay ghi đè) ngay cạnh nút, trước khi mở hộp xem trước;
 * hộp xem trước đếm số dòng sẽ bị bỏ qua theo chính policy đó.
 *
 * Ba cách một mục vào từ điển, và CHỈ cách đầu là tự động có hiệu lực:
 *  1. **Thêm tay / nhập hàng loạt từ tệp** (R-18) — admin tải chính danh sách của
 *     mình lên nên đó đã là hành vi duyệt ⇒ ghi `active`. Xem trước trước khi ghi
 *     (`DictionaryImportDialog`).
 *  2. **Tìm từ mới** — quét câu hỏi KHÔNG trả lời được, ghi từ lạ thành `Đề xuất`
 *     với nghĩa RỖNG (đoán "ksk" là gì là việc của con người).
 *  3. **Gợi ý đồng nghĩa từ kho** (R-27) — LLM đọc văn bản đã nạp và đề xuất cặp
 *     đồng nghĩa; cổng deterministic ở backend loại cặp không có gốc trong văn bản.
 * Cả (2) và (3) đều ghi `proposed` ⇒ **không bao giờ** tự vào từ điển đang dùng;
 * người duyệt/sửa/bỏ bằng `ShorthandRowActions` (PATCH `/kb/shorthand/{id}` — đúng
 * endpoint đã có, không có cửa accept/reject riêng cho đề xuất đồng nghĩa).
 *
 * File này là ORCHESTRATOR: giữ state + query + mutation + bố cục, còn trình bày
 * giao cho `DictionaryToolbar` / `SynonymGroupList` / `DictionaryFlatTable` (ngân
 * sách 300 LOC — rules.md §6.2). Form thêm ở `ShorthandForm`, thao tác từng dòng ở
 * `ShorthandRowActions`.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import {
  DEFAULT_IMPORT_CONFLICT, groupSynonyms, kbShorthandApi, shorthandImportConflictHint,
} from "@/lib/kbShorthandApi";
import type { KbShorthandImportConflict } from "@/lib/kbShorthandApi";
import type { KbShorthandKind, KbShorthandStatus, KbSynonymMineResult } from "@/lib/kbShorthandTypes";
import { useDebouncedValue } from "@/lib/kbDebounce";
import { EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { DictionaryImportDialog } from "@/components/kb/DictionaryImportDialog";
import { DictionaryToolbar } from "@/components/kb/DictionaryToolbar";
import { SynonymGroupList } from "@/components/kb/SynonymGroupList";
import { DictionaryFlatTable } from "@/components/kb/DictionaryFlatTable";
import { ShorthandForm } from "@/components/kb/ShorthandForm";

/**
 * Kết quả R-27 nói ra ĐỦ BA chuyện, vì chúng khác nhau: model không gọi được ·
 * model có trả lời nhưng cặp đã có quyết định của người · thực sự không có cặp mới.
 * Gộp cả ba thành "không có đề xuất" là nói sai (handoff stage-2-2H §2.3).
 */
function synonymMineNote(r: KbSynonymMineResult): string {
  const docs = r.scanned.documents.length;
  const queue = `Đề xuất chỉ vào từ điển khi anh chị bấm Duyệt.`;
  if (!r.llm.available) {
    return `Chưa gọi được Tím${r.llm.reason ? `: ${r.llm.reason}` : ""}. `
      + `Hàng chờ vẫn có ${r.sample.length} cặp mẫu để anh chị duyệt. ${queue}`;
  }
  const skipped = r.skipped.length > 0
    ? ` Bỏ qua ${r.skipped.length} cặp anh chị đã quyết trước đó (${r.skipped.map((s) => `${s.term} ↔ ${s.expansion}`).join(", ")}).`
    : "";
  const found = r.proposed.length > 0
    ? `thêm ${r.proposed.length} cặp vào hàng Đề xuất`
    : "không có cặp mới nào";
  return `Đã đọc ${r.scanned.chunks} đoạn trong ${docs} văn bản — ${found}.${skipped} ${queue}`;
}

export function DictionaryTab() {
  const qc = useQueryClient();
  const [kind, setKind] = useState<"" | KbShorthandKind>("");
  const [status, setStatus] = useState<"" | KbShorthandStatus>("");
  const [query, setQuery] = useState("");
  const q = useDebouncedValue(query).trim();
  const [mineNote, setMineNote] = useState("");
  const [mineError, setMineError] = useState("");
  const [importOpen, setImportOpen] = useState(false);
  // R-24: policy conflict là lựa chọn của LẦN import, mặc định "giữ nghĩa đang dùng".
  const [importConflict, setImportConflict] = useState<KbShorthandImportConflict>(DEFAULT_IMPORT_CONFLICT);

  const refresh = () => qc.invalidateQueries({ queryKey: ["kb", "shorthand"] });

  const list = useQuery({
    queryKey: ["kb", "shorthand", kind, status, q],
    queryFn: () => kbShorthandApi.listShorthand({
      kind: kind || undefined, status: status || undefined, q: q || undefined,
    }),
  });

  const mine = useMutation({
    mutationFn: () => kbShorthandApi.mineShorthand(),
    onMutate: () => {
      setMineError("");
      setMineNote("");
    },
    onSuccess: (r) => {
      // Nói rõ cả hai kết quả: "không có từ mới" là kết quả bình thường (từ đã biết
      // hoặc đã bỏ bị loại ra), không phải lỗi.
      setMineNote(
        r.proposed.length > 0
          ? `Đã quét ${r.scanned} câu hỏi chưa trả lời được và thêm ${r.proposed.length} từ vào hàng Đề xuất: ${r.proposed.map((p) => p.term).join(", ")}.`
          : `Đã quét ${r.scanned} câu hỏi chưa trả lời được — không có từ mới nào (những từ đã biết hoặc đã bỏ không được đề xuất lại).`,
      );
      refresh();
    },
    onError: (err) => setMineError(faqErrorMessage(err, "Không tìm được từ mới — vui lòng thử lại.")),
  });

  /**
   * R-27 — đề xuất đồng nghĩa từ kho văn bản. Sau khi chạy, chuyển bộ lọc sang
   * đúng hàng chờ (`đồng nghĩa` + `Đề xuất`) để danh sách bên dưới CHÍNH LÀ màn
   * duyệt: không dựng bề mặt duyệt thứ hai cho cùng việc (rules.md §13.1).
   */
  const mineSynonyms = useMutation({
    mutationFn: () => kbShorthandApi.mineSynonyms(),
    onMutate: () => {
      setMineError("");
      setMineNote("");
    },
    onSuccess: (r) => {
      setMineNote(synonymMineNote(r));
      setKind("synonym");
      setStatus("proposed");
      refresh();
    },
    onError: (err) =>
      setMineError(faqErrorMessage(err, "Không lấy được đề xuất đồng nghĩa — vui lòng thử lại.")),
  });

  const rows = list.data?.shorthand ?? [];
  // R-23: chỉ gom thành nhóm khi đang xem riêng "đồng nghĩa" — ở chế độ "cả hai
  // loại" bảng phẳng mới hiện được cả viết tắt; gom nhóm lúc đó sẽ ẩn mất chúng.
  const asGroups = kind === "synonym";
  const groups = asGroups ? groupSynonyms(rows) : [];

  return (
    <div className="flex flex-col gap-5">
      <ShorthandForm onDone={refresh} />

      <DictionaryToolbar
        query={query}
        onQueryChange={setQuery}
        kind={kind}
        onKindChange={setKind}
        status={status}
        onStatusChange={setStatus}
        importConflict={importConflict}
        onImportConflictChange={setImportConflict}
        onOpenImport={() => setImportOpen(true)}
        onMineSynonyms={() => mineSynonyms.mutate()}
        mineSynonymsPending={mineSynonyms.isPending}
        onMine={() => mine.mutate()}
        minePending={mine.isPending}
      />

      <p id="kb-sh-import-conflict-hint" className="text-xs text-muted">
        {shorthandImportConflictHint(importConflict)}
      </p>

      {mineNote && (
        <p className="rounded-xl bg-status-info-bg px-4 py-3 text-sm text-status-info" role="status">
          {mineNote}
        </p>
      )}
      {mineError && <ErrorNote message={mineError} />}

      {list.isLoading && <Spinner label="Đang tải từ điển…" />}
      {list.isError && (
        <ErrorNote message={faqErrorMessage(list.error, "Không tải được từ điển — có thể bạn thiếu quyền kb.admin.")} />
      )}
      {!list.isLoading && !list.isError && rows.length === 0 && (
        <EmptyState
          title={q ? "Không tìm thấy mục nào" : "Chưa có mục nào"}
          hint={q
            ? `Không có từ hay nghĩa nào khớp “${q}”. Thử từ khoá ngắn hơn hoặc xoá ô tìm.`
            : "Thêm cách gọi của nhân viên để Tím hiểu đúng câu hỏi, hoặc bấm “Tìm từ mới” để lấy đề xuất từ các câu chưa trả lời được."}
        />
      )}

      {/* R-23 — chế độ "đồng nghĩa": hiện NHÓM, mỗi nhóm một thẻ với mọi thành viên. */}
      {asGroups && groups.length > 0 && <SynonymGroupList groups={groups} />}

      {/* Bảng phẳng cho chế độ "cả hai loại"/"viết tắt" (nhóm không áp dụng cho viết tắt). */}
      {!asGroups && rows.length > 0 && <DictionaryFlatTable rows={rows} />}

      {importOpen && (
        <DictionaryImportDialog conflict={importConflict} onClose={() => setImportOpen(false)} />
      )}
    </div>
  );
}
