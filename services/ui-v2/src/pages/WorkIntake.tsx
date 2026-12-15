/**
 * "Đăng ký Oshin số" — trang của luồng kể việc (spec work-intake T-22, §FE IA): `/work-intake` (Tổng quan),
 * `/work-intake/new` và `/work-intake/:id/{story,questions,six-clear}`. Chỉ đọc `:id` từ URL rồi giao cho
 * `WorkIntakeShell` (T-16..T-18); khung bậc `bleed` (lib/pageWidth.ts, AD-13). Nạp lười từ App.tsx để
 * stylesheet scoped + font của trang không vào chunk chính.
 */
import { useParams } from "react-router-dom";
import { WorkIntakeShell, type WorkIntakeView } from "@/components/workIntake/WorkIntakeShell";

export function WorkIntakePage({ view }: { view: WorkIntakeView }) {
  const { id } = useParams<{ id: string }>();
  return <WorkIntakeShell view={view} intakeId={id ?? null} />;
}
