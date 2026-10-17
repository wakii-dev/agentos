/**
 * Màn "Dạy portal" — `/recording-studio/:skillId`
 * (parity màn recording studio của v2).
 *
 * TÁI DÙNG nguyên component ghi hình đã có `components/wizard/RecordingStudio` (start
 * → canvas trực tiếp → dừng/hủy, xử lý mất phiên 4010, vé WS) — không viết lại luồng
 * WebSocket thứ hai (rules §13.1.3). Màn này chỉ thêm phần v2 có mà wizard chưa có:
 * **thư viện bản ghi** của kỹ năng làm cửa vào "xem lại" / "sửa bước".
 *
 * Route dùng `/recording-studio/...` chứ không giữ đường dẫn builder của v2: tên cũ đã
 * đổi tên thành `skills` (ADR-0058) và `/builder/*` thuộc wizard T-4 (handoff AD-D2).
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { Button, Card, ErrorNote, PageHeader } from "@/components/ui";
import { RecordingStudio } from "@/components/wizard/RecordingStudio";
import { RecordingLibraryTable } from "@/components/recording/RecordingLibraryTable";
import { recordingApi } from "@/lib/recordingApi";

export function RecordingStudioPage() {
  const { skillId } = useParams<{ skillId: string }>();
  const navigate = useNavigate();
  const [recording, setRecording] = useState(false);
  const id = skillId ?? "";

  const recordings = useQuery({
    queryKey: ["recordings", id],
    queryFn: () => recordingApi.list(id),
    enabled: Boolean(id) && !recording,
  });

  if (!id) {
    return (
      <div className="ao-rise">
        <PageHeader title="Dạy portal (ghi thao tác)" />
        <ErrorNote message="Thiếu mã kỹ năng trên đường dẫn." />
      </div>
    );
  }

  // Đang ghi → nhường toàn bộ màn cho component ghi hình (canvas cần chỗ).
  if (recording) {
    return (
      <div className="ao-rise">
        <RecordingStudio
          skillId={id}
          onStopped={(recordingId) => {
            setRecording(false);
            navigate(`/recording-studio/${encodeURIComponent(id)}/recordings/${encodeURIComponent(recordingId)}/review`);
          }}
          onExit={() => setRecording(false)}
        />
      </div>
    );
  }

  return (
    <div className="ao-rise">
      <PageHeader
        title="Dạy portal (ghi thao tác)"
        desc="Ghi lại thao tác của bạn trên cổng web để nhân viên số lặp lại đúng cách lấy dữ liệu."
        actions={<Button onClick={() => setRecording(true)}>Ghi thao tác mới</Button>}
      />

      <Card className="mb-4">
        <h2 className="text-sm font-semibold text-ink">Kỹ năng</h2>
        <p className="mt-1 font-mono text-xs text-muted">{id}</p>
        <p className="mt-2 text-sm leading-6 text-muted">
          Mỗi lần ghi tạo một bản mới. Bản <span className="font-semibold text-ink">đang dùng</span> là bản mà các ca làm
          sẽ lặp lại; sửa bản đang dùng sẽ tạo bản nháp mới chứ không ghi đè (để ca làm đang chạy không bị đổi giữa đường).
        </p>
      </Card>

      <section aria-labelledby="recordings-heading">
        <h2 id="recordings-heading" className="mb-3 text-base font-semibold text-ink">Bản ghi đã có</h2>
        <RecordingLibraryTable
          skillId={id}
          recordings={recordings.data}
          loading={recordings.isLoading}
          error={recordings.error}
        />
      </section>
    </div>
  );
}
