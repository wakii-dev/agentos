/**
 * Danh mục phòng ban CÔNG KHAI (`GET /departments` — mọi người đã đăng nhập, chỉ phòng ban đang bật).
 * Dùng cho bộ lọc "Phòng ban" của `/workflows` (#1678): mỗi phòng ban gom nhiều chuỗi con lĩnh vực
 * (`domain_filters`) mà engine lọc theo. Bản quản trị (`/admin/departments`) ở `adminApi`.
 */
import { call } from "@/lib/http";
import type { Department } from "@/lib/adminApi";

export const departmentsApi = {
  async list(): Promise<Department[]> {
    const r = await call<{ departments?: Department[] }>("/departments");
    return r.departments ?? [];
  },
};
