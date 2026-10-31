/** Chữ giao diện của `Step3BuildTrial` (spec ui-i18n-en) — tách riêng để giữ file .tsx trong budget. */
import { defineMessages, type MessageDescriptor } from "@/lib/i18n";

export const STEP3_MSG = defineMessages({
  built: { id: "teach.step3-build-trial.built", defaultMessage: "✓ Đã tạo nhân viên số từ cách tính bạn chốt. Kết quả đối chiếu với dữ liệu mẫu bên dưới.", description: "Thông báo sau khi dựng xong nhân viên số" },
  stepsTitle: { id: "teach.step3-build-trial.steps-title", defaultMessage: "⚙️ Các bước xử lý (theo dòng)", description: "Tiêu đề thẻ các bước xử lý theo dòng" },
  stepsIntro: { id: "teach.step3-build-trial.steps-intro", defaultMessage: "Ngoài cách tính từng cột, đội còn tự thực hiện các bước dưới đây (suy từ dữ liệu mẫu). Kiểm tra xem có đúng ý không — sai thì bấm “Sửa lại cách tính”.", description: "Giải thích các bước xử lý; nhắc tên nút Sửa lại cách tính" },
  fixTitle: { id: "teach.step3-build-trial.fix-title", defaultMessage: "Cần sửa — gợi ý bên dưới", description: "Tiêu đề thẻ các nhóm cần sửa" },
  fixIntro: { id: "teach.step3-build-trial.fix-intro", defaultMessage: "Bấm “Áp dụng gợi ý” (hoặc chọn một phương án) để trợ lý tự sửa rồi đối chiếu lại, hoặc “Sửa lại cách tính” nếu muốn chỉnh nguồn/mô tả.", description: "Hướng dẫn thẻ cần sửa; nhắc tên hai nút" }, // lint-copy-jargon-ignore: wording kept byte-identical (i18n move only; old multi-line JSX text was not scanned) — owner to reword
  applyError: { id: "teach.step3-build-trial.apply-error", defaultMessage: "Không áp dụng được gợi ý. Thử lại hoặc sửa lại cách tính.", description: "Lỗi mặc định khi áp dụng gợi ý thất bại" },
  notes: { id: "teach.step3-build-trial.notes", defaultMessage: "Cần lưu ý", description: "Tiêu đề thẻ các vấn đề cần lưu ý" },
  revise: { id: "teach.step3-build-trial.revise", defaultMessage: "← Sửa lại cách tính", description: "Nút quay lại sửa cách tính (bỏ đội đã dựng)" },
  pendingFixes: { id: "teach.step3-build-trial.pending-fixes", defaultMessage: "Hãy xử lý các mục cần sửa ở trên trước khi tiếp tục.", description: "Lý do khoá nút Tiếp tục: còn mục cần sửa" },
  pendingValidate: { id: "teach.step3-build-trial.pending-validate", defaultMessage: "Hãy “Kiểm chứng trên dữ liệu thật” và đạt kết quả khớp trước khi tiếp tục.", description: "Lý do khoá nút Tiếp tục: chưa kiểm chứng trên dữ liệu thật" },
  intro: { id: "teach.step3-build-trial.intro", defaultMessage: "Nhân viên số đọc dữ liệu bạn đưa và mô tả cách tính từng cột kết quả. Kiểm tra, chỉnh nguồn/cách tính rồi bấm “Tạo nhân viên số”.", description: "Hướng dẫn đầu bước 3" },
  describing: { id: "teach.step3-build-trial.describing", defaultMessage: "Đang đọc dữ liệu và mô tả cách tính…", description: "Spinner khi đang mô tả cách tính các cột" },
  describeError: { id: "teach.step3-build-trial.describe-error", defaultMessage: "Không mô tả được cách tính từ dữ liệu. Kiểm tra file input/kết quả mẫu rồi thử lại.", description: "Lỗi mặc định khi mô tả cách tính thất bại" },
  building: { id: "teach.step3-build-trial.building", defaultMessage: "Đang tạo nhân viên số…", description: "Nút khi đang dựng nhân viên số" },
  build: { id: "teach.step3-build-trial.build", defaultMessage: "Tạo nhân viên số →", description: "Nút dựng nhân viên số từ cách tính đã chốt" },
  buildHint: { id: "teach.step3-build-trial.build-hint", defaultMessage: "Nhân viên số sẽ được dựng theo cách tính và file kết quả bạn đã chốt.", description: "Ghi chú cạnh nút tạo nhân viên số" },
  buildError: { id: "teach.step3-build-trial.build-error", defaultMessage: "Không tạo được nhân viên số. Kiểm tra lại cách tính rồi thử lại.", description: "Lỗi mặc định khi dựng nhân viên số thất bại" },
  opFilter: { id: "teach.step3-build-trial.op-filter", defaultMessage: "Lọc dòng", description: "Tên bước xử lý: lọc dòng" },
  opJoin: { id: "teach.step3-build-trial.op-join", defaultMessage: "Gộp/Nối nguồn", description: "Tên bước xử lý: gộp/nối nguồn (join, merge)" },
  opGroup: { id: "teach.step3-build-trial.op-group", defaultMessage: "Gộp nhóm & tổng hợp", description: "Tên bước xử lý: gộp nhóm và tổng hợp" },
  opReconcile: { id: "teach.step3-build-trial.op-reconcile", defaultMessage: "Đối soát", description: "Tên bước xử lý: đối soát" },
  opDerive: { id: "teach.step3-build-trial.op-derive", defaultMessage: "Tính cột mới", description: "Tên bước xử lý: tính cột mới" },
  opPivot: { id: "teach.step3-build-trial.op-pivot", defaultMessage: "Xoay bảng", description: "Tên bước xử lý: xoay bảng (pivot)" },
  opUnpivot: { id: "teach.step3-build-trial.op-unpivot", defaultMessage: "Bung bảng", description: "Tên bước xử lý: bung bảng (unpivot)" },
  opNormalize: { id: "teach.step3-build-trial.op-normalize", defaultMessage: "Chuẩn hóa", description: "Tên bước xử lý: chuẩn hóa" },
  opExtract: { id: "teach.step3-build-trial.op-extract", defaultMessage: "Trích xuất", description: "Tên bước xử lý: trích xuất" },
  opDefault: { id: "teach.step3-build-trial.op-default", defaultMessage: "Bước xử lý", description: "Tên bước xử lý khi không rõ loại" },
});

/** Loại bước (`intake.transforms[].op`) → tên bằng lời; dịch lúc render. */
export const OP_LABELS: Record<string, MessageDescriptor> = {
  filter: STEP3_MSG.opFilter, join: STEP3_MSG.opJoin, merge: STEP3_MSG.opJoin,
  group: STEP3_MSG.opGroup, reconcile: STEP3_MSG.opReconcile, derive: STEP3_MSG.opDerive,
  pivot: STEP3_MSG.opPivot, unpivot: STEP3_MSG.opUnpivot, normalize: STEP3_MSG.opNormalize, extract: STEP3_MSG.opExtract,
};
