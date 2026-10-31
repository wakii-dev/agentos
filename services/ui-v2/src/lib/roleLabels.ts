/**
 * Vai trò (role) dạng người đọc được — MỘT helper dùng chung cho mọi màn in vai trò
 * (Cài đặt, Người dùng, Quyền theo vai trò, Domain, Phê duyệt). Mã gốc luôn tra lại được:
 * `title` trên tên + công tắc "Hiện mã" (`useShowRoleCodes`, nhớ trong localStorage).
 *
 *  • Vai trò nghiệp vụ trong registry (`auth.VALID_ROLES` + `tenant.member`) → tên hiển thị `t()`.
 *  • Vai trò kỹ thuật của IdP (`offline_access`, `uma_authorization`, `default-roles-<realm>` — lộ
 *    cả tên realm nội bộ) → gom thành MỘT nhóm "Vai trò hệ thống", không lẫn vai trò nghiệp vụ.
 *  • Mã chưa có nhãn → mã đã làm đẹp ("finance.new_role" → "Finance new role"), KHÔNG để trống.
 * Test `roleLabels.test.ts` đối chiếu bảng nhãn với realm Keycloak để thiếu nhãn là đỏ.
 */
import { useSyncExternalStore } from "react";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import { prettifyCode } from "@/lib/enumLabel";

