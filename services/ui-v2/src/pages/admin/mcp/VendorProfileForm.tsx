/**
 * Sửa / thêm MỘT hồ sơ hãng (`vendor_profiles`, spec mcp-external-gateway T-8 · R-13).
 *
 * Hồ sơ là dữ liệu JSON: host theo môi trường, kiểu xác thực + OAuth, giới hạn tốc độ,
 * ánh xạ công cụ → HTTP. Backend là cổng kiểm duy nhất (JSON Schema
 * `vendor-profile.schema.json` + luật: không bí mật, URL https an toàn, mỗi môi trường
 * đúng app của nó, công cụ ghi phải có idempotency + lớp dữ liệu được phép ra). Form chỉ
 * kiểm JSON hợp lệ và có lý do; lỗi của backend hiện nguyên câu (kèm vị trí ô sai).
 */
import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, ErrorNote, Field, TextInput } from "@/components/ui";
import { adminErrorMessage } from "@/lib/adminApi";
import { vendorKeys, vendorOAuthApi, type VendorProfileRow } from "@/lib/vendorOAuthApi";
import { ReasonField, reasonOk } from "./mcpShared";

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
      onDone(r.changed ? `Đã lưu hồ sơ ${r.server_key} (phiên bản ${r.version}).` : `Hồ sơ ${r.server_key} không đổi.`);
    },
  });
  const ok = !!doc && !!key.trim() && reasonOk(reason);
  const submit = (e: FormEvent) => { e.preventDefault(); if (ok) save.mutate(); };
  return (
    <form className="flex flex-col gap-3" aria-label={row ? `Sửa hồ sơ ${row.server_key}` : "Thêm hồ sơ hãng"} onSubmit={submit}>
      {!row && (
        <Field label="Mã hãng (server_key)" id={`${idp}-key`} hint="Chữ thường, số, gạch ngang — trùng server_key trong hồ sơ.">
          <TextInput id={`${idp}-key`} value={key} maxLength={63} onChange={(e) => setKey(e.target.value)} />
        </Field>
      )}
      <Field label="Hồ sơ (JSON)" id={`${idp}-json`} hint="Không dán bí mật: app secret là tham chiếu vault (vault:mcp-ext/<hãng>/app/<môi trường>).">
        <textarea id={`${idp}-json`} className={TEXTAREA_CLS} rows={18} spellCheck={false}
          value={text} onChange={(e) => setText(e.target.value)} aria-invalid={!doc} />
      </Field>
      {!doc && <p className="text-xs text-status-err" role="status">JSON chưa hợp lệ (phải là một object).</p>}
      <ReasonField id={`${idp}-reason`} value={reason} onChange={setReason} />
      {save.isError && <ErrorNote message={adminErrorMessage(save.error, "Không lưu được hồ sơ hãng.")} />}
      <div className="flex flex-wrap gap-3">
        <Button type="submit" disabled={!ok || save.isPending}>{save.isPending ? "Đang lưu…" : "Lưu hồ sơ"}</Button>
        <Button type="button" variant="ghost" onClick={onCancel}>Huỷ</Button>
      </div>
    </form>
  );
}
