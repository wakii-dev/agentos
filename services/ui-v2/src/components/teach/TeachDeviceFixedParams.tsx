/**
 * "Tham số cố định của bước" + "Dùng lại bản ghi có sẵn" — tách khỏi `TeachDeviceStepCard`
 * (ngân sách 300 LOC, §6.2). Trình bày thuần: giá trị và hành động qua props; hai ô nhập
 * "tạm" (tên tham số mới, bản ghi chọn lại) là form không điều khiển, chỉ đọc lúc bấm nút.
 */
import { type FormEvent } from "react";
import { Link2 } from "lucide-react";
import { Button, Field, TextInput } from "@/components/ui";
import type { ReusableRecording } from "@/components/teach/teachDeviceModel";

export function TeachDeviceFixedParams({
  idBase, params, dirty, busy, onEditParam, onSaveParams, onDiscardParams,
}: {
  idBase: string;
  params: Record<string, string>;
  dirty: boolean;
  busy: boolean;
  onEditParam: (name: string, value: string) => void;
  onSaveParams: (params: Record<string, string>) => void;
  onDiscardParams: () => void;
}) {
  const submitNewParam = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const name = String(new FormData(event.currentTarget).get("param") ?? "").trim();
    if (name && !(name in params)) onEditParam(name, "");
    event.currentTarget.reset();
  };

  return (
    <div className="mt-3 flex flex-col gap-2">
      <p className="text-xs font-semibold uppercase tracking-wide text-muted">Tham số cố định của bước</p>
      {Object.keys(params).length === 0 && (
        <p className="text-xs text-muted">Chưa có — thêm nếu bước này khác các bước khác ở một giá trị (vd một mã).</p>
      )}
      {Object.entries(params).map(([name, value]) => (
        <Field key={name} label={name} id={`${idBase}-param-${name}`}>
          <TextInput id={`${idBase}-param-${name}`} value={value} onChange={(e) => onEditParam(name, e.target.value)} />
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
          <Button onClick={() => onSaveParams(params)} disabled={busy}>Lưu tham số</Button>
          <Button variant="ghost" onClick={onDiscardParams} disabled={busy}>Bỏ thay đổi</Button>
        </div>
      )}
    </div>
  );
}

export function TeachDeviceReuse({
  idBase, reusable, busy, onAttach,
}: { idBase: string; reusable: ReusableRecording[]; busy: boolean; onAttach: (recordingId: string) => void }) {
  if (reusable.length === 0) return null;
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const value = String(new FormData(event.currentTarget).get("recording") ?? "");
    if (value) onAttach(value);
  };
  return (
    <form className="mt-3 flex items-end gap-2" onSubmit={submit}>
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
  );
}
