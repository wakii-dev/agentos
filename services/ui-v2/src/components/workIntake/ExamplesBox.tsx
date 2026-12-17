/**
 * Ví dụ mẫu theo chế độ (spec work-intake T-16; prototype `.exbox`, P:219 + `load` P:455). Ví dụ là dữ liệu
 * seed có version do BE trả (`GET /work-intake/examples`, AD-17), hiện nguyên văn (không qua `t()`). Bấm một
 * ví dụ ⇒ nạp tên việc + lời kể (reducer `LOAD_EXAMPLE`); chip của ví dụ đang nạp `aria-pressed`. Chế độ không có
 * ví dụ nào ⇒ không hiện khối.
 */
import { useQuery } from "@tanstack/react-query";
import { defineMessages, t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { WORK_INTAKE_KEYS, workIntakeApi } from "@/lib/workIntakeApi";
import type { WorkIntakeStory, WorkIntakeWorkplaceMode } from "@/lib/workIntakeTypes";

const MSG = defineMessages({
  title: { id: "work.intake.examples.title", defaultMessage: "Chưa biết viết thế nào? Xem ví dụ mẫu", description: "Tiêu đề khối ví dụ mẫu (P:219)" },
  loadError: { id: "work.intake.examples.load-error", defaultMessage: "Chưa tải được ví dụ mẫu.", description: "Lỗi tải ví dụ mẫu (GET /work-intake/examples)" },
  hint: { id: "work.intake.examples.hint", defaultMessage: "Bấm một ví dụ, toàn bộ form sẽ được điền thông tin mẫu. Anh/chị sửa trực tiếp được mọi ô của mẫu thành việc của mình, hoặc bấm \"Xoá mẫu\" để điền từ đầu.", description: "Giải thích khối ví dụ mẫu (P:219)" },
});

export interface IntakeExample {
  id: string;
  label: string;
  title: string;
  story: WorkIntakeStory;
}

/** Một mục seed ⇒ ví dụ (khoá `dept`/`title`/`story` của seed; mục thiếu ⇒ bỏ, không đoán). */
export function toExamples(items: readonly Record<string, unknown>[]): IntakeExample[] {
  return items.flatMap((item, i) => {
    const { dept, title, story } = item;
    if (typeof dept !== "string" || typeof title !== "string" || typeof story !== "object" || story === null) return [];
    const key = item.key ?? item.index ?? i;
    return [{ id: String(key), label: dept, title, story: story as WorkIntakeStory }];
  });
}

export function ExamplesBox({ mode, selected, onPick }: {
  mode: WorkIntakeWorkplaceMode;
  selected: string | null;
  onPick: (example: IntakeExample) => void;
}) {
  const q = useQuery({ queryKey: WORK_INTAKE_KEYS.examples(mode), queryFn: () => workIntakeApi.examples(mode), staleTime: 30 * 60 * 1000 });
  const examples = toExamples(q.data?.items ?? []);
  // Chế độ chưa có ví dụ seed (Tiêm chủng, Lab) ⇒ ẩn cả khối, không hiện khung trống.
  if (q.isSuccess && examples.length === 0) return null;
  return (
    <div className="wi-exbox" role="group" aria-labelledby="wi-exlab">
      <b id="wi-exlab">{t(MSG.title)}</b>
      <span>{t(MSG.hint)}</span>
      <div className="wi-chips">
        {examples.map((ex) => (
          <button key={ex.id} type="button" className="wi-chip" aria-pressed={ex.id === selected} onClick={() => onPick(ex)}>
            {ex.label}
          </button>
        ))}
      </div>
      {q.isError && <p className="wi-note" role="alert" style={{ margin: 0 }}>{formatApiError(q.error, t(MSG.loadError))}</p>}
    </div>
  );
}
