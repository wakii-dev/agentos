/**
 * Biểu mẫu thêm nguồn đồng bộ (spec kb-policy-chatbot R-19 · T-16).
 *
 * Cấu hình connector sửa trực tiếp bằng JSON: "thêm hệ thống mới = thêm cấu hình,
 * không viết code" (ADR-0055 §1). FE chỉ kiểm tra JSON có parse được; LUẬT là của
 * backend (JSON Schema ở `knowledge/connectors/config_schema.py`) — một cổng duy
 * nhất, không nhân bản. Thông điệp 422 theo từng trường được in ngay cạnh ô nhập.
 *
 * Bí mật KHÔNG nằm trong cấu hình: `auth.credential_ref` là khoá vault, và giá trị
 * bí mật nhập ở ô riêng bên dưới, gửi qua `PUT /kb/sources/{id}/credential` sau khi
 * nguồn đã tạo (chỉ đi một chiều, không bao giờ đọc lại được).
 */
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { kbSourceApi, parseFieldErrors, syncErrorMessage, type KbSourceFieldErrors } from "@/lib/kbSourceApi";
import type { KbConnectorAuthKind, KbConnectorConfig, KbScopeOption } from "@/lib/kbSourceTypes";
import { Button, Card, ErrorNote, Field, TextInput } from "@/components/ui";

/** Mẫu cấu hình REST đã khớp JSON Schema — người dùng chỉ sửa chỗ cần. */
export function sampleConfig(scopeId: number | null): KbConnectorConfig {
  return {
    base_url: "https://qms.example.com/api",
    auth: { kind: "none" },
    list: { path: "/documents", method: "GET", items_path: "data.items" },
    pagination: { kind: "page", page_param: "page", size_param: "size", page_size: 100, start_page: 1 },
    updated_since: { param: "updatedSince", format: "iso8601" },
    mapping: {
      external_id: "id",
      title: "name",
      download_url: "fileUrl",
      content_type: "mimeType",
      updated_at: "modifiedAt",
      external_version: "revision",
      deleted: "isDeleted",
      doc_code: "code",
      effective_from: "effectiveFrom",
    },
    defaults: { scope_ids: scopeId ? [scopeId] : [], audience: [{ kind: "all" }], collection_name: "policy" },
    schedule_interval_minutes: 1440,
  };
}

const AUTH_KINDS: { value: KbConnectorAuthKind; label: string }[] = [
  { value: "none", label: "Không xác thực" },
  { value: "bearer", label: "Bearer token" },
  { value: "api_key_header", label: "API key (header)" },
  { value: "basic", label: "Basic (user + mật khẩu)" },
];

const TEXTAREA_CLASS =
  "min-h-[18rem] w-full rounded-xl border border-line bg-card-2 px-3 py-2 font-mono text-xs leading-5 text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

