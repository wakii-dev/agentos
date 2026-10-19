import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Trash2, KeyRound } from "lucide-react";
import { api } from "@/lib/api";
import { Card, Field, TextInput, Button, ErrorNote, Badge, Spinner } from "@/components/ui";
import { RecordingStudio } from "@/components/wizard/RecordingStudio";
import type { TaughtRecording, WizardFiles } from "@/components/wizard/wizardTypes";

/**
 * Bước 1 — Cung cấp thông tin (progressive teach).
 * Tên + mô tả (tạo session qua from-requirement, on-demand). Một ô "Dạy portal" tùy chọn:
 * bấm → luồng ghi (full-screen) với source_key provisional + team_session_id; Dừng ghi →
 * hiện cổng vừa dạy + ô dạy TIẾP (nhiều portal). Kèm ô upload file-runtime + file kết quả.
 * Mọi upload/record bind vào session; không dạy portal nào → coi như không có portal.
 */
export function WizardEntry({ onCreated }: { onCreated: (sessionId: string, files: WizardFiles) => void }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [usesExcel, setUsesExcel] = useState<boolean | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [portals, setPortals] = useState<TaughtRecording[]>([]);
  const [inputs, setInputs] = useState<File[]>([]);
  const [expected, setExpected] = useState<File | null>(null);
  const [teaching, setTeaching] = useState<{ sourceKey: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const infoReady = name.trim() !== "" && usesExcel !== null
    && (usesExcel || description.trim() !== "");

  /** Tạo session một lần (on-demand) từ tên + mô tả. Trả session_id. */
  const ensure = useMutation({
    mutationFn: async (): Promise<string> => {
      if (sessionId) return sessionId;
      const form = new FormData();
      form.set("name", name.trim());
      form.set("description", usesExcel ? name.trim() : description.trim());
      const r = await api.fromRequirement(form);
      const env = (r.data ?? r) as Record<string, unknown>;
      const sid = (env.session_id as string) || (env.id as string);
      if (!sid) throw new Error("no session_id");
      setSessionId(sid);
      return sid;
    },
  });

  const startTeach = async () => {
    setErr(null);
    try {
      await ensure.mutateAsync();
      setTeaching({ sourceKey: `src${portals.length + 1}` });
    } catch {
      setErr("Không tạo được phiên (cần LLM backend + tên/mô tả). Thử lại.");
    }
  };

  const cont = useMutation({
    mutationFn: async () => {
      const sid = await ensure.mutateAsync();
      if (usesExcel) {
        for (let i = 0; i < inputs.length; i++) await uploadAndDetect(sid, inputs[i], `upload_${i + 1}`);
        if (expected) await uploadAndDetect(sid, expected, "expected");
      }
      return sid;
    },
    onSuccess: (sid) => onCreated(sid, {
      inputs: usesExcel ? inputs : [],
      expected: usesExcel ? expected : null,
      hasPortal: portals.length > 0,
      recordings: portals,
    }),
  });

  // ── Luồng ghi (full-screen) ─────────────────────────────────────────────────
  if (teaching && sessionId) {
    return (
      <RecordingStudio
        skillId={teaching.sourceKey}
        teamSessionId={sessionId}
        onStopped={(rid, meta) => {
          const label = (meta?.targetUrl || "").replace(/^https?:\/\//, "") || `Cổng ${portals.length + 1}`;
          setPortals((p) => [...p, { sourceKey: teaching.sourceKey, recordingId: rid, name: label }]);
          setTeaching(null);
        }}
        onExit={() => setTeaching(null)}
      />
    );
  }

  return (
    <Card>
      <div className="flex flex-col gap-5">
        <Field id="wf-name" label="Đặt tên cho quy trình">
          <TextInput id="wf-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="VD: Đối soát doanh thu ZaloPay hằng ngày" />
        </Field>
        <fieldset className="flex flex-col gap-2">
          <legend className="text-sm font-medium text-ink">Bạn có thao tác với file excel không?</legend>
          <div className="flex gap-5">
            {([{ value: true, label: "Có" }, { value: false, label: "Không" }] as const).map(({ value, label }) => (
              <label key={label} className="flex cursor-pointer items-center gap-2 text-sm text-ink">
                <input
                  type="radio"
                  name="uses-excel"
                  checked={usesExcel === value}
                  onChange={() => setUsesExcel(value)}
                  className="accent-accent"
                />
                {label}
              </label>
            ))}
          </div>
        </fieldset>
        {usesExcel === false && <Field id="wf-desc" label="Mô tả việc cần làm" hint="Mô tả bằng lời để nhân viên số hiểu công việc.">
          <textarea
            id="wf-desc" rows={3} value={description} onChange={(e) => setDescription(e.target.value)}
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink placeholder:text-muted focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            placeholder="VD: Mỗi ngày tải file giao dịch từ cổng, đối chiếu với sổ nội bộ, xuất báo cáo lệch theo cửa hàng."
          />
        </Field>}

        {/* Dạy portal — progressive */}
        {usesExcel !== null && <div className="flex flex-col gap-3">
          {portals.map((p, i) => (
            <div key={p.sourceKey} className="rounded-xl border border-line bg-card-2 p-4">
              <div className="flex items-center gap-2">
                <Badge className="bg-status-ok-bg text-status-ok">Đã dạy</Badge>
                <span className="font-medium text-ink">{p.name}</span>
              </div>
              <p className="mt-2 text-xs text-muted">
                Cổng #{i + 1} — dữ liệu sẽ được lấy trực tiếp từ portal này khi chạy thử, dùng làm
                dữ liệu mẫu để dựng và kiểm chứng. Không cần tải file mẫu cho cổng.
              </p>
            </div>
          ))}

          <div className="rounded-xl border border-dashed border-line bg-card-2 p-4">
            <div className="flex items-start gap-3">
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-status-info-bg text-accent">
                <KeyRound className="h-5 w-5" aria-hidden="true" />
              </span>
              <div className="flex-1">
                <p className="text-sm font-semibold text-ink">
                  {portals.length === 0
                    ? "Nếu cần thao tác với portal, hãy dạy mình cách bạn làm hằng ngày"
                    : "Nếu còn portal khác cần thao tác, tiếp tục dạy cho mình nhé"}
                </p>
                <p className="mt-0.5 text-xs text-muted">
                  Bạn mở cổng và tải báo cáo như thường lệ — mình nhìn và học theo. Không có portal thì bỏ qua.
                </p>
                <div className="mt-3">
                  <Button
                    variant="ghost"
                    disabled={!infoReady || ensure.isPending}
                    title={infoReady ? undefined : "Hoàn tất thông tin trước"}
                    onClick={startTeach}
                  >
                    {ensure.isPending ? "Đang chuẩn bị…" : portals.length === 0 ? "Bắt đầu dạy →" : "Dạy thêm cổng →"}
                  </Button>
                </div>
              </div>
            </div>
          </div>
        </div>}

        {/* Upload nguồn runtime + kết quả mong muốn */}
        {usesExcel === true && <div className="grid gap-4 sm:grid-cols-2">
          <SampleUpload
            id="wf-inputs"
            label="📥 File bạn tự tải lên mỗi ca làm (không lấy từ portal)"
            hint="Chọn được nhiều file."
            multiple
            filename={inputs.map((f) => f.name).join(", ")}
            onPickMulti={(fs) => setInputs(fs)}
          />
          <SampleUpload
            id="wf-expected"
            label="🎯 Kết quả đầu ra mong muốn"
            hint="Đây PHẢI là kết quả ĐÚNG, tính chính xác từ chính dữ liệu mẫu đầu vào bạn cung cấp (kể cả dữ liệu lấy từ portal) — dùng để đối chiếu khi kiểm chứng."
            filename={expected?.name}
            onPick={(f) => setExpected(f)}
          />
        </div>}

        {(err || cont.isError) && <ErrorNote message={err ?? "Không tiếp tục được. Kiểm tra dữ liệu rồi thử lại."} />}

        <div className="flex items-center justify-end gap-3">
          {cont.isPending && <Spinner label="Đang lưu…" />}
          <Button
            disabled={!infoReady || cont.isPending || ensure.isPending}
            title={infoReady ? undefined : "Hoàn tất thông tin trước"}
            onClick={() => cont.mutate()}
          >
            Tiếp tục →
          </Button>
        </div>
      </div>
    </Card>
  );
}

/** Upload 1 file mẫu + phát hiện cột (persist theo slot cho bước 2 đọc lại). */
async function uploadAndDetect(sid: string, file: File, slot: string): Promise<void> {
  const up = new FormData();
  up.set("file", file);
  up.set("session_id", sid);
  up.set("input_name", slot);
  up.set("content_kind", "table");
  await api.uploadSample(up);

  const sc = new FormData();
  sc.set("file", file);
  sc.set("input_name", slot);
  sc.set("slot_id", slot);
  await api.sampleColumns(sid, sc);
}

function SampleUpload({
  id, label, hint, multiple, filename, onPick, onPickMulti,
}: {
  id: string;
  label: string;
  hint: string;
  multiple?: boolean;
  filename?: string;
  onPick?: (file: File | null) => void;
  onPickMulti?: (files: File[]) => void;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium text-ink">{label}</label>
      <label
        htmlFor={id}
        className="flex cursor-pointer items-center gap-2 rounded-xl border border-dashed border-line bg-card px-3 py-2 text-sm text-muted transition hover:border-accent focus-within:ring-2 focus-within:ring-accent"
      >
        <span className="truncate">{filename || "Kéo thả hoặc bấm để chọn file (.xlsx/.csv)"}</span>
        {filename && onPick && (
          <button
            type="button"
            aria-label="Bỏ file"
            className="ml-auto text-muted hover:text-status-err"
            onClick={(e) => { e.preventDefault(); onPick(null); }}
          >
            <Trash2 className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
        <input
          id={id}
          type="file"
          accept=".xlsx,.xls,.csv,.tsv"
          multiple={multiple}
          className="sr-only"
          onChange={(e) => {
            const fs = Array.from(e.target.files ?? []);
            if (onPickMulti) onPickMulti(fs);
            else onPick?.(fs[0] ?? null);
          }}
        />
      </label>
      <p className="text-xs text-muted">{hint}</p>
    </div>
  );
}