const MSG = defineMessages({
  system: { id: "shell.role.system", defaultMessage: "Vai trò hệ thống", description: "Nhóm vai trò kỹ thuật của hệ thống đăng nhập (offline_access, uma_authorization, default-roles-*)" },
  platformAdmin: { id: "shell.role.platform-admin", defaultMessage: "Quản trị nền tảng", description: "Vai trò platform.admin" },
  workflowPublish: { id: "shell.role.workflow-publish", defaultMessage: "Xuất bản quy trình", description: "Vai trò workflow.publish" },
  tenantMember: { id: "shell.role.tenant-member", defaultMessage: "Thành viên pháp nhân", description: "Vai trò tenant.member" },
  builderFinance: { id: "shell.role.builder-finance", defaultMessage: "Người xây dựng Tài chính", description: "Vai trò builder.finance" },
  builderTax: { id: "shell.role.builder-tax", defaultMessage: "Người xây dựng Thuế", description: "Vai trò builder.tax" },
  financeTaxLead: { id: "shell.role.finance-tax-lead", defaultMessage: "Trưởng nhóm Thuế", description: "Vai trò finance.tax_lead" },
  financeOperator: { id: "shell.role.finance-operator", defaultMessage: "Vận hành Tài chính", description: "Vai trò finance.operator" },
  financeApprover: { id: "shell.role.finance-approver", defaultMessage: "Người duyệt Tài chính", description: "Vai trò finance.approver" },
  financeAuditor: { id: "shell.role.finance-auditor", defaultMessage: "Kiểm toán Tài chính", description: "Vai trò finance.auditor" },
  financeBankOps: { id: "shell.role.finance-bank-ops", defaultMessage: "Vận hành ngân hàng (Tài chính)", description: "Vai trò finance.bank_ops" },
  financeDirector: { id: "shell.role.finance-director", defaultMessage: "Giám đốc Tài chính", description: "Vai trò finance.director" },
  financeController: { id: "shell.role.finance-controller", defaultMessage: "Kế toán trưởng", description: "Vai trò finance.controller" },
  financeLead: { id: "shell.role.finance-lead", defaultMessage: "Trưởng nhóm Tài chính", description: "Vai trò finance.lead" },
  hrLead: { id: "shell.role.hr-lead", defaultMessage: "Trưởng nhóm Nhân sự", description: "Vai trò hr.lead" },
  hrOperator: { id: "shell.role.hr-operator", defaultMessage: "Vận hành Nhân sự", description: "Vai trò hr.operator" },
  hrApprover: { id: "shell.role.hr-approver", defaultMessage: "Người duyệt Nhân sự", description: "Vai trò hr.approver" },
  hrAuditor: { id: "shell.role.hr-auditor", defaultMessage: "Kiểm toán Nhân sự", description: "Vai trò hr.auditor" },
  legalLead: { id: "shell.role.legal-lead", defaultMessage: "Trưởng nhóm Pháp chế", description: "Vai trò legal.lead" },
  legalOperator: { id: "shell.role.legal-operator", defaultMessage: "Vận hành Pháp chế", description: "Vai trò legal.operator" },
  legalApprover: { id: "shell.role.legal-approver", defaultMessage: "Người duyệt Pháp chế", description: "Vai trò legal.approver" },
  legalAuditor: { id: "shell.role.legal-auditor", defaultMessage: "Kiểm toán Pháp chế", description: "Vai trò legal.auditor" },
  ecommerceLead: { id: "shell.role.ecommerce-lead", defaultMessage: "Trưởng nhóm Thương mại điện tử", description: "Vai trò ecommerce.lead" },
  ecommerceOperator: { id: "shell.role.ecommerce-operator", defaultMessage: "Vận hành Thương mại điện tử", description: "Vai trò ecommerce.operator" },
  ecommerceApprover: { id: "shell.role.ecommerce-approver", defaultMessage: "Người duyệt Thương mại điện tử", description: "Vai trò ecommerce.approver" },
  ecommerceAuditor: { id: "shell.role.ecommerce-auditor", defaultMessage: "Kiểm toán Thương mại điện tử", description: "Vai trò ecommerce.auditor" },
  marketingLead: { id: "shell.role.marketing-lead", defaultMessage: "Trưởng nhóm Marketing", description: "Vai trò marketing.lead" },
  marketingEditor: { id: "shell.role.marketing-editor", defaultMessage: "Biên tập Marketing", description: "Vai trò marketing.editor" },
  marketingPlanner: { id: "shell.role.marketing-planner", defaultMessage: "Lập kế hoạch Marketing", description: "Vai trò marketing.planner" },
  marketingPublisher: { id: "shell.role.marketing-publisher", defaultMessage: "Đăng bài Marketing", description: "Vai trò marketing.publisher" },
  marketingAnalyst: { id: "shell.role.marketing-analyst", defaultMessage: "Phân tích Marketing", description: "Vai trò marketing.analyst" },
  kbAuthor: { id: "shell.role.kb-author", defaultMessage: "Nhân viên soạn (Kho văn bản)", description: "Vai trò kb.author" },
  kbLead: { id: "shell.role.kb-lead", defaultMessage: "Trưởng bộ phận (Kho văn bản)", description: "Vai trò kb.lead" },
  showCodes: { id: "shell.role.show-codes", defaultMessage: "Hiện mã", description: "Công tắc nhỏ: hiện mã gốc của vai trò cạnh tên" },
  showCodesHint: { id: "shell.role.show-codes-hint", defaultMessage: "Hiện mã gốc của vai trò cạnh tên hiển thị", description: "aria-label/tooltip công tắc Hiện mã" },
});

const ROLE_MESSAGES: Readonly<Record<string, MessageDescriptor>> = {
  "platform.admin": MSG.platformAdmin,
  "workflow.publish": MSG.workflowPublish,
  "tenant.member": MSG.tenantMember,
  "builder.finance": MSG.builderFinance,
  "builder.tax": MSG.builderTax,
  "finance.tax_lead": MSG.financeTaxLead,
  "finance.operator": MSG.financeOperator,
  "finance.approver": MSG.financeApprover,
  "finance.auditor": MSG.financeAuditor,
  "finance.bank_ops": MSG.financeBankOps,
  "finance.director": MSG.financeDirector,
  "finance.controller": MSG.financeController,
  "finance.lead": MSG.financeLead,
  "hr.lead": MSG.hrLead,
  "hr.operator": MSG.hrOperator,
  "hr.approver": MSG.hrApprover,
  "hr.auditor": MSG.hrAuditor,
  "legal.lead": MSG.legalLead,
  "legal.operator": MSG.legalOperator,
  "legal.approver": MSG.legalApprover,
  "legal.auditor": MSG.legalAuditor,
  "ecommerce.lead": MSG.ecommerceLead,
  "ecommerce.operator": MSG.ecommerceOperator,
  "ecommerce.approver": MSG.ecommerceApprover,
  "ecommerce.auditor": MSG.ecommerceAuditor,
  "marketing.lead": MSG.marketingLead,
  "marketing.editor": MSG.marketingEditor,
  "marketing.planner": MSG.marketingPlanner,
  "marketing.publisher": MSG.marketingPublisher,
  "marketing.analyst": MSG.marketingAnalyst,
  "kb.author": MSG.kbAuthor,
  "kb.lead": MSG.kbLead,
};

