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
      setFormError("Nhập tên phạm vi (ví dụ: Long Châu · Nhà thuốc).");
      return;
    }
    create.mutate();
  };

  return (
    <div className="flex flex-col gap-5">
      {!canConfigure && <ConfigReadOnlyNote />}
      <Card>
        <h3 className="text-base font-semibold text-ink">Thêm phạm vi</h3>
        <form
          className="mt-4"
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <ConfigLock locked={!canConfigure} className="grid gap-4 sm:grid-cols-2">
            <Field label="Tên phạm vi" id="kb-scope-label" hint="Hiện trong nhãn “Áp dụng cho”.">
              <TextInput id="kb-scope-label" value={label} onChange={(e) => setLabel(e.target.value)} />
            </Field>
            <Field label="Ngành (business unit)" id="kb-scope-bu" hint="Để trống nếu áp dụng toàn tenant.">
              <TextInput id="kb-scope-bu" value={businessUnit} onChange={(e) => setBusinessUnit(e.target.value)} />
            </Field>
            <Field label="Tên gọi khác" id="kb-scope-aliases" hint="Cách nhau bằng dấu phẩy.">
              <TextInput id="kb-scope-aliases" value={aliases} onChange={(e) => setAliases(e.target.value)} />
            </Field>
            <Field label="Mã bộ phận (SSO)" id="kb-scope-depts" hint="Cách nhau bằng dấu phẩy. Chỉ dùng làm gợi ý.">
              <TextInput id="kb-scope-depts" value={departments} onChange={(e) => setDepartments(e.target.value)} />
            </Field>
            <div className="sm:col-span-2 flex flex-col gap-3">
              {formError && <ErrorNote message={formError} />}
              {create.isError && <ErrorNote message={faqErrorMessage(create.error, "Không tạo được phạm vi — vui lòng thử lại.")} />}
              <Button type="submit" disabled={create.isPending} className="self-start">
                <Plus className="h-4 w-4" aria-hidden="true" />
                {create.isPending ? "Đang lưu…" : "Thêm phạm vi"}
              </Button>
            </div>
          </ConfigLock>
        </form>
      </Card>
      <p className="rounded-xl bg-card-2 px-3 py-2 text-xs text-muted" role="note">
        Phạm vi áp dụng = văn bản dùng cho đơn vị nào (người hỏi). Khác với phòng ban sở hữu (ai được
        quản lý văn bản), lấy theo mã phòng ban của danh mục.
      </p>

      {scopes.isLoading && <Spinner label="Đang tải phạm vi…" />}
      {scopes.isError && <ErrorNote message="Không tải được danh mục phạm vi — có thể bạn thiếu quyền kb.admin." />}
      {scopes.data?.length === 0 && (
        <EmptyState title="Chưa có phạm vi" hint="Phạm vi mô tả nội dung đúng cho đơn vị nào." />
      )}

      {!!scopes.data?.length && (
        <div className="overflow-x-auto rounded-2xl border border-line">
          <table className="w-full min-w-[48rem] text-left text-sm">
            <caption className="sr-only">Danh mục phạm vi áp dụng</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                <th scope="col" className="px-4 py-3">Phạm vi</th>
                <th scope="col" className="px-4 py-3">Tên gọi khác</th>
                <th scope="col" className="px-4 py-3">Mã bộ phận</th>
                <th scope="col" className="px-4 py-3">Trạng thái</th>
                <th scope="col" className="px-4 py-3">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {scopes.data.map((s: KbScope) => (
                <tr key={s.id} className="border-t border-line-soft align-top">
                  <td className="px-4 py-3">
                    <p className="font-medium text-ink">{s.label}</p>
                    <p className="text-xs text-muted">
                      #{s.id}
                      {s.business_unit ? ` · ${s.business_unit}` : " · toàn tenant"}
                      {s.shared ? " · toàn FRT" : ""}
                    </p>
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">{s.aliases?.join(", ") || "—"}</td>
                  <td className="px-4 py-3 text-xs text-muted">{s.source_department_codes?.join(", ") || "—"}</td>
                  <td className="px-4 py-3">
                    <Badge className={s.status === "active" ? "bg-status-ok-bg text-status-ok" : "bg-line-soft text-muted"}>
                      {s.status === "active" ? "Đang dùng" : "Đã lưu trữ"}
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
                        {s.status === "active" ? "Lưu trữ" : "Dùng lại"}
                      </button>
                    ) : (
                      <span className="text-xs text-muted">Chỉ đọc</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {patch.isError && <div className="p-3"><ErrorNote message={faqErrorMessage(patch.error, "Không cập nhật được phạm vi.")} /></div>}
        </div>
      )}
    </div>
  );
}
