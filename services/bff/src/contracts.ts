/**
 * Hợp đồng ở biên — **re-export, KHÔNG copy**.
 *
 * Nguồn sự thật duy nhất là `contracts/` ở gốc repo (`contracts/README.md`):
 * `contracts/openapi/agentos-core.yaml` + `contracts/schemas/*.schema.json`,
 * sinh ra `contracts/generated/ts/*` bằng `make contracts-gen`. Copy type sang
 * đây sẽ tạo bản thứ hai — đúng lớp lỗi mà `contracts/` tồn tại để chặn
 * (handoff chặng 0a, O-5: "re-export/symlink, tuyệt đối không copy").
 *
 * File này CHỈ chứa `export type`. Hai lý do:
 *   1. Không có giá trị runtime ⇒ không có `require()` nào trỏ ra ngoài cây
 *      service lúc chạy, nên bundle/Docker của BFF không cần mang theo
 *      `contracts/generated/`.
 *   2. Cho phép `tsconfig.build.json` loại file này khỏi emit mà không mất
 *      gì (xem lý do rootDir ở đó). `test/contracts.test.ts` chốt bất biến
 *      "chỉ có type" để không ai vô tình thêm code runtime vào đây.
 *
 * Đổi shape thì sửa hợp đồng trước, `make contracts-gen`, rồi sửa cả hai phía
 * trong cùng một thay đổi — `make contracts-check` đỏ nếu lệch.
 */

// Envelope của server-sent-event mà BFF relay nguyên văn về trình duyệt
// (ADR-0068 §5c: relay, không biến đổi).
export type { BffFrame, BffFrameEventName } from '../../../contracts/generated/ts/schemas.js';

// Hợp đồng HTTP của core. `paths`/`components` được đổi tên khi re-export vì
// hai cái tên đó quá chung cho một module dùng chung; nghĩa không đổi.
export type {
  paths as CorePaths,
  components as CoreComponents,
} from '../../../contracts/generated/ts/openapi.js';
