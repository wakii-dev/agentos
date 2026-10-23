/**
 * Khối "Chạy thử" (tùy chọn) của Dạy việc (spec cowork-teach-trial-preview):
 * nút chạy thử Mode A + kết quả. Không chạy cũng kích hoạt được — nhãn nêu rõ
 * "không bắt buộc". Presentational: trạng thái + callback vào, UI ra.
 */
import { PlayCircle } from "lucide-react";

import { Button } from "@/components/ui";

import type { TrialResultView as TrialView } from "../teachTrialModel";
import { TrialResultView } from "./TrialResultView";

export function TeachTrialSection({
  trialing,
  view,
  onRun,
}: {
  trialing: boolean;
  view: TrialView | null;
  onRun: () => void;
}) {
  return (
    <div className="flex flex-col gap-2" data-testid="teach-trial">
      <Button variant="ghost" data-testid="teach-trial-run" disabled={trialing} onClick={onRun}>
        <PlayCircle className="h-4 w-4" aria-hidden="true" />
        {trialing ? "Đang chạy thử…" : "Chạy thử trên dữ liệu mẫu (không bắt buộc)"}
      </Button>
      {view && <TrialResultView view={view} />}
    </div>
  );
}
