/** Kiểu dùng chung cho wizard "Tạo quy trình". */

/** Một cổng portal đã dạy (recording) ở bước 1 — mang qua bước 2 để fetch thật + đọc cột. */
export interface TaughtRecording {
  /** provisional source_key (vd "src1") dùng thay skill_id trước khi propose. */
  sourceKey: string;
  recordingId: string;
  /** nhãn hiển thị (host của target_url). */
  name: string;
}
