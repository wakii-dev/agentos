/**
 * Một bước "làm trên máy" (spec `tax-reconciliation-onboarding` R-3 · R-4): ghi trên
 * Cowork, "Đã ghi: N bước", dùng lại bản ghi của bước khác, sửa tham số cố định.
 *
 * Trình bày thuần — dữ liệu và hành động đến từ `useTeachDeviceSteps` qua props, state
 * bền nằm trong `teachReducer` (rules §3.4). Hai ô nhập "tạm" (chọn bản ghi, tên tham
 * số mới) là form không điều khiển: giá trị chỉ được đọc lúc bấm nút.
 */
import { useState, type FormEvent } from "react";
import { Copy, Laptop, Link2, Video } from "lucide-react";
import { Badge, Button, Field, Spinner, TextInput } from "@/components/ui";
import { coworkRecordLink, type RecordingEffect } from "@/lib/deviceStepApi";
import { TeachDeviceEffectField } from "@/components/teach/TeachDeviceEffectField";
import { effectiveParams, type DeviceStepView, type ReusableRecording } from "@/components/teach/teachDeviceModel";

export interface TeachDeviceStepCardProps {
  index: number;
  step: DeviceStepView;
  sessionId: string;
  reusable: ReusableRecording[];
  recordOpen: boolean;
  busy: boolean;
  edits: Record<string, string> | undefined;
  onOpenRecord: () => void;
  onCloseRecord: () => void;
  onAttach: (recordingId: string) => void;
  onEditParam: (name: string, value: string) => void;
  onDiscardParams: () => void;
  onSaveParams: (params: Record<string, string>) => void;
  /** Đang lưu loại thao tác của bản ghi đang gắn (TD-0674). */
  effectSaving: boolean;
  effectError: string | null;
  onSetEffect: (effect: RecordingEffect) => void;
}

