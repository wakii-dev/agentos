/**
 * Ảnh chụp màn hình ở bước lỗi của một lần "Chạy thử bước này" (spec
 * `teach-recorded-workflow-e2e` R-6 · D-6).
 *
 * Ảnh đi QUA API có kiểm chủ (`GET /devices/test-replays/{id}/screenshot`, `lib/http.ts` trả
 * Blob) — không có URL công khai, không presign. Blob ⇒ object URL gắn thẳng vào thẻ `<img>`
 * trong một effect và THU HỒI khi đổi ảnh / rời thẻ (không giữ state riêng, không rò bộ nhớ).
 */
import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { deviceTestReplayApi } from "@/lib/deviceTestReplayApi";

export function TeachTestScreenshot({ testReplayId, seq }: { testReplayId: string; seq: number }) {
  const image = useRef<HTMLImageElement>(null);
  const query = useQuery({
    queryKey: ["device-test-replay-screenshot", testReplayId, seq],
    queryFn: () => deviceTestReplayApi.screenshot(testReplayId, seq),
    retry: false,
    staleTime: Infinity,
  });
  const blob = query.data;

  useEffect(() => {
    if (!blob || !image.current) return undefined;
    const url = URL.createObjectURL(blob);
    image.current.src = url;
    return () => URL.revokeObjectURL(url);
  }, [blob]);

  if (query.isError) {
    return <p className="text-xs text-muted">Không mở được ảnh chụp màn hình của bước lỗi.</p>;
  }
  if (!blob) return <p className="text-xs text-muted">Đang tải ảnh chụp màn hình…</p>;
  return (
    <figure className="mt-1 flex flex-col gap-1">
      <img
        ref={image}
        alt={`Ảnh chụp màn hình lúc bước số ${seq + 1} của bản ghi bị lỗi`}
        className="max-h-80 w-full rounded-lg border border-line object-contain"
        data-testid="device-test-screenshot"
      />
      <figcaption className="text-xs text-muted">Màn hình trên máy ngay lúc bước lỗi.</figcaption>
    </figure>
  );
}
