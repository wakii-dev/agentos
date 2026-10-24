/**
 * "Chạy thử bước này" + kết quả (spec `teach-recorded-workflow-e2e` R-6 · R-10 · D-6).
 *
 * Một lần chạy thử là job máy `replay_test` — KHÔNG tạo lượt chạy. Kết quả đọc từ server
 * (`GET /devices/test-replays/{id}`), hỏi lại khi còn `pending`; KHÔNG ĐẠT ⇒ kèm ảnh chụp màn hình
 * ở bước lỗi (`TeachTestScreenshot`); sự kiện `test_replay.done`
 * đổi phán quyết trong reducer ⇒ khoá query đổi ⇒ đọc lại ngay. Mọi thứ hiển thị là dữ liệu
 * SERVER (diff tất định, 5 dòng xem trước, `stale`) — FE không tự chấm đạt/không đạt.
 *
 * Bước GHI: lần thử dừng TRƯỚC điểm gửi (không bao giờ gửi) — nói rõ trước khi bấm, vì
 * "Loại thao tác" quyết định lần thử đi tới đâu (TD-0931).
 */
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, FlaskConical, TriangleAlert } from "lucide-react";
import { Badge, Button, ErrorNote, Spinner } from "@/components/ui";
import {
  deviceTestReplayApi, failReasonLabel, failureCodeLabel, TEST_REPLAY_POLL_MS, type DeviceTestReplay,
} from "@/lib/deviceTestReplayApi";
import type { RecordingEffect } from "@/lib/deviceStepApi";
import type { TeachDeviceTestRef } from "@/components/teach/teachDeviceReducer";
import { TeachTestScreenshot } from "@/components/teach/TeachTestScreenshot";

function diffLines(replay: DeviceTestReplay): string[] {
  const diff = replay.diff;
  if (!diff) return [];
  const lines: string[] = [];
  if (diff.required_columns && diff.required_columns.ok === false) {
    lines.push(`Thiếu cột kỳ vọng: ${(diff.required_columns.missing ?? []).join(", ") || "—"}`);
  }
  if (diff.file_kind && diff.file_kind.ok === false) {
    lines.push(`Loại file: kỳ vọng ${diff.file_kind.expected ?? "—"}, thực tế ${diff.file_kind.actual ?? "không có file"}`);
  }
  if (diff.row_count && diff.row_count.ok === false) {
    const { min, max, actual } = diff.row_count;
    lines.push(`Số dòng ${actual ?? 0} ngoài khoảng ${min ?? "…"}–${max ?? "…"}`);
  }
  if (diff.account_check && diff.account_check.ok === false) {
    lines.push(`Tài khoản không khớp: ${(diff.account_check.mismatched_keys ?? []).join(", ")}`);
  }
  return lines;
}