export function TeachDeviceStepCard(props: TeachDeviceStepCardProps) {
  const { index, step, sessionId, reusable, recordOpen, busy, edits } = props;
  const [copied, setCopied] = useState(false);
  const params = effectiveParams(step, edits);
  const dirty = edits !== undefined && Object.keys(edits).length > 0;
  const idBase = `device-step-${index}`;
  const link = coworkRecordLink({
    teach_session_id: sessionId, step_key: step.stepKey, start_url: step.targetUrl, label: step.name,
  });

  const copy = async () => {
    try {
      await navigator.clipboard?.writeText(link);
      setCopied(true);
    } catch {
      setCopied(false); // không có quyền clipboard: mã vẫn hiện nguyên văn để tự copy
    }
  };

  const submitAttach = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const value = String(new FormData(event.currentTarget).get("recording") ?? "");
    if (value) props.onAttach(value);
  };

  const submitNewParam = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const name = String(new FormData(event.currentTarget).get("param") ?? "").trim();
    if (name && !(name in params)) props.onEditParam(name, "");
    event.currentTarget.reset();
  };

  return (
    <li className="rounded-xl border border-line bg-card-2 px-3 py-3" data-testid="device-step">
      <div className="flex items-center gap-2">
        <Laptop className="h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
        <h3 className="min-w-0 truncate text-sm font-medium text-ink">{step.name || "Bước chưa đặt tên"}</h3>
        <Badge className={`ml-auto shrink-0 ${step.recording ? "bg-status-ok-bg text-status-ok" : "bg-status-warn-bg text-status-warn"}`}>
          {step.recording ? `Đã ghi: ${step.recording.step_count} bước` : "Chưa ghi"}
        </Badge>
      </div>
      {step.recording && !step.recording.recorded_here && (
        <p className="mt-1 text-xs text-muted">Dùng lại bản ghi “{step.recording.name || step.recording.recording_id}”.</p>
      )}
      {step.recording && (
        <TeachDeviceEffectField
          idBase={idBase}
          recording={step.recording}
          saving={props.effectSaving}
          error={props.effectError}
          onChange={props.onSetEffect}
        />
      )}

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button variant="ghost" onClick={recordOpen ? props.onCloseRecord : props.onOpenRecord} aria-expanded={recordOpen}>
          <Video className="h-4 w-4" aria-hidden="true" /> {step.recording ? "Ghi lại trên Cowork" : "Ghi trên Cowork"}
        </Button>
        {busy && <Spinner label="Đang lưu…" />}
      </div>

      {recordOpen && (
        <div className="mt-3 flex flex-col gap-2 rounded-xl border border-accent/30 bg-card px-3 py-3" role="region" aria-label="Hướng dẫn ghi trên Cowork">
          <p className="text-sm leading-6 text-ink">
            Mở app Cowork trên máy của bạn để ghi bước này: Cowork mở một tab mới, bạn làm như thường ngày
            {step.submitsForm
              ? <> (mở trang, đăng nhập, điền và gửi biểu mẫu, rồi giữ <b>Alt</b> và bấm vào ô kết quả — mã/thông báo trả về — để máy đọc lại)</>
              : " (mở trang, đăng nhập, tải file)"}{" "}
            rồi bấm <b>Dừng</b>. Bản ghi tự gắn vào bước.
          </p>
          {/* Scheme NGOÀI (`rai-cowork://`, app Cowork) — anchor thường, không phải điều hướng
              trong app (rules §3.7). Không mở được app ⇒ mã bên dưới để dán tay. */}
          <a className="text-sm font-semibold text-accent underline" href={link}>Mở Cowork để ghi</a>
          <Field label="Hoặc dán mã này vào Cowork" id={`${idBase}-code`}>
            <TextInput id={`${idBase}-code`} readOnly value={link} onFocus={(e) => e.currentTarget.select()} />
          </Field>
          <div className="flex items-center gap-2">
            <Button variant="ghost" onClick={copy}><Copy className="h-4 w-4" aria-hidden="true" /> Copy mã</Button>
            {copied && <span className="text-xs text-status-ok" role="status">Đã copy</span>}
          </div>
          <Spinner label="Đang chờ bản ghi từ Cowork…" />
        </div>
      )}

      <div className="mt-3 flex flex-col gap-2">
        <p className="text-xs font-semibold uppercase tracking-wide text-muted">Tham số cố định của bước</p>
        {Object.keys(params).length === 0 && (
          <p className="text-xs text-muted">Chưa có — thêm nếu bước này khác các bước khác ở một giá trị (vd một mã).</p>
        )}
        {Object.entries(params).map(([name, value]) => (
          <Field key={name} label={name} id={`${idBase}-param-${name}`}>
            <TextInput
              id={`${idBase}-param-${name}`}
              value={value}
              onChange={(e) => props.onEditParam(name, e.target.value)}
            />
          </Field>
        ))}
        <form className="flex items-end gap-2" onSubmit={submitNewParam}>
          <Field label="Thêm tham số" id={`${idBase}-new-param`}>
            <TextInput id={`${idBase}-new-param`} name="param" maxLength={64} placeholder="tên tham số" />
          </Field>
          <Button type="submit" variant="ghost">Thêm</Button>
        </form>
        {dirty && (
          <div className="flex items-center gap-2">
            <Button onClick={() => props.onSaveParams(params)} disabled={busy}>Lưu tham số</Button>
            <Button variant="ghost" onClick={props.onDiscardParams} disabled={busy}>Bỏ thay đổi</Button>
          </div>
        )}
      </div>

      {reusable.length > 0 && (
        <form className="mt-3 flex items-end gap-2" onSubmit={submitAttach}>
          <div className="flex min-w-0 flex-1 flex-col gap-1.5">
            <label htmlFor={`${idBase}-reuse`} className="text-sm font-medium text-ink">Dùng lại bản ghi có sẵn</label>
            <select
              id={`${idBase}-reuse`}
              name="recording"
              className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              {reusable.map((rec) => <option key={rec.recordingId} value={rec.recordingId}>{rec.label}</option>)}
            </select>
          </div>
          <Button type="submit" variant="ghost" disabled={busy}>
            <Link2 className="h-4 w-4" aria-hidden="true" /> Dùng cho bước này
          </Button>
        </form>
      )}
    </li>
  );
}
