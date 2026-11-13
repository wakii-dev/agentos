/**
 * Sửa / thêm MỘT hồ sơ hãng (`vendor_profiles`, spec mcp-external-gateway T-8 · R-13).
 *
 * Hồ sơ là dữ liệu JSON: host theo môi trường, kiểu xác thực + OAuth, giới hạn tốc độ,
 * ánh xạ công cụ → HTTP. Backend là cổng kiểm duy nhất (JSON Schema
 * `vendor-profile.schema.json` + luật: không bí mật, URL https an toàn, mỗi môi trường
 * đúng app của nó, công cụ ghi phải có idempotency + lớp dữ liệu được phép ra). Form chỉ
 * kiểm JSON hợp lệ và có lý do; lỗi của backend hiện nguyên câu (kèm vị trí ô sai).
 */
import { defineMessages, t } from "@/lib/i18n";
import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, ErrorNote, Field, TextInput } from "@/components/ui";
import { adminErrorMessage } from "@/lib/adminApi";
import { vendorKeys, vendorOAuthApi, type VendorProfileRow } from "@/lib/vendorOAuthApi";
import { ReasonField, reasonOk } from "./mcpShared";

const MSG = defineMessages({
  saved: { id: "admin.mcp.vendors.form.saved", defaultMessage: "Đã lưu hồ sơ {server} (phiên bản {version}).", description: "Thông báo sau khi lưu hồ sơ hãng; {server} = mã hãng, {version} = số phiên bản" },
  unchanged: { id: "admin.mcp.vendors.form.unchanged", defaultMessage: "Hồ sơ {server} không đổi.", description: "Thông báo khi lưu mà hồ sơ không đổi; {server} = mã hãng" },
  editAria: { id: "admin.mcp.vendors.form.edit-aria", defaultMessage: "Sửa hồ sơ {server}", description: "aria-label form sửa hồ sơ hãng; {server} = mã hãng" },
  addAria: { id: "admin.mcp.vendors.form.add-aria", defaultMessage: "Thêm hồ sơ hãng", description: "aria-label form thêm hồ sơ hãng" },
  key: { id: "admin.mcp.vendors.form.key", defaultMessage: "Mã hãng (server_key)", description: "Nhãn ô mã hãng" },
  keyHint: { id: "admin.mcp.vendors.form.key-hint", defaultMessage: "Chữ thường, số, gạch ngang — trùng server_key trong hồ sơ.", description: "Gợi ý ô mã hãng" },
  json: { id: "admin.mcp.vendors.form.json", defaultMessage: "Hồ sơ (JSON)", description: "Nhãn ô JSON hồ sơ hãng" },
  jsonHint: { id: "admin.mcp.vendors.form.json-hint", defaultMessage: "Không dán bí mật: app secret là tham chiếu vault (vault:mcp-ext/'<hãng>'/app/'<môi trường>').", description: "Gợi ý ô JSON: không dán bí mật; dấu nháy đơn quanh <...> là escape ICU, hiển thị không có nháy" },
  invalid: { id: "admin.mcp.vendors.form.invalid", defaultMessage: "JSON chưa hợp lệ (phải là một object).", description: "Lỗi: JSON không hợp lệ" },
  saveError: { id: "admin.mcp.vendors.form.save-error", defaultMessage: "Không lưu được hồ sơ hãng.", description: "Lỗi chung khi lưu hồ sơ hãng" },
  saving: { id: "admin.mcp.vendors.form.saving", defaultMessage: "Đang lưu…", description: "Nút lưu khi đang gửi" },
  save: { id: "admin.mcp.vendors.form.save", defaultMessage: "Lưu hồ sơ", description: "Nút lưu hồ sơ hãng" },
  cancel: { id: "admin.mcp.vendors.form.cancel", defaultMessage: "Huỷ", description: "Nút huỷ form hồ sơ hãng" },
});

const TEXTAREA_CLS =
  "w-full rounded-xl border border-line bg-card-2 px-3 py-2 font-mono text-xs text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

function parse(text: string): Record<string, unknown> | null {
  try {
    const v: unknown = JSON.parse(text);
    return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

export function VendorProfileForm({ row, onDone, onCancel }: {
  row: VendorProfileRow | null; onDone: (m: string) => void; onCancel: () => void;
}) {
  const qc = useQueryClient();
  const idp = `vendor-profile-${row?.server_key ?? "new"}`;
  const [key, setKey] = useState(row?.server_key ?? "");
  const [text, setText] = useState(row ? JSON.stringify(row.profile, null, 2) : "{\n  \"server_key\": \"\",\n  \"kind\": \"vendor_rest\"\n}");
  const [reason, setReason] = useState("");
  const doc = parse(text);
  const save = useMutation({
    mutationFn: () => vendorOAuthApi.putProfile(key.trim(), doc ?? {}, reason.trim()),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: vendorKeys.profiles });
      onDone(r.changed ? t(MSG.saved, { server: r.server_key, version: r.version }) : t(MSG.unchanged, { server: r.server_key }));
    },
  });
  const ok = !!doc && !!key.trim() && reasonOk(reason);
  const submit = (e: FormEvent) => { e.preventDefault(); if (ok) save.mutate(); };
  return (
    <form className="flex flex-col gap-3" aria-label={row ? t(MSG.editAria, { server: row.server_key }) : t(MSG.addAria)} onSubmit={submit}>
      {!row && (
        <Field label={t(MSG.key)} id={`${idp}-key`} hint={t(MSG.keyHint)}>
          <TextInput id={`${idp}-key`} value={key} maxLength={63} onChange={(e) => setKey(e.target.value)} />
        </Field>
      )}
      <Field label={t(MSG.json)} id={`${idp}-json`} hint={t(MSG.jsonHint)}>
        <textarea id={`${idp}-json`} className={TEXTAREA_CLS} rows={18} spellCheck={false}
          value={text} onChange={(e) => setText(e.target.value)} aria-invalid={!doc} />
      </Field>
      {!doc && <p className="text-xs text-status-err" role="status">{t(MSG.invalid)}</p>}
      <ReasonField id={`${idp}-reason`} value={reason} onChange={setReason} />
      {save.isError && <ErrorNote message={adminErrorMessage(save.error, t(MSG.saveError))} />}
      <div className="flex flex-wrap gap-3">
        <Button type="submit" disabled={!ok || save.isPending}>{save.isPending ? t(MSG.saving) : t(MSG.save)}</Button>
        <Button type="button" variant="ghost" onClick={onCancel}>{t(MSG.cancel)}</Button>
      </div>
    </form>
  );
}
