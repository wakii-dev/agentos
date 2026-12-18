/**
 * "Muốn Oshin số chạy việc này thế nào?" (spec work-intake T-16; prototype `#run` + `#runx`, P:233, P:398).
 * Là một câu hỏi riêng (tiêu đề cấp 2, feedback BU 17/12) trong `.wi-q` của StoryForm.
 * Bấm lại chip đang chọn ⇒ bỏ chọn; đổi chip xoá chi tiết; chip có ô chi tiết ⇒ ô hiện ngay dưới và được focus.
 */
import { useEffect, useRef } from "react";
import { ReqMark } from "@/components/workIntake/FieldMarks";
import { RUN_KINDS, runDetail, runLabel } from "@/components/workIntake/workIntakeCopy";
import { defineMessages, t } from "@/lib/i18n";
import type { WorkIntakeStoryBody } from "@/lib/workIntakeTypes";

const MSG = defineMessages({
  label: { id: "work.intake.run.label", defaultMessage: "Muốn Oshin số chạy việc này thế nào?", description: "Nhãn chọn cách chạy (P:233)" },
});

export function RunModeChips({ run, onChange }: {
  run: WorkIntakeStoryBody["run_mode"];
  onChange: (run: WorkIntakeStoryBody["run_mode"]) => void;
}) {
  const detailRef = useRef<HTMLInputElement | null>(null);
  const focus = useRef(false);
  useEffect(() => {
    if (focus.current) detailRef.current?.focus();
    focus.current = false;
  });
  const detail = run.kind ? runDetail(run.kind) : null;
  return (
    <>
      <span className="wi-lab" id="wi-lab-run">{t(MSG.label)} <ReqMark /></span>
      <div className="wi-chips" id="wi-run" role="group" aria-labelledby="wi-lab-run">
        {RUN_KINDS.map((k) => (
          <button
            key={k} type="button" className="wi-chip" aria-pressed={run.kind === k}
            onClick={() => { focus.current = true; onChange({ kind: run.kind === k ? null : k, detail: "" }); }}
          >{runLabel(k)}</button>
        ))}
      </div>
      <div className="wi-wx">
        {detail && (
          <div>
            <label htmlFor="wi-runat">{detail.label}</label>
            <input
              ref={detailRef} type="text" id="wi-runat" value={run.detail} placeholder={detail.placeholder}
              onChange={(e) => onChange({ ...run, detail: e.target.value })}
            />
          </div>
        )}
      </div>
    </>
  );
}
