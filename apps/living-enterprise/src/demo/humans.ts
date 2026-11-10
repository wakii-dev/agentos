/**
 * The people on the floor (owner decision 2026-11-07): one person leads many digital workers. Each
 * worker has exactly one supervisor (`Worker.supervisorId`), and each person here leads a pod of 4–8.
 * People give direction, digital workers do the repetitive work, people decide.
 *
 * Illustrative in Demo Mode: role titles only, no personal name, real or invented, and nothing here
 * describes a real person or a real reporting line. Humans take part through `handoff` events and as
 * approvers (`approverId`). They own no step and use no tokens (enforced by src/engine/humans.test.ts).
 *
 * Each person sits at the front of a team pod (src/demo/layout.ts): their digital workers in two rows
 * behind, everyone facing the same way (toward the front entrance). The pod stays inside its department zone.
 */
import type { AvatarLook, HumanColleague } from "@/domain/types";
import { headSeat } from "./layout";
import { MORE_LEADS } from "./humansMore";

type Lead = Omit<HumanColleague, "workstation" | "baseState">;
const look = (skin: string, hair: string, outfit: string, build: AvatarLook["build"], glasses?: boolean): AvatarLook =>
  ({ skin, hair, outfit, accent: "#cbd5e1", build, ...(glasses ? { glasses } : {}) });

const LEADS: Lead[] = [
  {
    id: "h_ams_lead", department: "it_ops",
    role: { vi: "Trưởng nhóm AMS", en: "AMS Team Lead" },
    responsibility: { vi: "Phụ trách nhóm nhân viên số điều phối ticket AMS và giám sát hệ thống. Giao ticket và nhận lại kết quả.", en: "Leads the digital workers who coordinate AMS tickets and monitor the systems. Hands tickets over and takes the results back." },
    look: look("#d9ab86", "#1c1612", "#39424f", "b", true),
  },
  {
    id: "h_ams_orders", department: "it_ops",
    role: { vi: "Trưởng nhóm Đơn hàng & Thanh toán", en: "Orders & Payments Lead" },
    responsibility: { vi: "Phụ trách nhân viên số điều tra đơn hàng và thanh toán lỗi. Nhận kết luận và quyết định hướng xử lý.", en: "Leads the digital workers who investigate failed orders and payments. Takes their findings and decides how to resolve them." },
    look: look("#e2b493", "#241a12", "#3a4150", "a"),
  },
  {
    id: "h_it_access", department: "it_ops",
    role: { vi: "Trưởng nhóm CNTT", en: "IT Team Lead" },
    responsibility: { vi: "Phụ trách nhân viên số truy vết thao tác và quản trị truy cập, cấu hình. Duyệt mọi thay đổi quyền.", en: "Leads the digital workers who trace operations and administer access and configuration. Approves every permission change." },
    look: look("#cfa07c", "#1a1410", "#343c4c", "a", true),
  },
  {
    id: "h_hr_director", department: "hr",
    role: { vi: "Giám đốc Nhân sự", en: "HR Director" },
    responsibility: { vi: "Phụ trách nhân viên số sàng lọc ứng viên, hỗ trợ cán bộ nhân viên và lập báo cáo nhân sự. Duyệt hợp đồng và hồ sơ trước khi chạy.", en: "Leads the digital workers who screen candidates, support employees and prepare HR reports. Approves contracts and files before they run." },
    look: look("#eec4a2", "#2f2117", "#3b3548", "b"),
  },
  {
    id: "h_labour", department: "legal",
    role: { vi: "Chuyên viên Quan hệ lao động", en: "Labour Relations Specialist" },
    responsibility: { vi: "Phụ trách nhân viên số chạy hợp đồng, xử lý BHXH, rà soát hợp đồng nhà cung cấp và giấy phép. Kiểm tra kết quả và xử lý trường hợp ngoại lệ.", en: "Leads the digital workers who run contracts, handle BHXH, review supplier contracts and track licences. Checks their results and handles exceptions." },
    look: look("#e8bc98", "#261b14", "#3d4656", "b"),
  },
  {
    id: "h_cfo", department: "finance",
    role: { vi: "Giám đốc Tài chính", en: "Finance Director" },
    responsibility: { vi: "Phụ trách nhân viên số đối soát giao dịch, kiểm soát dữ liệu, đối chiếu hoá đơn và khoá sổ. Duyệt hướng xử lý trước khi thực hiện.", en: "Leads the digital workers who reconcile transactions, control data, match invoices and close the books. Approves how they are resolved before anything is carried out." },
    look: look("#f0c8a8", "#2a1e16", "#333a4a", "b"),
  },
  {
    id: "h_ops_director", department: "business_ops",
    role: { vi: "Giám đốc Vận hành", en: "Operations Director" },
    responsibility: { vi: "Phụ trách nhân viên số kiểm tra kênh tích hợp và xuất dữ liệu. Giao việc trên chuỗi và duyệt thay đổi có rủi ro.", en: "Leads the digital workers who check integration channels and export data. Gives chain-wide work and approves risky changes." },
    look: look("#cf9f7a", "#201812", "#2f3844", "a"),
  },
  {
    id: "h_fptshop_lead", department: "fpt_shop",
    role: { vi: "Trưởng nhóm FPT Shop", en: "FPT Shop Team Lead" },
    responsibility: { vi: "Phụ trách nhân viên số lo giá bán, đơn online, tồn kho, bảo hành và giao hàng của FPT Shop.", en: "Leads the digital workers who look after FPT Shop prices, online orders, stock, warranty and deliveries." },
    look: look("#dcae8a", "#1d1510", "#3b3f52", "a"),
  },
  {
    id: "h_pharmacy_lead", department: "pharmacy",
    role: { vi: "Trưởng nhóm Nhà thuốc Long Châu", en: "Long Châu Pharmacy Lead" },
    responsibility: { vi: "Phụ trách nhân viên số đọc đơn thuốc, cân đối tồn kho, theo dõi hạn dùng và chăm sóc khách hàng thân thiết. Đơn thuốc do dược sĩ duyệt.", en: "Leads the digital workers who read prescriptions, balance stock, track expiry and look after loyal customers. Pharmacists approve prescriptions." },
    look: look("#f1c9a8", "#2b1d14", "#36405a", "b", true),
  },
  {
    id: "h_vaccine_lead", department: "vaccination",
    role: { vi: "Trưởng nhóm Tiêm chủng Long Châu", en: "Long Châu Vaccination Lead" },
    responsibility: { vi: "Phụ trách nhân viên số xếp lịch hẹn, nhắc mũi tiêm, kiểm kho vaccine và theo dõi phản ứng sau tiêm.", en: "Leads the digital workers who book appointments, send dose reminders, check vaccine stock and follow up after vaccination." },
    look: look("#e6b795", "#231812", "#3a3d50", "a"),
  },
];

export const DEMO_HUMANS: HumanColleague[] = [...LEADS, ...MORE_LEADS].map((l) => ({ ...l, workstation: headSeat(l.id), baseState: "IDLE" }));

export const DEMO_HUMAN_BY_ID: Record<string, HumanColleague> = Object.fromEntries(DEMO_HUMANS.map((h) => [h.id, h]));
