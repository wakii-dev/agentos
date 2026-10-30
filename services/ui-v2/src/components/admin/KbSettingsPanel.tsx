/**
 * Panel "Kho văn bản" trên `/admin/settings` (spec kb-v2-port T-16 / R-23).
 *
 * Các tham số vận hành của kho văn bản (nạp tài liệu, OCR bản scan, xếp hạng lại,
 * kiểm điều kiện câu trả lời) lưu ở DB cấp nền tảng qua `/admin/kb-settings`
 * (quyền `admin_flags.manage`), có hiệu lực ở lần đọc kế tiếp, không cần deploy, mọi
 * thay đổi đều ghi kiểm toán. Biến môi trường chỉ là giá trị khởi tạo. Khoá bí mật
 * và địa chỉ endpoint KHÔNG sửa ở đây (chỉ hiện, đổi khi triển khai).
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { adminErrorMessage } from "@/lib/adminApi";
import { kbSettingsApi, type KbSetting, type KbSettingValue } from "@/lib/adminKbSettingsApi";
import { ErrorNote, Spinner } from "@/components/ui";
import { AdminTable, SavedNote } from "@/components/admin/adminUi";
import { KbSettingRow, type KbSettingCopy } from "@/components/admin/KbSettingRow";

const QK = ["admin", "kb-settings"] as const;

const GROUPS: { id: string; title: string }[] = [
  { id: "ingest", title: "Nạp tài liệu và FAQ" },
  { id: "ocr", title: "Đọc PDF scan (OCR)" },
  { id: "rerank", title: "Xếp hạng lại kết quả tìm kiếm" },
  { id: "answer", title: "Câu trả lời" },
  { id: "retrieval", title: "Tìm kiếm" },
];

/** Nhãn + gợi ý theo việc người quản trị làm; key là định danh ổn định từ server. */
const COPY: Record<string, KbSettingCopy> = {
  "kb.ingest.max_concurrency": { label: "Số tài liệu nạp cùng lúc", hint: "Mỗi worker. Tăng quá cao dễ hết bộ nhớ." },
  "kb.faq.max_per_section": { label: "Số FAQ tối đa mỗi mục", hint: "Số câu hỏi FAQ đề xuất từ một mục của tài liệu." },
  "kb.faq.near_dup_tau": { label: "Ngưỡng FAQ gần trùng", hint: "Độ giống từ mức này trở lên thì FAQ mới bị đánh dấu cần xem trùng." },
  "kb.faq.prompt_variant": { label: "Mẫu câu lệnh sinh FAQ", hint: "A = hiện tại, B = bản thời Sonnet. Chọn theo kết quả đo golden FAQ." },
  "kb.faq.reasoning_effort": { label: "Mức suy luận khi sinh FAQ", hint: "none = tắt. Chỉ áp cho bước sinh FAQ, không đổi cấu hình model chung." },
  "kb.faq.max_tokens": { label: "Giới hạn token đầu ra khi sinh FAQ", hint: "Khi bật suy luận, token suy luận dùng chung giới hạn này." },
  "kb.faq.context": { label: "Gửi ngữ cảnh mục khi sinh FAQ", hint: "Tên văn bản, chuỗi tiêu đề và câu dẫn. Tắt chỉ để đo so sánh." },
  "kb.faq.answer_min_words": { label: "Số từ tối thiểu của đáp án FAQ", hint: "Đáp án ngắn hơn bị coi là chỉ có tiêu đề và không được xuất bản." },
  "kb.faq.generation_mode": { label: "Cách sinh FAQ", hint: "single = một lượt mỗi mục (mặc định). aspect = hai lượt: liệt kê khía cạnh rồi sinh FAQ cho từng khía cạnh." },
  "kb.faq.aspect_k": { label: "Số khía cạnh tối đa mỗi mục", hint: "Chỉ dùng ở cách sinh aspect. Khía cạnh không có đoạn trích nguyên văn trong mục bị bỏ." },
  "kb.faq.faqs_per_aspect": { label: "Số FAQ mỗi khía cạnh", hint: "Chỉ dùng ở cách sinh aspect." },
  "kb.faq.max_per_section_aspect": { label: "Số FAQ tối đa mỗi mục (cách aspect)", hint: "Mặc định = số khía cạnh × số FAQ mỗi khía cạnh. Cách single vẫn dùng ô Số FAQ tối đa mỗi mục." },
  "kb.faq.faq_tier_tenants": { label: "Tenant sinh FAQ bằng model riêng (Sonnet)", hint: "Mã tenant, cách nhau dấu phẩy. Để trống = mọi tenant dùng H100. Văn bản gửi ra ngoài sau khi che PII (ADR-0084)." },
  "kb.ocr.enabled": { label: "Đọc PDF scan bằng OCR", hint: "Tắt thì PDF scan bị từ chối khi nạp." },
  "kb.ocr.dpi": { label: "Độ phân giải ảnh trang", hint: "Áp dụng cho lần nạp kế tiếp." },
  "kb.ocr.max_pages": { label: "Số trang OCR tối đa", hint: "Tài liệu dài hơn bị từ chối, không OCR một phần." },
  "kb.ocr.jpeg_quality": { label: "Chất lượng ảnh trang (JPEG)", hint: "Cao hơn thì ảnh nặng hơn." },
  "kb.rerank.backend": { label: "Bộ xếp hạng lại", hint: "off = tắt. Bật cần endpoint đã cấu hình khi triển khai." },
  "kb.rerank.model": { label: "Model xếp hạng lại", hint: "Để trống = model mặc định của máy chủ." },
  "kb.rerank.top_k": { label: "Số kết quả đưa đi xếp hạng", hint: "Giới hạn chi phí mỗi lượt hỏi." },
  "kb.rerank.timeout_s": { label: "Thời gian chờ xếp hạng", hint: "Quá thời gian thì giữ thứ tự cũ, không treo lượt hỏi." },
  "kb.rerank.max_doc_chars": { label: "Độ dài tối đa mỗi đoạn", hint: "Số ký tự mỗi đoạn gửi đi xếp hạng." },
  "kb.rerank.base_url": { label: "Endpoint xếp hạng lại", hint: "Cấu hình khi triển khai." },
  "kb.answer.condition_audit": { label: "Kiểm điều kiện bị bỏ sót", hint: "Đọc lại câu trả lời đã kiểm chứng để bổ sung điều kiện." },
  "kb.regression.max_cases_per_night": { label: "Số ca kiểm chạy lại tối đa mỗi đêm", hint: "Mỗi đơn vị, tối đa 300 (gọi model thật). 0 = tạm dừng chạy lại hằng đêm." },
  "kb.answer.evidence_gate_decision": { label: "Dùng model quyết định ở cổng bằng chứng", hint: "Tắt (mặc định, như v2) = dùng ngưỡng điểm truy xuất. Bật chỉ có tác dụng khi tier decision đã bật." },
  "kb.embedding.backend": { label: "Bộ tạo vector (embedding)", hint: "Cấu hình khi triển khai." },
};

