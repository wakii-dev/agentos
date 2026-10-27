/**
 * Tab "Chuỗi duyệt" — cấu hình `kb_approval_stage` (spec kb-harness-wave-3 **R-13**).
 *
 * Chuỗi phê duyệt là **DỮ LIỆU, không phải code**: chuyển HR từ 3 cấp xuống 2, cho
 * Tài chính – Kế toán một chuỗi riêng, hay bắt một bước phải do NGƯỜI KHÁC quyết
 * (cột "Tách người duyệt": không yêu cầu · khác người bước trước · người soạn/sửa không
 * tự gửi tiếp — quy tắc "4 mắt", mặc định tắt như v2, R-9) — đều là sửa dữ liệu ở màn
 * này, không cần release.
 *
 * Là **tab của trang Quản trị kho văn bản** (AD-4), không thêm mục nav mới. Xem: quyền
 * `kb.admin`; SỬA chuỗi: quyền `kb.config` (chỉ quản trị nền tảng — review pass 1, quyết
 * định 1: Cấp 1 / Cấp 2 không tự nắn đường duyệt của mình). Không có `kb.config` ⇒ màn chỉ
 * xem (ẩn biểu mẫu, bộ chọn, nút lưu trữ); backend vẫn chặn 403.
 *
 * Bốn điều màn này phải nói rõ, vì cả bốn đều là cách im lặng làm hỏng một hàng chờ:
 *  - hàng **dùng chung** (chuỗi đáy cho mọi danh mục) chỉ đọc; muốn khác đi cho riêng
 *    đơn vị thì THÊM bước cùng mã (backend upsert thành bản riêng; PATCH hàng dùng
 *    chung trả 409 `STAGE_IS_SHARED` kèm đúng câu hướng dẫn này);
 *  - **không có xoá**: "Lưu trữ" là xoá mềm — nhật ký cổng và FAQ đang chờ vẫn phải
 *    trỏ tới một bước tồn tại. Lưu trữ một bước riêng cũng chính là cách GỠ một bước
 *    dùng chung cho đơn vị mình;
 *  - **vai phải là định danh vai** (`hr.lead`), không phải nhãn hiển thị: điền nhãn
 *    vào đây tạo ra một bước KHÔNG AI quyết được (R-12);
 *  - ghi xong mà chuỗi có bước không ai quyết được ⇒ backend trả **422 kèm
 *    `applied: true`** (dòng ĐÃ LƯU). Màn phải refetch rồi hiện cảnh báo — hiểu
 *    thành "lưu thất bại" là người dùng sẽ bấm lại mãi.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { faqErrorMessage, kbFaqApi } from "@/lib/kbFaqApi";
import type { KbApprovalStageRow, KbApprovalWarning } from "@/lib/kbFaqTypes";
import { Badge, Button, Card, EmptyState, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { StageSodSelect } from "@/components/kb/StageSodSelect";
import { ConfigReadOnlyNote, useCanConfigure } from "@/components/kb/LifecycleConfigShared";

/** Chữ hoa / tiếng Việt / khoảng trắng đều bị backend từ chối ⇒ chặn sớm cho dễ hiểu. */
const KEY_RE = /^[a-z0-9]+(-[a-z0-9]+)*$/;
/** Định danh vai: `<miền>.<tên>` — cùng hình dạng với CHECK của migration (R-12). */
const ROLE_RE = /^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$/;

const GRANULARITY_LABELS: Record<string, string> = {
  per_question: "Duyệt từng câu",
  per_document: "Duyệt theo văn bản",
};
function warningFor(warnings: KbApprovalWarning[], row: KbApprovalStageRow) {
  return warnings.find((w) => w.stage_id === row.id || w.stage_key === row.stage_key);
}

