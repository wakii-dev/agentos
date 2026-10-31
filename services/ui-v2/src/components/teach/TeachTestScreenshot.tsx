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
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  error: { id: "teach.test-screenshot.error", defaultMessage: "Không mở được ảnh chụp màn hình của bước lỗi.", description: "Lỗi tải ảnh chụp màn hình" },
  loading: { id: "teach.test-screenshot.loading", defaultMessage: "Đang tải ảnh chụp màn hình…", description: "Khi đang tải ảnh chụp màn hình" },
  alt: { id: "teach.test-screenshot.alt", defaultMessage: "Ảnh chụp màn hình lúc bước số {seq} của bản ghi bị lỗi", description: "Alt ảnh chụp màn hình; {seq} = số bước lỗi" },
  caption: { id: "teach.test-screenshot.caption", defaultMessage: "Màn hình trên máy ngay lúc bước lỗi.", description: "Chú thích ảnh chụp màn hình" },
});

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
    return <p className="text-xs text-muted">{t(MSG.error)}</p>;
  }
  if (!blob) return <p className="text-xs text-muted">{t(MSG.loading)}</p>;
  return (
    <figure className="mt-1 flex flex-col gap-1">
      <img
        ref={image}
        alt={t(MSG.alt, { seq: seq + 1 })}
        className="max-h-80 w-full rounded-lg border border-line object-contain"
        data-testid="device-test-screenshot"
      />
      <figcaption className="text-xs text-muted">{t(MSG.caption)}</figcaption>
    </figure>
  );
}