function TestOutcome({ replay, inMap }: { replay: DeviceTestReplay; inMap: boolean }) {
  const failedStep = (replay.step_results ?? []).find((row) => row.status === "failed");
  // Ảnh của bước lỗi (máy chụp lúc lỗi); thiếu thì bất kỳ bước nào có ảnh.
  const shot = failedStep?.screenshot_object_key
    ? failedStep : (replay.step_results ?? []).find((row) => row.screenshot_object_key);
  const lines = diffLines(replay);
  // TD-1157: lý do trình duyệt dừng — mã đã lọc, qua bảng câu (không render mã/chữ thô).
  const cause = failureCodeLabel(replay.reason_code ?? failedStep?.error);
  if (replay.verdict === "pass") {
    return (
      <div className="flex flex-col gap-2" data-testid="device-test-pass">
        <p className="flex items-center gap-1.5 text-sm font-medium text-status-ok">
          <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> Chạy thử đạt
        </p>
        {inMap && <p className="text-xs text-muted">Đã thử với một dòng; các dòng còn lại được kiểm ở lượt chạy thật đầu tiên.</p>}
        {replay.preview && replay.preview.columns.length > 0 && (
          <div className="overflow-x-auto rounded-lg border border-line">
            <table className="min-w-full text-xs">
              <caption className="sr-only">Xem trước file tải về (tối đa 5 dòng)</caption>
              <thead className="bg-card-2 text-muted">
                <tr>{replay.preview.columns.map((col) => <th key={col} scope="col" className="px-2 py-1 text-left font-medium">{col}</th>)}</tr>
              </thead>
              <tbody>
                {replay.preview.rows.slice(0, 5).map((row, i) => (
                  <tr key={i} className="border-t border-line-soft text-ink">
                    {row.map((cell, j) => <td key={j} className="px-2 py-1">{cell === null ? "" : String(cell)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-1.5 rounded-lg border border-status-err/30 bg-status-err-bg px-3 py-2" role="alert" data-testid="device-test-fail">
      <p className="flex items-center gap-1.5 text-sm font-medium text-status-err">
        <TriangleAlert className="h-4 w-4" aria-hidden="true" />
        {replay.failed_step_seq != null ? `Không đạt — lỗi ở bước số ${replay.failed_step_seq + 1} của bản ghi` : "Không đạt"}
      </p>
      <p className="text-xs text-ink">{failReasonLabel(replay.fail_reason)}</p>
      {cause && <p className="text-xs text-ink" data-testid="device-test-cause">Chi tiết: {cause}</p>}
      {shot && <TeachTestScreenshot testReplayId={replay.test_replay_id} seq={shot.seq} />}
      {lines.length > 0 && (
        <ul className="list-disc pl-4 text-xs text-ink" aria-label="Khác biệt kỳ vọng và thực tế">
          {lines.map((line) => <li key={line}>{line}</li>)}
        </ul>
      )}
    </div>
  );
}

export function TeachDeviceTestPanel({
  testRef, testing, error, effect, canTest, inMap, onRun,
}: {
  testRef: TeachDeviceTestRef | undefined;
  testing: boolean;
  error: string | null;
  effect: RecordingEffect;
  canTest: boolean;
  inMap: boolean;
  onRun: () => void;
}) {
  const testId = testRef?.testReplayId ?? null;
  const query = useQuery({
    queryKey: ["device-test-replay", testId, testRef?.verdict],
    queryFn: () => deviceTestReplayApi.get(testId as string),
    enabled: testId !== null,
    refetchInterval: (q) => (q.state.data?.verdict === "pending" ? TEST_REPLAY_POLL_MS : false),
  });
  const replay = query.data;
  const pending = testing || (testId !== null && (!replay || replay.verdict === "pending"));

  return (
    <section className="mt-3 flex flex-col gap-2" aria-label="Chạy thử bước này">
      <p className="text-xs text-muted">
        {effect === "write"
          ? "Bước Ghi: chạy thử dừng TRƯỚC khi gửi — không bao giờ gửi dữ liệu thật."
          : "Bước Chỉ đọc: chạy thử chạy trọn bước trên máy, tải file về để kiểm."}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="ghost" onClick={onRun} disabled={!canTest || pending}>
          <FlaskConical className="h-4 w-4" aria-hidden="true" /> Chạy thử bước này
        </Button>
        {replay?.stale && (
          <Badge className="bg-status-warn-bg text-status-warn">Bản ghi đã đổi sau lần chạy thử — chạy thử lại</Badge>
        )}
        {pending && <Spinner label="Đang chạy thử trên máy…" />}
      </div>
      {!canTest && <p className="text-xs text-muted">Ghi bước này trên Cowork trước rồi mới chạy thử được.</p>}
      {error && <ErrorNote message={error} />}
      {query.isError && <ErrorNote message="Không đọc được kết quả chạy thử." />}
      {replay && replay.verdict !== "pending" && <TestOutcome replay={replay} inMap={inMap} />}
    </section>
  );
}