function StageRowActions({ row, readOnly }: { row: KbApprovalStageRow; readOnly: boolean }) {
  const qc = useQueryClient();
  const [error, setError] = useState("");

  const patch = useMutation({
    mutationFn: (body: { status?: string }) =>
      kbFaqApi.patchApprovalStage(row.id, body),
    onMutate: () => setError(""),
    // Luôn refetch, kể cả khi lỗi: 422 của D-A2 là "ĐÃ LƯU kèm cảnh báo", nên bỏ
    // refetch ở nhánh lỗi sẽ để màn hiện cấu hình cũ trong khi dòng đã đổi.
    onSettled: () => qc.invalidateQueries({ queryKey: ["kb", "approval"] }),
    onError: (err) => setError(faqErrorMessage(err, "Không cập nhật được bước duyệt.")),
  });

  if (readOnly) return <span className="text-xs text-muted">Chỉ xem</span>;
  if (row.shared) {
    return (
      <div className="text-xs text-muted">
        <p>Dùng chung — chỉ đọc.</p>
        <p>Thêm bước cùng mã “{row.stage_key}” ở biểu mẫu trên để có bản riêng của đơn vị.</p>
      </div>
    );
  }
  const archived = row.status !== "active";

  return (
    <div className="flex flex-col gap-1">
      <Button
        variant="ghost" className="self-start px-2 py-1 text-xs" disabled={patch.isPending}
        onClick={() => patch.mutate({ status: archived ? "active" : "archived" })}
        aria-label={`${archived ? "Dùng lại" : "Lưu trữ"} bước ${row.label}`}
      >
        {archived ? "Dùng lại" : "Lưu trữ"}
      </Button>
      {error && <p className="max-w-xs text-xs text-status-err">{error}</p>}
    </div>
  );
}

