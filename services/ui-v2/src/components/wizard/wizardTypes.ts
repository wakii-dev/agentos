/** Kiểu dùng chung cho wizard "Tạo quy trình". */

/** Một cổng portal đã dạy (recording) ở bước 1 — mang qua bước 2 để fetch thật + đọc cột. */
export interface TaughtRecording {
  /** provisional source_key (vd "src1") dùng thay agent_id trước khi propose. */
  sourceKey: string;
  recordingId: string;
  /** nhãn hiển thị (host của target_url). */
  name: string;
}

/** File mẫu người dùng cung cấp ở bước 1 — mang qua các bước. Khi resume draft (reload)
 * các File object mất → bước 3 hiện re-upload; recordings lấy lại từ draft (khi BE hỗ trợ). */
export interface WizardFiles {
  /** File dữ liệu user tự up mỗi lần chạy (không lấy từ portal). */
  inputs: File[];
  /** File kết quả mong muốn (đối chiếu golden ở bước 3). */
  expected: File | null;
  /** Có ít nhất 1 cổng portal đã dạy. */
  hasPortal: boolean;
  /** Danh sách cổng portal đã dạy (nguồn fetch). */
  recordings: TaughtRecording[];
}
