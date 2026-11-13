/**
 * Tab "Phạm vi" — danh mục phạm vi áp dụng + alias nhận diện (R-17, R-18).
 *
 * `aliases` là cách gọi khác của đơn vị để scope resolver nhận diện tên nêu trong
 * câu hỏi; `source_department_codes` là mã bộ phận từ SSO, CHỈ dùng làm gợi ý
 * "bộ phận của bạn" — không bao giờ làm filter mặc định (ADR-0054 A2).
 *
 * Sub-tab Cấu hình → "Phạm vi" (kb-doc-faq-lifecycle v2 R-26, R-48): chỉ Quản trị (`kb.config`)
 * ghi — vai khác thấy ghi chú "chỉ đọc", biểu mẫu và nút lưu trữ ở trạng thái KHOÁ, không có
 * đường gửi (server chặn 403).
 * Phạm vi áp dụng (người hỏi thuộc đơn vị nào) KHÁC phòng ban sở hữu (mã phòng ban của danh mục).
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import type { KbScope } from "@/lib/kbTypes";
import { Badge, Button, Card, EmptyState, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { ConfigLock, ConfigReadOnlyNote, useCanConfigure } from "@/components/kb/LifecycleConfigShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  needLabel: { id: "kb.scopes-tab.need-label", defaultMessage: "Nhập tên phạm vi (ví dụ: Long Châu · Nhà thuốc).", description: "Lỗi" },
  add: { id: "kb.scopes-tab.add", defaultMessage: "Thêm phạm vi", description: "Tiêu đề / nút" },
  label: { id: "kb.scopes-tab.label", defaultMessage: "Tên phạm vi", description: "Nhãn" },
  labelHint: { id: "kb.scopes-tab.label-hint", defaultMessage: "Hiện trong nhãn “Áp dụng cho”.", description: "Gợi ý" },
  bu: { id: "kb.scopes-tab.bu", defaultMessage: "Ngành (business unit)", description: "Nhãn" },
  buHint: { id: "kb.scopes-tab.bu-hint", defaultMessage: "Để trống nếu áp dụng cho cả pháp nhân.", description: "Gợi ý" },
  aliases: { id: "kb.scopes-tab.aliases", defaultMessage: "Tên gọi khác", description: "Nhãn" },
  aliasesHint: { id: "kb.scopes-tab.aliases-hint", defaultMessage: "Cách nhau bằng dấu phẩy.", description: "Gợi ý" },
  depts: { id: "kb.scopes-tab.depts", defaultMessage: "Mã bộ phận (SSO)", description: "Nhãn" },
  deptsHint: { id: "kb.scopes-tab.depts-hint", defaultMessage: "Cách nhau bằng dấu phẩy. Chỉ dùng làm gợi ý.", description: "Gợi ý" },
  createError: { id: "kb.scopes-tab.create-error", defaultMessage: "Không tạo được phạm vi — vui lòng thử lại.", description: "Lỗi" },
  saving: { id: "kb.scopes-tab.saving", defaultMessage: "Đang lưu…", description: "Đang lưu" },
  note: { id: "kb.scopes-tab.note", defaultMessage: "Phạm vi áp dụng = văn bản dùng cho nhóm người hỏi nào. Khác với phòng ban sở hữu (ai được quản lý văn bản), lấy theo mã phòng ban của danh mục.", description: "Ghi chú" },
  loading: { id: "kb.scopes-tab.loading", defaultMessage: "Đang tải phạm vi…", description: "Spinner" },
  loadError: { id: "kb.scopes-tab.load-error", defaultMessage: "Không tải được danh mục phạm vi — có thể bạn thiếu quyền kb.admin.", description: "Lỗi" },
  emptyTitle: { id: "kb.scopes-tab.empty-title", defaultMessage: "Chưa có phạm vi", description: "Rỗng" },
  emptyHint: { id: "kb.scopes-tab.empty-hint", defaultMessage: "Phạm vi cho biết nội dung áp dụng cho nhóm người hỏi nào.", description: "Rỗng" },
  caption: { id: "kb.scopes-tab.caption", defaultMessage: "Danh mục phạm vi áp dụng", description: "Caption" },
  colScope: { id: "kb.scopes-tab.col-scope", defaultMessage: "Phạm vi", description: "Tiêu đề cột" },
  colAliases: { id: "kb.scopes-tab.col-aliases", defaultMessage: "Tên gọi khác", description: "Tiêu đề cột" },
  colDepts: { id: "kb.scopes-tab.col-depts", defaultMessage: "Mã bộ phận", description: "Tiêu đề cột" },
  colStatus: { id: "kb.scopes-tab.col-status", defaultMessage: "Trạng thái", description: "Tiêu đề cột" },
  colActions: { id: "kb.scopes-tab.col-actions", defaultMessage: "Thao tác", description: "Tiêu đề cột" },
  wholeTenant: { id: "kb.scopes-tab.whole-tenant", defaultMessage: " · cả pháp nhân", description: "Hậu tố phạm vi toàn pháp nhân (giữ dấu cách đầu)" },
  wholeFrt: { id: "kb.scopes-tab.whole-frt", defaultMessage: " · toàn FRT", description: "Hậu tố phạm vi dùng chung (giữ dấu cách đầu)" },
  active: { id: "kb.scopes-tab.active", defaultMessage: "Đang dùng", description: "Trạng thái" },
  archived: { id: "kb.scopes-tab.archived", defaultMessage: "Đã lưu trữ", description: "Trạng thái" },
  archive: { id: "kb.scopes-tab.archive", defaultMessage: "Lưu trữ", description: "Nút" },
  reuse: { id: "kb.scopes-tab.reuse", defaultMessage: "Dùng lại", description: "Nút" },
  readOnly: { id: "kb.scopes-tab.read-only", defaultMessage: "Chỉ đọc", description: "Nhãn" },
  patchError: { id: "kb.scopes-tab.patch-error", defaultMessage: "Không cập nhật được phạm vi.", description: "Lỗi" },
});

function splitList(raw: string): string[] {
  return raw.split(",").map((s) => s.trim()).filter(Boolean);
}

export function ScopesTab() {
  const qc = useQueryClient();
  const canConfigure = useCanConfigure();
  const scopes = useQuery({ queryKey: ["kb", "scopes"], queryFn: () => kbApi.listScopes(true) });

  const [label, setLabel] = useState("");
  const [businessUnit, setBusinessUnit] = useState("");
  const [aliases, setAliases] = useState("");
  const [departments, setDepartments] = useState("");
  const [formError, setFormError] = useState("");

  // Prefix match ⇒ cũng làm mới ["kb","scopes","mine"] mà màn Hỏi đáp đang dùng.
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["kb", "scopes"] });
  };

  const create = useMutation({
    mutationFn: () =>
      kbApi.createScope({
        label: label.trim(),
        business_unit: businessUnit.trim() || null,
        aliases: splitList(aliases),
        source_department_codes: splitList(departments),
      }),
    onSuccess: () => {
      setLabel("");
      setBusinessUnit("");
      setAliases("");
      setDepartments("");
      invalidate();
    },
  });

  const patch = useMutation({
    mutationFn: (vars: { id: number; status: string }) => kbApi.patchScope(vars.id, { status: vars.status }),
    onSuccess: invalidate,
  });

  const submit = () => {
    if (!canConfigure) return;
    setFormError("");
    if (!label.trim()) {
      setFormError(t(MSG.needLabel));
      return;
    }
    create.mutate();
  };

  return (
    <div className="flex flex-col gap-5">
      {!canConfigure && <ConfigReadOnlyNote />}
      <Card>
        <h3 className="text-base font-semibold text-ink">{t(MSG.add)}</h3>
        <form
          className="mt-4"
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <ConfigLock locked={!canConfigure} className="grid gap-4 sm:grid-cols-2">
            <Field label={t(MSG.label)} id="kb-scope-label" hint={t(MSG.labelHint)}>
              <TextInput id="kb-scope-label" value={label} onChange={(e) => setLabel(e.target.value)} />
            </Field>
            <Field label={t(MSG.bu)} id="kb-scope-bu" hint={t(MSG.buHint)}>
              <TextInput id="kb-scope-bu" value={businessUnit} onChange={(e) => setBusinessUnit(e.target.value)} />
            </Field>
            <Field label={t(MSG.aliases)} id="kb-scope-aliases" hint={t(MSG.aliasesHint)}>
              <TextInput id="kb-scope-aliases" value={aliases} onChange={(e) => setAliases(e.target.value)} />
            </Field>
            <Field label={t(MSG.depts)} id="kb-scope-depts" hint={t(MSG.deptsHint)}>
              <TextInput id="kb-scope-depts" value={departments} onChange={(e) => setDepartments(e.target.value)} />
            </Field>
            <div className="sm:col-span-2 flex flex-col gap-3">
              {formError && <ErrorNote message={formError} />}
              {create.isError && <ErrorNote message={faqErrorMessage(create.error, t(MSG.createError))} />}
              <Button type="submit" disabled={create.isPending} className="self-start">
                <Plus className="h-4 w-4" aria-hidden="true" />
                {create.isPending ? t(MSG.saving) : t(MSG.add)}
              </Button>
            </div>
          </ConfigLock>
        </form>
      </Card>
      <p className="rounded-xl bg-card-2 px-3 py-2 text-xs text-muted" role="note">
        {t(MSG.note)}
      </p>

      {scopes.isLoading && <Spinner label={t(MSG.loading)} />}
      {scopes.isError && <ErrorNote message={t(MSG.loadError)} />}
      {scopes.data?.length === 0 && (
        <EmptyState title={t(MSG.emptyTitle)} hint={t(MSG.emptyHint)} />
      )}

      {!!scopes.data?.length && (
        <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line">
          <table className="w-full min-w-[48rem] text-left text-sm">
            <caption className="sr-only">{t(MSG.caption)}</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                <th scope="col" className="px-4 py-3">{t(MSG.colScope)}</th>
                <th scope="col" className="px-4 py-3">{t(MSG.colAliases)}</th>
                <th scope="col" className="px-4 py-3">{t(MSG.colDepts)}</th>
                <th scope="col" className="px-4 py-3">{t(MSG.colStatus)}</th>
                <th scope="col" className="px-4 py-3">{t(MSG.colActions)}</th>
              </tr>
            </thead>
            <tbody>
              {scopes.data.map((s: KbScope) => (
                <tr key={s.id} className="border-t border-line-soft align-top">
                  <td className="px-4 py-3">
                    <p className="font-medium text-ink">{s.label}</p>
                    <p className="text-xs text-muted">
                      #{s.id}
                      {s.business_unit ? ` · ${s.business_unit}` : t(MSG.wholeTenant)}
                      {s.shared ? t(MSG.wholeFrt) : ""}
                    </p>
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">{s.aliases?.join(", ") || "—"}</td>
                  <td className="px-4 py-3 text-xs text-muted">{s.source_department_codes?.join(", ") || "—"}</td>
                  <td className="px-4 py-3">
                    <Badge className={s.status === "active" ? "bg-status-ok-bg text-status-ok" : "bg-line-soft text-muted"}>
                      {s.status === "active" ? t(MSG.active) : t(MSG.archived)}
                    </Badge>
                  </td>
                  <td className="px-4 py-3">
                    {!s.shared ? (
                      <button
                        type="button"
                        onClick={() => {
                          if (canConfigure) patch.mutate({ id: s.id, status: s.status === "active" ? "archived" : "active" });
                        }}
                        disabled={!canConfigure || patch.isPending}
                        className="rounded-lg px-2 py-1 text-xs font-semibold text-accent transition hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
                      >
                        {s.status === "active" ? t(MSG.archive) : t(MSG.reuse)}
                      </button>
                    ) : (
                      <span className="text-xs text-muted">{t(MSG.readOnly)}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {patch.isError && <div className="p-3"><ErrorNote message={faqErrorMessage(patch.error, t(MSG.patchError))} /></div>}
        </div>
      )}
    </div>
  );
}
