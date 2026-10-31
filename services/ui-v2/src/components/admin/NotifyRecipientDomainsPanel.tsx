/**
 * Màn "Cấu hình nền tảng" — miền email được phép nhận thông báo FPT Chat của từng chuỗi.
 *
 * Người nhận THÊM (ngoài chính chủ ca làm) chỉ được đề xuất, lưu và gửi khi địa chỉ thuộc
 * một miền ở đây (hoặc miền con). Để trống ⇒ mặc định là miền email của chính người dùng
 * trong chuỗi. Một địa chỉ ngoài danh sách bị bỏ khỏi bản nháp khi dạy việc, bị từ chối
 * khi lưu và không bao giờ được gửi — chặn địa chỉ "cài" vào yêu cầu. Mọi thay đổi được
 * ghi kiểm toán.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { adminApi, adminErrorMessage } from "@/lib/adminApi";
import { Button, ErrorNote, Field, Spinner } from "@/components/ui";
import { SavedNote, SelectInput } from "@/components/admin/adminUi";

import { t, tNode, type MessageDescriptor } from "@/lib/i18n";
import { MSG, SOURCE_LABEL } from "./NotifyRecipientDomainsPanel.messages";

function sourceText(source: string): string {
  const msg = (SOURCE_LABEL as Record<string, MessageDescriptor>)[source];
  return msg ? t(msg) : source;
}

const TEXTAREA_CLASS =
  "min-h-[7rem] w-full rounded-xl border border-line bg-card-2 px-3 py-2 font-mono text-xs leading-5 text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

function parseLines(text: string): string[] {
  return text.split(/[\s,;]+/).map((d) => d.trim()).filter(Boolean);
}

export function NotifyRecipientDomainsPanel() {
  const qc = useQueryClient();
  const [tenantId, setTenantId] = useState("");
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  const tenantsQ = useQuery({ queryKey: ["admin", "tenants"], queryFn: () => adminApi.adminListTenants() });
  const policyQ = useQuery({
    queryKey: ["admin", "notify-recipient-domains", tenantId],
    queryFn: () => adminApi.getNotifyRecipientDomains(tenantId),
    enabled: Boolean(tenantId),
  });

  const tenantRows = tenantsQ.data;
  useEffect(() => {
    if (!tenantId && tenantRows && tenantRows.length > 0) setTenantId(tenantRows[0].slug);
  }, [tenantRows, tenantId]);
  const stored = policyQ.data?.domains;
  // Chỉ nạp ô chữ khi đã có dữ liệu CỦA chuỗi đang chọn; đang tải / lỗi ⇒ không lưu được
  // (review UI-6: lưu lúc đó sẽ PUT `domains: []` và xoá cấu hình của chuỗi).
  const loaded = policyQ.isSuccess;
  useEffect(() => { if (stored !== undefined) setText(stored.join("\n")); }, [stored]);

  const save = useMutation({
    mutationFn: () => adminApi.setNotifyRecipientDomains(tenantId, parseLines(text)),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: () => {
      setSaved(t(MSG.saved, { entity: tenantId }));
      qc.invalidateQueries({ queryKey: ["admin", "notify-recipient-domains", tenantId] });
    },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.saveError))),
  });

  const policy = policyQ.data;
  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-notify-domains-heading">
      <h2 id="admin-notify-domains-heading" className="text-base font-semibold text-ink">
        {t(MSG.heading)}
      </h2>
      <p className="text-sm text-muted">
        {tNode(MSG.intro, { strong: (chunks) => <strong>{chunks}</strong> })}
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <Field label={t(MSG.tenant)} id="admin-notify-domains-tenant">
          <SelectInput
            id="admin-notify-domains-tenant"
            value={tenantId}
            onChange={(e) => { setTenantId(e.target.value); setSaved(""); setError(""); }}
          >
            {(tenantRows ?? []).map((tn) => (
              <option key={tn.slug} value={tn.slug}>{tn.sub_label || tn.display_name || tn.slug}</option>
            ))}
          </SelectInput>
        </Field>
      </div>
      {policyQ.isLoading && <Spinner label={t(MSG.loading)} />}
      {policyQ.isError && <ErrorNote message={adminErrorMessage(policyQ.error, t(MSG.loadError))} />}
      {policy && (
        <p className="text-xs text-muted" data-testid="notify-domains-effective">
          {policy.effective_domains.length > 0
            ? t(MSG.effective, { source: sourceText(policy.source), domains: policy.effective_domains.join(", ") })
            : sourceText(policy.source)}
        </p>
      )}
      <Field label={t(MSG.listLabel)} id="admin-notify-domains-list" hint={t(MSG.listHint)}>
        <textarea
          id="admin-notify-domains-list"
          className={TEXTAREA_CLASS}
          spellCheck={false}
          value={loaded ? text : ""}
          disabled={!loaded}
          onChange={(e) => setText(e.target.value)}
        />
      </Field>
      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}
      <div>
        <Button type="button" disabled={!tenantId || !loaded || save.isPending} onClick={() => save.mutate()}>
          {save.isPending ? t(MSG.saving) : t(MSG.save)}
        </Button>
      </div>
    </section>
  );
}
