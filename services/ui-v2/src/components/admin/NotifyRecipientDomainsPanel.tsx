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

const SOURCE_LABEL: Record<string, string> = {
  tenant: "Do quản trị viên đặt",
  tenant_users: "Mặc định: miền email của người dùng trong chuỗi",
  unknown: "Chưa có miền nào — không gửi cho người nhận thêm",
};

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
      setSaved(`Đã lưu miền email được nhận thông báo cho chuỗi ${tenantId}.`);
      qc.invalidateQueries({ queryKey: ["admin", "notify-recipient-domains", tenantId] });
    },
    onError: (e) => setError(adminErrorMessage(e, "Không lưu được danh sách miền email.")),
  });

  const policy = policyQ.data;
  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-notify-domains-heading">
      <h2 id="admin-notify-domains-heading" className="text-base font-semibold text-ink">
        Miền email được nhận thông báo
      </h2>
      <p className="text-sm text-muted">
        Kết quả ca làm luôn gửi cho chính chủ. Người nhận <strong>thêm</strong> chỉ được đề xuất, lưu và gửi
        khi địa chỉ thuộc một miền dưới đây (kể cả miền con). Để trống để dùng mặc định.
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Chuỗi (tenant)" id="admin-notify-domains-tenant">
          <SelectInput
            id="admin-notify-domains-tenant"
            value={tenantId}
            onChange={(e) => { setTenantId(e.target.value); setSaved(""); setError(""); }}
          >
            {(tenantRows ?? []).map((t) => (
              <option key={t.slug} value={t.slug}>{t.sub_label || t.display_name || t.slug}</option>
            ))}
          </SelectInput>
        </Field>
      </div>
      {policyQ.isLoading && <Spinner label="Đang tải danh sách miền…" />}
      {policyQ.isError && <ErrorNote message={adminErrorMessage(policyQ.error, "Không tải được danh sách miền.")} />}
      {policy && (
        <p className="text-xs text-muted" data-testid="notify-domains-effective">
          {SOURCE_LABEL[policy.source] ?? policy.source}
          {policy.effective_domains.length > 0 && `: ${policy.effective_domains.join(", ")}`}
        </p>
      )}
      <Field label="Miền email (mỗi dòng một miền)" id="admin-notify-domains-list" hint="Ví dụ: fpt.com">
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
          {save.isPending ? "Đang lưu…" : "Lưu danh sách miền"}
        </Button>
      </div>
    </section>
  );
}
