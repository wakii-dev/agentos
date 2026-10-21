/**
 * "Loại thao tác" của bản ghi một bước máy (TD-0674, hợp đồng C-1): Chỉ đọc chạy không
 * hỏi; Ghi dừng hỏi xác nhận trước khi gửi trên máy. Bản ghi chưa phân loại (`null`)
 * hiện là Ghi — an toàn (fail-closed), người dạy đổi sang Chỉ đọc nếu đúng.
 *
 * Trình bày thuần — giá trị và hành động đến qua props (`useTeachDeviceSteps`).
 */
import { ErrorNote, Spinner } from "@/components/ui";
import { effectiveEffect } from "@/components/teach/teachDeviceModel";
import type { RecordingEffect, TeachStepRecording } from "@/lib/deviceStepApi";

const OPTIONS: ReadonlyArray<{ value: RecordingEffect; label: string }> = [
  { value: "read", label: "Chỉ đọc (tải về / tra cứu) — chạy không hỏi" },
  { value: "write", label: "Ghi (gửi / nộp dữ liệu) — hỏi xác nhận trước khi gửi" },
];

export function TeachDeviceEffectField({
  idBase, recording, saving, error, onChange,
}: {
  idBase: string;
  recording: TeachStepRecording;
  saving: boolean;
  error: string | null;
  onChange: (effect: RecordingEffect) => void;
}) {
  const current = effectiveEffect(recording);
  const unclassified = recording.effect !== "read" && recording.effect !== "write";

  return (
    <fieldset className="mt-3 flex flex-col gap-1.5" disabled={saving} aria-busy={saving}>
      <legend className="text-xs font-semibold uppercase tracking-wide text-muted">Loại thao tác</legend>
      {OPTIONS.map((option) => {
        const inputId = `${idBase}-effect-${option.value}`;
        return (
          <label key={option.value} htmlFor={inputId} className="flex cursor-pointer items-center gap-2 text-sm text-ink">
            <input
              id={inputId}
              type="radio"
              name={`${idBase}-effect`}
              value={option.value}
              checked={current === option.value}
              onChange={() => onChange(option.value)}
              className="accent-accent"
            />
            {option.label}
          </label>
        );
      })}
      {unclassified && <p className="text-xs text-muted">Chưa phân loại — coi là Ghi (an toàn).</p>}
      {saving && <Spinner label="Đang lưu loại thao tác…" />}
      {error && <ErrorNote message={error} />}
    </fieldset>
  );
}
