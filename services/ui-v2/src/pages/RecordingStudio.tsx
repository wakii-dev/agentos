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
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "teach.recording-studio-page.title", defaultMessage: "Dạy portal (ghi thao tác)", description: "Tiêu đề màn ghi thao tác trên cổng web" },
  missingSkill: { id: "teach.recording-studio-page.missing-skill", defaultMessage: "Thiếu mã kỹ năng trên đường dẫn.", description: "Lỗi: URL thiếu mã kỹ năng" },
  desc: { id: "teach.recording-studio-page.desc", defaultMessage: "Ghi lại thao tác của bạn trên cổng web để nhân viên số lặp lại đúng cách lấy dữ liệu.", description: "Mô tả màn ghi thao tác" },
  record: { id: "teach.recording-studio-page.record-new", defaultMessage: "Ghi thao tác mới", description: "Nút bắt đầu ghi thao tác mới" },
  skill: { id: "teach.recording-studio-page.skill", defaultMessage: "Kỹ năng", description: "Tiêu đề thẻ kỹ năng" },
  explain: { id: "teach.recording-studio-page.explain", defaultMessage: "Mỗi lần ghi tạo một bản mới. Bản <b>đang dùng</b> là bản mà các ca làm sẽ lặp lại; sửa bản đang dùng sẽ tạo bản nháp mới chứ không ghi đè (để ca làm đang chạy không bị đổi giữa đường).", description: "Giải thích phiên bản thao tác đã dạy; <b> = chữ đậm" },
  library: { id: "teach.recording-studio-page.library", defaultMessage: "Bản ghi đã có", description: "Tiêu đề danh sách thao tác đã dạy" },
});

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
        <PageHeader title={t(MSG.title)} />
        <ErrorNote message={t(MSG.missingSkill)} />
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
        title={t(MSG.title)}
        desc={t(MSG.desc)}
        actions={<Button onClick={() => setRecording(true)}>{t(MSG.record)}</Button>}
      />

      <Card className="mb-4">
        <h2 className="text-sm font-semibold text-ink">{t(MSG.skill)}</h2>
        <p className="mt-1 font-mono text-xs text-muted">{id}</p>
        <p className="mt-2 text-sm leading-6 text-muted">
          {tNode(MSG.explain, { b: (chunks) => <span className="font-semibold text-ink">{chunks}</span> })}
        </p>
      </Card>

      <section aria-labelledby="recordings-heading">
        <h2 id="recordings-heading" className="mb-3 text-base font-semibold text-ink">{t(MSG.library)}</h2>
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