function copyOf(s: KbSetting): KbSettingCopy {
  return COPY[s.key] ?? { label: s.key, hint: "" };
}

export function KbSettingsPanel() {
  const qc = useQueryClient();
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const listQ = useQuery({ queryKey: QK, queryFn: () => kbSettingsApi.list() });

  const save = useMutation({
    mutationFn: ({ key, value }: { key: string; value: KbSettingValue }) => kbSettingsApi.set(key, value),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: (s) => {
      setSaved(`Đã lưu “${copyOf(s).label}”.`);
      qc.invalidateQueries({ queryKey: QK });
    },
    onError: (e) => setError(adminErrorMessage(e, "Không lưu được cấu hình kho văn bản.")),
  });

  const rows = listQ.data ?? [];

  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-kb-settings-heading">
      <h2 id="admin-kb-settings-heading" className="text-base font-semibold text-ink">Kho văn bản</h2>
      <p className="text-sm text-muted">
        Tham số vận hành của kho văn bản cho toàn nền tảng. Thay đổi có hiệu lực ở lần nạp hoặc lượt hỏi kế tiếp,
        không cần triển khai lại, và được ghi kiểm toán. Khoá bí mật không hiển thị ở đây.
      </p>

      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}
      {listQ.isLoading && <Spinner label="Đang tải cấu hình kho văn bản…" />}
      {listQ.isError && <ErrorNote message={adminErrorMessage(listQ.error, "Không tải được cấu hình kho văn bản.")} />}

      {GROUPS.map((g) => {
        const items = rows.filter((s) => s.group === g.id);
        if (items.length === 0) return null;
        return (
          <div key={g.id} className="flex flex-col gap-2">
            <h3 className="text-sm font-semibold text-ink">{g.title}</h3>
            <AdminTable caption={`Kho văn bản — ${g.title}`} columns={["Tham số", "Giá trị", "Nguồn", ""]} minWidth="48rem">
              {items.map((s) => (
                <KbSettingRow
                  key={s.key} setting={s} copy={copyOf(s)} busy={save.isPending}
                  onSave={(value) => save.mutate({ key: s.key, value })}
                />
              ))}
            </AdminTable>
          </div>
        );
      })}
    </section>
  );
}