export interface RoleInfo {
  /** Mã gốc (dùng cho `title`, công tắc "Hiện mã", gửi lên API). */
  code: string;
  /** Tên hiển thị theo ngôn ngữ hiện tại. */
  label: string;
  /** Vai trò kỹ thuật của IdP — gom nhóm, không phải vai trò nghiệp vụ. */
  system: boolean;
  /** Có trong bảng nhãn (false ⇒ `label` là mã đã làm đẹp). */
  known: boolean;
}

/** Vai trò mặc định/kỹ thuật do Keycloak thêm vào mọi tài khoản. */
export function isIdpSystemRole(role: string): boolean {
  return role === "offline_access" || role === "uma_authorization" || role.startsWith("default-roles-");
}

export function describeRole(code: string): RoleInfo {
  if (isIdpSystemRole(code)) return { code, label: t(MSG.system), system: true, known: true };
  if (Object.prototype.hasOwnProperty.call(ROLE_MESSAGES, code)) {
    return { code, label: t(ROLE_MESSAGES[code]), system: false, known: true };
  }
  return { code, label: prettifyCode(code), system: false, known: false };
}

export const roleLabel = (code: string): string => describeRole(code).label;

/** Chữ cho `<option>` (không chứa JSX): tên hiển thị, kèm mã trong ngoặc khi bật "Hiện mã". */
export const roleOptionText = (code: string, showCode: boolean): string =>
  showCode ? `${roleLabel(code)} (${code})` : roleLabel(code);

/** Mọi mã có nhãn dựng sẵn — để test đối chiếu với registry/realm. */
export const KNOWN_ROLE_CODES: readonly string[] = Object.keys(ROLE_MESSAGES);

/**
 * Chia danh sách vai trò thành nghiệp vụ (đã đổi nhãn, giữ thứ tự) và hệ thống (gom lại, chỉ còn
 * mã để tra); người gọi hiện nhóm hệ thống như MỘT mục trung tính.
 */
export function splitRoles(roles: readonly string[] | null | undefined): { business: RoleInfo[]; system: string[] } {
  const business: RoleInfo[] = [];
  const system: string[] = [];
  for (const code of roles ?? []) {
    if (isIdpSystemRole(code)) system.push(code);
    else business.push(describeRole(code));
  }
  return { business, system };
}

export const roleCodesToggleText = () => t(MSG.showCodes);
export const roleCodesToggleHint = () => t(MSG.showCodesHint);
export const roleSystemGroupLabel = () => t(MSG.system);

// ── Công tắc "Hiện mã" dùng chung (một trạng thái cho cả ứng dụng) ───────────────────────────
const SHOW_CODES_KEY = "agentos-v3.show-role-codes";
const listeners = new Set<() => void>();

function readShowCodes(): boolean {
  try {
    return localStorage.getItem(SHOW_CODES_KEY) === "1";
  } catch {
    return false;
  }
}

let showCodes = readShowCodes();

export function setShowRoleCodes(next: boolean): void {
  showCodes = next;
  try {
    localStorage.setItem(SHOW_CODES_KEY, next ? "1" : "0");
  } catch {
    // Không lưu được (chế độ riêng tư): công tắc vẫn đổi trong phiên.
  }
  listeners.forEach((l) => l());
}

export function useShowRoleCodes(): [boolean, (next: boolean) => void] {
  const shown = useSyncExternalStore(
    (cb) => { listeners.add(cb); return () => { listeners.delete(cb); }; },
    () => showCodes,
    () => false,
  );
  return [shown, setShowRoleCodes];
}
