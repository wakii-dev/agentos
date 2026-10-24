/**
 * Nạp "file kết quả mong đợi" cho luồng dựng từ dữ liệu (show-me, spec
 * portal-v2-setup-from-data R-8).
 *
 * Bước 3 (`describe-columns` → `build-from-columns`) đọc file kết quả ở slot
 * `expected` (`sampleSlotSelection`, `_v2_setup_derive`). Khung kéo thả của trang Dạy
 * việc nạp mỗi file theo TÊN file, nên trước đây không có đường nào trên Portal để
 * đánh dấu một file là kết quả mong đợi ⇒ bước 3 luôn báo thiếu file kết quả.
 *
 * Dùng lại đúng cổng nạp file mẫu của trang Dạy việc (`teachApi.uploadSample`: lưu
 * + đọc cột), chỉ khác slot. Nạp xong làm mới query `["intake", sessionId]` để bước 2
 * và bước 3 cùng thấy file mới (một nguồn sự thật: `sample_columns` phía server).
 */
import { useRef } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { ErrorNote, Spinner } from "@/components/ui";
import { teachApi } from "@/lib/teachApi";

/** Slot server đọc làm kết quả mong đợi — khớp `sampleSlotSelection` + `_v2_setup_derive`. */
export const EXPECTED_SLOT = "expected";
const ACCEPT = ".xlsx,.xls,.csv,.tsv";

/** Cờ `intake.from_example` mà bản nháp v2 trả về (`v2_get_draft`) — mở luồng dựng từ dữ liệu.
 *  Đọc ở đây (module của tính năng) thay vì mở rộng `TeachDraft` dùng chung. */
export function showMeEnabled(draft: { intake_from_example_enabled?: boolean } | null | undefined): boolean {
  return Boolean(draft?.intake_from_example_enabled);
}

export function ExpectedResultUpload({ sessionId, hasFile }: { sessionId: string; hasFile: boolean }) {
  const queryClient = useQueryClient();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const upload = useMutation({
    mutationFn: (file: File) => teachApi.uploadSample(sessionId, file, EXPECTED_SLOT),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["intake", sessionId] }),
  });

  return (
    <div className="mb-4">
      <button
        type="button"
        onClick={() => inputRef.current?.click()}
        disabled={upload.isPending}
        className="inline-flex items-center gap-2 rounded-xl border border-line bg-card px-3 py-1.5 text-xs font-semibold text-ink transition hover:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-60"
      >
        <Upload className="h-4 w-4" aria-hidden="true" />
        {hasFile ? "Nạp lại file kết quả mong đợi" : "Nạp file kết quả mong đợi"}
      </button>
      <p className="mt-1 text-xs text-muted">
        File báo cáo bạn muốn quy trình tạo ra trên chính dữ liệu mẫu ở trên. Hệ thống suy cách tính từng cột rồi đối chiếu với file này.
      </p>
      <label htmlFor="wizard-expected-file" className="sr-only">Chọn file kết quả mong đợi</label>
      <input
        id="wizard-expected-file"
        ref={inputRef}
        type="file"
        accept={ACCEPT}
        className="sr-only"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) upload.mutate(file);
          event.target.value = "";
        }}
      />
      {upload.isPending && <div className="mt-2"><Spinner label="Đang đọc file kết quả…" /></div>}
      {upload.isError && (
        <div className="mt-2"><ErrorNote message="Không đọc được file kết quả. Kiểm tra định dạng rồi thử lại." /></div>
      )}
    </div>
  );
}
