/**
 * Ảnh raster (PNG/JPEG/WebP — spec run-form-inputs-image-preview R-4) → `<img>` từ blob URL tạo
 * trong trình duyệt; URL thu hồi khi đóng hộp thoại (unmount) hoặc đổi nội dung. Ảnh không giải
 * mã được ⇒ báo `invalid_file` cho hộp thoại (cùng câu lỗi như các loại khác).
 */
import { useEffect, useRef, useState } from "react";
import { PreviewError } from "@/lib/artifactPreview/kinds";

export function ImagePreview({
  bytes, mime, name, onInvalid,
}: { bytes: ArrayBuffer; mime: string; name: string; onInvalid: (e: PreviewError) => void }) {
  const [url, setUrl] = useState<string | null>(null);
  const onInvalidRef = useRef(onInvalid);
  useEffect(() => {
    onInvalidRef.current = onInvalid;
  }, [onInvalid]);

  useEffect(() => {
    const next = URL.createObjectURL(new Blob([bytes], { type: mime }));
    setUrl(next);
    return () => URL.revokeObjectURL(next);
  }, [bytes, mime]);

  if (!url) return null;
  return (
    <img
      src={url}
      alt={name}
      className="mx-auto max-h-[70vh] max-w-full rounded border border-line bg-card object-contain"
      onError={() => onInvalidRef.current(new PreviewError("invalid_file"))}
    />
  );
}