export function SourceCreateForm({ scopes, onCreated }: { scopes: KbScopeOption[]; onCreated?: () => void }) {
  const qc = useQueryClient();
  const firstScope = scopes[0]?.id ?? null;
  const [name, setName] = useState("");
  const [configText, setConfigText] = useState(() => JSON.stringify(sampleConfig(firstScope), null, 2));
  const [schedule, setSchedule] = useState("");
  const [authKind, setAuthKind] = useState<KbConnectorAuthKind>("none");
  const [secret, setSecret] = useState("");
  const [formError, setFormError] = useState("");
  const [fieldErrors, setFieldErrors] = useState<KbSourceFieldErrors>({});
  // Phạm vi nạp bằng query nên lần render đầu chưa có. Khi danh sách về, mẫu cấu
  // hình được điền lại — NHƯNG chỉ khi người dùng chưa sửa ô JSON, để không bao
  // giờ ghi đè nội dung họ đang gõ.
  const touched = useRef(false);
  useEffect(() => {
    if (!touched.current && firstScope !== null) {
      setConfigText(JSON.stringify(sampleConfig(firstScope), null, 2));
    }
  }, [firstScope]);

  const create = useMutation({
    mutationFn: async () => {
      const config = JSON.parse(configText) as KbConnectorConfig;
      const source = await kbSourceApi.createSource({
        name: name.trim(), kind: "connector", config,
        schedule: schedule.trim() || null,
      });
      // Bí mật lưu SAU khi có id (khoá vault gắn với id nguồn). Nguồn đã tạo rồi,
      // nên lỗi ở bước này không làm mất cấu hình — người dùng lưu lại được sau.
      if (authKind !== "none" && secret.trim()) {
        await kbSourceApi.setCredential(source.id, authKind, secret.trim());
      }
      return source;
    },
    onSuccess: () => {
      setName("");
      setSecret("");
      setFieldErrors({});
      setFormError("");
      qc.invalidateQueries({ queryKey: ["kb", "sources"] });
      onCreated?.();
    },
    onError: (error) => {
      const fields = parseFieldErrors(error);
      setFieldErrors(fields ?? {});
      setFormError(fields ? "" : syncErrorMessage(error));
    },
  });

  const submit = () => {
    setFormError("");
    setFieldErrors({});
    if (!name.trim()) {
      setFormError("Nhập tên nguồn (ví dụ: QMS — quy định nội bộ).");
      return;
    }
    try {
      JSON.parse(configText);
    } catch {
      // Chữ lỗi của `JSON.parse` là tiếng Anh của engine JS — không render thô (TD-0414).
      setFormError("Cấu hình chưa phải JSON hợp lệ — kiểm tra dấu ngoặc, dấu phẩy và dấu nháy kép.");
      return;
    }
    if (authKind !== "none" && !secret.trim()) {
      setFormError("Chọn cách xác thực thì phải nhập giá trị bí mật (sẽ được mã hoá trong vault).");
      return;
    }
    create.mutate();
  };

  return (
    <Card>
      <h3 className="text-base font-semibold text-ink">Thêm nguồn đồng bộ</h3>
      <p className="mt-1 text-sm leading-6 text-muted">
        Khai endpoint, phân trang, tham số <code>updated_since</code> và ánh xạ trường. Thêm hệ thống
        mới chỉ cần thêm cấu hình — không cần viết mã.
      </p>
      <form
        className="mt-4 flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Tên nguồn" id="kb-source-name" hint="Hiện trong danh sách nguồn.">
            <TextInput id="kb-source-name" value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field
            label="Lịch đồng bộ (ghi chú)"
            id="kb-source-schedule"
            hint="Chỉ để ghi chú. Hiện đồng bộ bằng nút “Đồng bộ ngay”."
          >
            <TextInput
              id="kb-source-schedule"
              value={schedule}
              placeholder="0 2 * * *"
              onChange={(e) => setSchedule(e.target.value)}
            />
          </Field>
        </div>

        <Field
          label="Cấu hình connector (JSON)"
          id="kb-source-config"
          hint="Phạm vi áp dụng mặc định nằm ở defaults.scope_ids — văn bản không khai phạm vi sẽ không được dùng."
        >
          <textarea
            id="kb-source-config"
            className={TEXTAREA_CLASS}
            spellCheck={false}
            value={configText}
            onChange={(e) => {
              touched.current = true;
              setConfigText(e.target.value);
            }}
            aria-invalid={Object.keys(fieldErrors).length > 0}
            aria-describedby={Object.keys(fieldErrors).length > 0 ? "kb-source-config-errors" : undefined}
          />
        </Field>

        {!!Object.keys(fieldErrors).length && (
          <ul id="kb-source-config-errors" className="flex flex-col gap-1" role="alert">
            {Object.entries(fieldErrors).map(([field, message]) => (
              <li key={field} className="text-sm text-status-err">
                {field === "_" ? message : <><code>{field}</code>: {message}</>}
              </li>
            ))}
          </ul>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Cách xác thực" id="kb-source-auth" hint="Khớp với auth.kind trong cấu hình.">
            <select
              id="kb-source-auth"
              className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
              value={authKind}
              onChange={(e) => setAuthKind(e.target.value as KbConnectorAuthKind)}
            >
              {AUTH_KINDS.map((a) => (
                <option key={a.value} value={a.value}>{a.label}</option>
              ))}
            </select>
          </Field>
          {authKind !== "none" && (
            <Field
              label="Giá trị bí mật"
              id="kb-source-secret"
              hint="Được mã hoá trong vault; chỉ gửi một lần và không bao giờ đọc lại được."
            >
              <TextInput
                id="kb-source-secret"
                type="password"
                autoComplete="off"
                value={secret}
                onChange={(e) => setSecret(e.target.value)}
              />
            </Field>
          )}
        </div>

        {formError && <ErrorNote message={formError} />}
        <Button type="submit" disabled={create.isPending} className="self-start">
          <Plus className="h-4 w-4" aria-hidden="true" />
          {create.isPending ? "Đang lưu…" : "Thêm nguồn"}
        </Button>
      </form>
    </Card>
  );
}