export function ApprovalStagesTab() {
  const qc = useQueryClient();
  const [stageKey, setStageKey] = useState("");
  const [label, setLabel] = useState("");
  const [role, setRole] = useState("");
  const [category, setCategory] = useState("");
  const [ord, setOrd] = useState("");
  const [error, setError] = useState("");
  const canConfigure = useCanConfigure();

  const list = useQuery({
    queryKey: ["kb", "approval", "stages", "all"],
    queryFn: () => kbFaqApi.listApprovalStages(true),
  });

  const create = useMutation({
    mutationFn: () => kbFaqApi.createApprovalStage({
      stage_key: stageKey.trim().toLowerCase(), label: label.trim(),
      role: role.trim().toLowerCase(), category: category.trim().toLowerCase(),
      ord: ord.trim() ? Number(ord) : 10,
    }),
    onMutate: () => setError(""),
    onSuccess: () => { setStageKey(""); setLabel(""); setRole(""); setOrd(""); },
    onSettled: () => qc.invalidateQueries({ queryKey: ["kb", "approval"] }),
    onError: (err) => setError(faqErrorMessage(err, "Không lưu được bước duyệt.")),
  });

  const submit = () => {
    setError("");
    const key = stageKey.trim().toLowerCase();
    if (!key || !KEY_RE.test(key)) {
      setError("Mã bước phải là tiếng Anh, chữ thường, nối bằng dấu “-” (ví dụ: lead-review).");
      return;
    }
    if (!label.trim()) {
      setError("Nhập nhãn tiếng Việt để hiển thị trên tab hàng chờ.");
      return;
    }
    if (!ROLE_RE.test(role.trim().toLowerCase())) {
      setError("Vai phải là định danh vai, ví dụ hr.lead — không điền nhãn hiển thị.");
      return;
    }
    create.mutate();
  };

  const rows = list.data?.stages ?? [];
  const warnings = list.data?.warnings ?? [];
  const sodModes = list.data?.sod_modes ?? [];

  return (
    <div className="flex flex-col gap-5">
      {warnings.length > 0 && (
        <div className="flex flex-col gap-1 rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn" role="alert">
          <p className="font-semibold">
            {warnings.length} bước hiện KHÔNG AI quyết được — hãy sửa ở bảng bên dưới.
          </p>
          {warnings.map((w) => <p key={w.stage_id} className="text-xs leading-5">{w.message_vi}</p>)}
        </div>
      )}

      {!canConfigure && <ConfigReadOnlyNote />}
      {canConfigure && <Card>
        <h3 className="text-base font-semibold text-ink">Thêm / cấu hình lại bước duyệt</h3>
        <p className="mt-1 text-xs text-muted">
          Nhập lại đúng mã của một bước dùng chung để tạo bản riêng của đơn vị. Để trống
          danh mục = bước áp dụng cho MỌI danh mục (chuỗi đáy — nên luôn giữ một chuỗi
          như vậy, nếu không nội dung chưa gán danh mục sẽ không có bước nào để chờ).
        </p>
        <form
          className="mt-4 grid gap-4 sm:grid-cols-3"
          onSubmit={(e) => { e.preventDefault(); submit(); }}
        >
          <Field id="kb-stage-key" label="Mã bước" hint="Tiếng Anh, chữ thường, ví dụ: lead-review.">
            <TextInput id="kb-stage-key" value={stageKey} maxLength={64}
              onChange={(e) => setStageKey(e.target.value)} />
          </Field>
          <Field id="kb-stage-label" label="Nhãn tiếng Việt" hint="Chữ hiện trên tab hàng chờ.">
            <TextInput id="kb-stage-label" value={label} maxLength={200}
              onChange={(e) => setLabel(e.target.value)} />
          </Field>
          <Field id="kb-stage-role" label="Vai được quyết" hint="Định danh vai, ví dụ: hr.lead.">
            <TextInput id="kb-stage-role" value={role} maxLength={64}
              onChange={(e) => setRole(e.target.value)} />
          </Field>
          <Field id="kb-stage-category" label="Danh mục" hint="Mã danh mục; để trống = mọi danh mục.">
            <TextInput id="kb-stage-category" value={category} maxLength={80}
              onChange={(e) => setCategory(e.target.value)} />
          </Field>
          <Field id="kb-stage-ord" label="Thứ tự" hint="Số nhỏ đi trước. Để trống = 10.">
            <TextInput id="kb-stage-ord" inputMode="numeric" value={ord}
              onChange={(e) => setOrd(e.target.value)} />
          </Field>
          <div className="flex flex-col gap-3 sm:col-span-3">
            {error && <ErrorNote message={error} />}
            <Button type="submit" className="self-start" disabled={create.isPending}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              {create.isPending ? "Đang lưu…" : "Lưu bước duyệt"}
            </Button>
          </div>
        </form>
      </Card>}

      {list.isLoading && <Spinner label="Đang tải chuỗi duyệt…" />}
      {list.isError && (
        <ErrorNote message={faqErrorMessage(list.error, "Không tải được chuỗi phê duyệt.")} />
      )}
      {!list.isLoading && !list.isError && rows.length === 0 && (
        <EmptyState title="Chưa cấu hình bước duyệt nào"
          hint="Chưa có bước nào thì FAQ mới được phát hành ngay — không có ai phải đồng ý trước." />
      )}

      {rows.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-line">
          <table className="w-full min-w-[60rem] text-left text-sm">
            <caption className="sr-only">Chuỗi phê duyệt FAQ theo danh mục</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                <th scope="col" className="px-4 py-3">Bước</th>
                <th scope="col" className="px-4 py-3">Danh mục</th>
                <th scope="col" className="px-4 py-3">Vai quyết</th>
                <th scope="col" className="px-4 py-3">Mức duyệt</th>
                <th scope="col" className="px-4 py-3">Tách người duyệt</th>
                <th scope="col" className="px-4 py-3">Trạng thái</th>
                <th scope="col" className="px-4 py-3">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const broken = warningFor(warnings, row);
                return (
                  <tr key={row.id} className="border-t border-line-soft align-top">
                    <td className="px-4 py-3">
                      <p className="font-medium text-ink">{row.label}</p>
                      <p className="text-xs text-muted">
                        {row.stage_key} · thứ tự {row.ord}
                        {row.shared ? " · dùng chung toàn FRT" : ""}
                      </p>
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">
                      {row.category_label || row.category_slug || "Mọi danh mục"}
                    </td>
                    <td className="px-4 py-3 text-xs">
                      <code className="text-muted">{row.role}</code>
                      {broken && (
                        <p className="mt-1 text-status-err">
                          Vai này không có quyền kb.faq.edit — không ai quyết được
                          {broken.pending > 0 ? ` (${broken.pending} FAQ đang chờ)` : ""}.
                        </p>
                      )}
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">
                      {GRANULARITY_LABELS[row.granularity] ?? row.granularity}
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">
                      <StageSodSelect row={row} sodModes={sodModes} readOnly={!canConfigure} />
                    </td>
                    <td className="px-4 py-3">
                      <Badge className={row.status === "active"
                        ? "bg-status-ok-bg text-status-ok" : "bg-line-soft text-muted"}>
                        {row.status === "active" ? "Đang dùng" : "Đã lưu trữ"}
                      </Badge>
                    </td>
                    <td className="px-4 py-3"><StageRowActions row={row} readOnly={!canConfigure} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
