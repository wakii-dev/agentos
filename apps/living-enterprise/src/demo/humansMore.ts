/**
 * The four people added for the company's density (R3 DENSITY; same rules as humans.ts: role titles only, no
 * personal name, illustrative): FPT Shop's customer care and warranty teams, and Long Châu's warehouse &
 * inventory and customer care teams. Each leads a pod of 4–8 digital workers (src/demo/rosterRolesMore.ts).
 */
import type { AvatarLook, HumanColleague } from "@/domain/types";

export type Lead = Omit<HumanColleague, "workstation" | "baseState">;
const look = (skin: string, hair: string, outfit: string, build: AvatarLook["build"], glasses?: boolean): AvatarLook =>
  ({ skin, hair, outfit, accent: "#cbd5e1", build, ...(glasses ? { glasses } : {}) });

export const MORE_LEADS: Lead[] = [
  {
    id: "h_fptshop_care", department: "fpt_shop",
    role: { vi: "Trưởng nhóm Chăm sóc khách hàng FPT Shop", en: "FPT Shop Customer Care Lead" },
    responsibility: { vi: "Phụ trách nhân viên số trả lời khách, theo dõi giao hàng, phản hồi đánh giá và xử lý đổi trả. Duyệt các khoản hoàn tiền.", en: "Leads the digital workers who answer customers, follow deliveries, reply to reviews and handle returns. Approves refunds." },
    look: look("#e9bd9a", "#2a1c13", "#4a3b52", "b"),
  },
  {
    id: "h_fptshop_repair", department: "fpt_shop",
    role: { vi: "Trưởng nhóm Bảo hành FPT Shop", en: "FPT Shop Warranty Lead" },
    responsibility: { vi: "Phụ trách nhân viên số tiếp nhận máy bảo hành, phân loại lỗi, theo dõi tiến độ sửa và đặt linh kiện. Duyệt đơn đặt linh kiện.", en: "Leads the digital workers who take in warranty devices, sort faults, follow repairs and order spare parts. Approves parts orders." },
    look: look("#d3a47f", "#1b1512", "#2f4351", "a", true),
  },
  {
    id: "h_pharmacy_wh", department: "pharmacy",
    role: { vi: "Trưởng nhóm Kho & Tồn kho Long Châu", en: "Long Châu Warehouse & Inventory Lead" },
    responsibility: { vi: "Phụ trách nhân viên số nhận hàng nhập kho, cân đối tồn kho, giám sát kho lạnh và kiểm kê. Duyệt điều chuyển thuốc.", en: "Leads the digital workers who receive stock, balance inventory, watch the cold store and run counts. Approves medicine transfers." },
    look: look("#c99a76", "#1d1611", "#3a4a3f", "a"),
  },
  {
    id: "h_pharmacy_care", department: "pharmacy",
    role: { vi: "Trưởng nhóm Chăm sóc khách hàng Long Châu", en: "Long Châu Customer Care Lead" },
    responsibility: { vi: "Phụ trách nhân viên số tư vấn dùng thuốc, trả lời tổng đài và nhắc khách thân thiết. Dược sĩ duyệt mọi lời tư vấn.", en: "Leads the digital workers who advise on medicine use, answer the hotline and remind loyal customers. Pharmacists approve all advice." },
    look: look("#f0c6a4", "#33231a", "#3d4560", "b", true),
  },
];
