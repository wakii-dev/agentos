/**
 * Gợi ý nhân viên số chủ theo bộ phận — **thuần**, không I/O (spec v3-teach-byot O-1).
 *
 * Gợi ý dựa trên dữ liệu thật, không đoán: nhóm của người dùng (`/auth/me` →
 * `groups`, ví dụ `finance.tax_lead`) và slug bộ phận của nhân viên số
 * (`/workers` → `org_unit.slug`, ví dụ `finance-tax`) cùng sinh ra từ một bộ từ
 * vựng nghiệp vụ. Lấy **phần trước dấu chấm** của nhóm so với **phần trước dấu
 * gạch** của slug ⇒ "cùng khối chức năng".
 *
 * Đây là GỢI Ý, không phải tự chọn: người dùng vẫn phải bấm chọn (kích hoạt bắt
 * buộc có chủ — ADR-0058). Không khớp được thì vẫn hiện toàn bộ danh sách, không
 * bao giờ trả về rỗng vì một heuristic.
 */
import type { Worker } from "@/lib/workforceApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  suggested: { id: "teach.owners.suggested", defaultMessage: "Gợi ý theo bộ phận của bạn", description: "Nhóm nhân viên số chủ được gợi ý theo bộ phận người dùng" },
  others: { id: "teach.owners.others", defaultMessage: "Nhân viên số khác", description: "Nhóm nhân viên số còn lại (khi có nhóm gợi ý)" },
  inUnit: { id: "teach.owners.in-unit", defaultMessage: "Nhân viên số trong pháp nhân", description: "Nhóm nhân viên số khi không có gợi ý" },
});

export interface OwnerGroup {
  /** `suggested` = cùng khối chức năng với người dùng; `other` = còn lại. */
  kind: "suggested" | "other";
  label: string;
  workers: Worker[];
}

/** `finance.tax_lead` → `finance`; `platform.admin` → `platform`. */
export function groupDomains(groups: string[] | undefined): string[] {
  const domains = (groups ?? [])
    .map((group) => String(group).trim().replace(/^\//, "").split(".")[0]?.toLowerCase() ?? "")
    .filter((domain) => domain !== "");
  return Array.from(new Set(domains));
}

/** `finance-tax` → `finance`; rỗng khi nhân viên số chưa gán bộ phận. */
export function orgDomain(worker: Worker): string {
  const slug = worker.org_unit?.slug ?? "";
  return slug.split("-")[0]?.toLowerCase() ?? "";
}

/**
 * Chia ứng viên thành "gợi ý theo bộ phận của bạn" và "khác". Nhân viên số đã
 * lưu trữ bị loại — không giao việc mới cho người đã nghỉ (backend cũng từ chối,
 * nên loại ở đây là để người dùng không bấm vào một lựa chọn chắc chắn lỗi).
 */
export function groupOwnerCandidates(workers: Worker[], groups: string[] | undefined): OwnerGroup[] {
  const active = workers.filter((worker) => worker.status !== "archived");
  const domains = new Set(groupDomains(groups));
  const suggested = active.filter((worker) => domains.has(orgDomain(worker)));
  const others = active.filter((worker) => !domains.has(orgDomain(worker)));
  const result: OwnerGroup[] = [];
  if (suggested.length > 0) {
    result.push({ kind: "suggested", label: t(MSG.suggested), workers: suggested });
  }
  if (others.length > 0) {
    result.push({
      kind: "other",
      label: t(suggested.length > 0 ? MSG.others : MSG.inUnit),
      workers: others,
    });
  }
  return result;
}

/** Dòng mô tả dưới tên: chức danh · bộ phận (bỏ phần trống, không hiện dấu lẻ). */
export function ownerSubtitle(worker: Worker): string {
  return [worker.job_role?.name, worker.org_unit?.name].filter(Boolean).join(" · ");
}
