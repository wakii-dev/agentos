/**
 * Chữ DÙNG CHUNG của "Đăng ký Oshin số" (spec work-intake T-16..T-18): nhãn theo id của hợp đồng (nơi làm,
 * chế độ, cách chạy, đơn vị, ô 6 RÕ, 9 mục, nhãn nguồn câu hỏi) mà nhiều view cùng hiện. MỘT chỗ để ba view
 * không mỗi nơi một bản. Chuỗi vi là `defaultMessage`, chép NGUYÊN VĂN từ prototype đã khoá
 * `docs/prototypes/work-intake.html` (dòng P:n ghi ở `description`); bản EN do T-22 ghi vào `en/work.json`.
 *
 * Dữ liệu ở đây chỉ là CHỮ + cờ hiển thị của prototype (bảng WD P:300: ô nào hiện cho nơi làm nào); vốn từ
 * (id nào có) là của server (`settings.where_vocab`, `settings.six_ro_fields`, `WORK_INTAKE_CHECKLIST_KEYS`).
 */
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import type { IntakeCopy, SourceLabelKind } from "@/components/workIntake/workIntakeModel";
import type {
  WorkIntakeChecklistKey, WorkIntakeEmailMode, WorkIntakeRunKind, WorkIntakeSixClearFieldId, WorkIntakeSixClearState,
  WorkIntakeVolumePer, WorkIntakeWorkplaceMode,
} from "@/lib/workIntakeTypes";

// ---- ghi chú nhỏ cạnh nhãn (`.opt`) ---------------------------------------------------------------

const OPT = defineMessages({
  shouldHave: { id: "work.intake.opt.should-have", defaultMessage: "nên có", description: "Ghi chú nhỏ cạnh nhãn: nên điền (P:211)" },
  ifAny: { id: "work.intake.opt.if-any", defaultMessage: "nếu có", description: "Ghi chú nhỏ cạnh nhãn: có thì điền (P:407)" },
  optional: { id: "work.intake.opt.optional", defaultMessage: "không bắt buộc", description: "Ghi chú nhỏ cạnh nhãn: không bắt buộc (P:237)" },
  multi: { id: "work.intake.opt.multi-step", defaultMessage: "chọn được nhiều bước", description: "Ghi chú nhỏ cạnh câu chọn bước thiếu file (P:390)" },
});
export const optText = (k: keyof typeof OPT): string => t(OPT[k]);

// ---- nơi làm (WHERE P:299 + WD P:300) ----------------------------------------------------------------

const WHERE = defineMessages({
  internal_system: { id: "work.intake.where.internal-system", defaultMessage: "Hệ thống nội bộ", description: "Nơi làm của một bước (P:299)" },
  external_website: { id: "work.intake.where.external-website", defaultMessage: "Trang web bên ngoài", description: "Nơi làm của một bước (P:299)" },
  excel_file: { id: "work.intake.where.excel-file", defaultMessage: "File Excel", description: "Nơi làm của một bước (P:299)" },
  shared_file: { id: "work.intake.where.shared-file", defaultMessage: "File dùng chung (Google Sheet, OneDrive)", description: "Nơi làm của một bước (P:299)" },
  email: { id: "work.intake.where.email", defaultMessage: "Email", description: "Nơi làm của một bước (P:299)" },
  report_dashboard: { id: "work.intake.where.report-dashboard", defaultMessage: "Báo cáo, dashboard", description: "Nơi làm của một bước (P:299)" },
  marketplace_social: { id: "work.intake.where.marketplace-social", defaultMessage: "Sàn TMĐT, mạng xã hội", description: "Nơi làm của một bước (P:299)" },
  mobile_app: { id: "work.intake.where.mobile-app", defaultMessage: "Ứng dụng trên điện thoại", description: "Nơi làm của một bước (P:299)" },
  pdf_document: { id: "work.intake.where.pdf-document", defaultMessage: "Tài liệu PDF", description: "Nơi làm của một bước (P:299)" },
  paper_notebook: { id: "work.intake.where.paper-notebook", defaultMessage: "Giấy, sổ tay", description: "Nơi làm của một bước (P:299)" },
  other: { id: "work.intake.where.other", defaultMessage: "Khác", description: "Nơi làm của một bước: nơi khác (P:299)" },
});

/** Nhãn gốc của nơi làm; id lạ (server thêm mà FE chưa có chữ) ⇒ hiện id, không giấu. */
export function whereLabel(where: string): string {
  const msg = (WHERE as Record<string, MessageDescriptor>)[where];
  return msg ? t(msg) : where;
}

const WD = defineMessages({
  nameSystem: { id: "work.intake.step.name.system", defaultMessage: "Tên hệ thống", description: "Nhãn ô tên nơi làm khi là hệ thống nội bộ (P:300)" },
  nameSystemPh: { id: "work.intake.step.name.system-placeholder", defaultMessage: "Ví dụ: Report FRT, Bravo, Inside, RSA, Jira", description: "Gợi ý ô tên hệ thống (P:300)" },
  nameWebsite: { id: "work.intake.step.name.website", defaultMessage: "Tên trang web", description: "Nhãn ô tên trang web (P:300)" },
  nameFile: { id: "work.intake.step.name.file", defaultMessage: "Tên file", description: "Nhãn ô tên file dùng chung (P:300)" },
  nameReport: { id: "work.intake.step.name.report", defaultMessage: "Tên báo cáo", description: "Nhãn ô tên báo cáo (P:300)" },
  nameMarket: { id: "work.intake.step.name.marketplace", defaultMessage: "Tên sàn hoặc trang", description: "Nhãn ô tên sàn TMĐT (P:300)" },
  nameApp: { id: "work.intake.step.name.app", defaultMessage: "Tên ứng dụng", description: "Nhãn ô tên ứng dụng điện thoại (P:300)" },
  nameOther: { id: "work.intake.step.name.other", defaultMessage: "Nơi khác là ở đâu?", description: "Nhãn ô tên khi nơi làm là Khác (P:300)" },
  emailHow: { id: "work.intake.step.email.how", defaultMessage: "Bước này dùng email thế nào?", description: "Nhãn chọn cách dùng email của bước Email (P:300)" },
  paperFile: { id: "work.intake.step.file.paper", defaultMessage: "Ảnh chụp tờ giấy, sổ tay của bước này", description: "Nhãn ô tệp khi nơi làm là giấy, sổ tay (P:300)" },
});

const EMAIL = defineMessages({
  one_way: { id: "work.intake.email.one-way", defaultMessage: "Chỉ gửi đi (1 chiều)", description: "Cách dùng email của bước (P:300)" },
  two_way: { id: "work.intake.email.two-way", defaultMessage: "Gửi và nhận thư trả lời (2 chiều)", description: "Cách dùng email của bước (P:300)" },
});

export const EMAIL_MODES: readonly WorkIntakeEmailMode[] = ["one_way", "two_way"];
export const emailModeLabel = (m: WorkIntakeEmailMode): string => t(EMAIL[m]);

const ACT = defineMessages({
  internal_system: { id: "work.intake.step.actions-example.internal-system", defaultMessage: "mở report.frt.vn, nhập tài khoản, mật khẩu, mã OTP|vào tab Tài chính – Kế toán, chọn Báo cáo quỹ|lọc Ngày hạch toán, Phương thức thanh toán rồi xuất .csv", description: "Gợi ý thao tác của bước (P:300), các thao tác cách nhau bởi |" },
  external_website: { id: "work.intake.step.actions-example.external-website", defaultMessage: "mở hoadondientu.gdt.gov.vn, nhập tên đăng nhập, mật khẩu, mã CAPTCHA|vào Tra cứu HĐ bán ra → HĐ điện tử, chọn từ ngày đến ngày|bấm xuất .xlsx", description: "Gợi ý thao tác của bước (P:300), các thao tác cách nhau bởi |" },
  shared_file: { id: "work.intake.step.actions-example.shared-file", defaultMessage: "mở file, vào sheet của tháng|nhập số liệu vào cột của ngày hôm đó", description: "Gợi ý thao tác của bước (P:300), các thao tác cách nhau bởi |" },
  report_dashboard: { id: "work.intake.step.actions-example.report-dashboard", defaultMessage: "mở dashboard doanh thu|chọn ngày hôm qua ở bộ lọc|chép số doanh thu theo shop", description: "Gợi ý thao tác của bước (P:300), các thao tác cách nhau bởi |" },
  marketplace_social: { id: "work.intake.step.actions-example.marketplace-social", defaultMessage: "đăng nhập trang người bán|vào Đơn hàng, lọc đơn trong ngày|bấm Xuất file", description: "Gợi ý thao tác của bước (P:300), các thao tác cách nhau bởi |" },
  mobile_app: { id: "work.intake.step.actions-example.mobile-app", defaultMessage: "mở ứng dụng, vào mục Tồn kho|chụp màn hình số tồn", description: "Gợi ý thao tác của bước (P:300), các thao tác cách nhau bởi |" },
  email: { id: "work.intake.step.actions-example.email", defaultMessage: "tạo thư mới gửi nhóm mua hàng|đính kèm file kết quả, bấm Gửi", description: "Gợi ý thao tác của bước (P:300), các thao tác cách nhau bởi |" },
  pdf_document: { id: "work.intake.step.actions-example.pdf-document", defaultMessage: "mở hợp đồng|tìm điều khoản thanh toán, chép lại hạn thanh toán", description: "Gợi ý thao tác của bước (P:300), các thao tác cách nhau bởi |" },
  paper_notebook: { id: "work.intake.step.actions-example.paper-notebook", defaultMessage: "ghi danh sách ra giấy|đi kiểm từng kệ, ghi số lượng", description: "Gợi ý thao tác của bước (P:300), các thao tác cách nhau bởi |" },
  excel_file: { id: "work.intake.step.actions-example.excel-file", defaultMessage: "xoá các dòng không dùng|ghép hai file theo số đơn RSA|ghi các dòng lệch ra file mới", description: "Gợi ý thao tác của bước (P:300), các thao tác cách nhau bởi |" },
  generic: { id: "work.intake.step.actions-example.generic", defaultMessage: "mở hệ thống hoặc trang web, đăng nhập|vào menu hoặc mục cần làm|chọn ngày, bộ lọc rồi bấm Xem|bấm Xuất file, lưu vào thư mục", description: "Gợi ý thao tác mặc định của bước (ACT0, P:400), các thao tác cách nhau bởi |" },
});

/** Ô của một bước theo nơi làm (bảng WD, P:300): nhãn tên, gợi ý, có link, ô tệp mẫu, cách dùng email. */
export interface WhereDetail {
  nameLabel: string | null;
  namePlaceholder: string;
  /** Có ô "Link truy cập" (cờ `u`). */
  link: boolean;
  /** Ô tệp là "File mẫu đang dùng ở bước này" (cờ `f`). */
  sampleFile: boolean;
  /** Nhãn riêng ô tệp (cờ `fl`). */
  fileLabel: string | null;
  /** Có chọn cách dùng email (cờ `m`). */
  email: boolean;
  /** Gợi ý thao tác (cờ `e`, mặc định ACT0). */
  actionExamples: string[];
}

export function whereDetail(where: string): WhereDetail {
  const d: WhereDetail = { nameLabel: null, namePlaceholder: "", link: false, sampleFile: false, fileLabel: null, email: false, actionExamples: [] };
  const name: Partial<Record<string, MessageDescriptor>> = {
    internal_system: WD.nameSystem, external_website: WD.nameWebsite, shared_file: WD.nameFile, report_dashboard: WD.nameReport,
    marketplace_social: WD.nameMarket, mobile_app: WD.nameApp, other: WD.nameOther,
  };
  const msg = name[where];
  if (msg) d.nameLabel = t(msg);
  if (where === "internal_system") d.namePlaceholder = t(WD.nameSystemPh);
  d.link = ["internal_system", "external_website", "shared_file", "report_dashboard", "marketplace_social"].includes(where);
  d.sampleFile = ["shared_file", "pdf_document", "paper_notebook", "excel_file"].includes(where);
  if (where === "paper_notebook") d.fileLabel = t(WD.paperFile);
  d.email = where === "email";
  const ex = (ACT as Record<string, MessageDescriptor>)[where] ?? ACT.generic;
  d.actionExamples = t(ex).split("|");
  return d;
}

export const emailHowLabel = (): string => t(WD.emailHow);

// ---- chế độ nơi làm (MODES P:302-305) -----------------------------------------------------------------

const MODE = defineMessages({
  officeUnit: { id: "work.intake.mode.office.unit", defaultMessage: "phòng ban", description: "Đơn vị của chế độ văn phòng (P:303)" },
  fptshopUnit: { id: "work.intake.mode.fptshop.unit", defaultMessage: "shop", description: "Đơn vị của chế độ FPTShop (P:304)" },
  longchauUnit: { id: "work.intake.mode.longchau.unit", defaultMessage: "nhà thuốc", description: "Đơn vị của chế độ Long Châu (P:305)" },
  vaccineUnit: { id: "work.intake.mode.vaccine.unit", defaultMessage: "trung tâm tiêm", description: "Đơn vị của chế độ Tiêm chủng" },
  labUnit: { id: "work.intake.mode.lab.unit", defaultMessage: "lab", description: "Đơn vị của chế độ Lab" },
  fptshopSys: { id: "work.intake.mode.fptshop.sys", defaultMessage: "Máy bán hàng, hệ thống của shop", description: "Nhãn 'Hệ thống nội bộ' ở chế độ FPTShop (P:304)" },
  longchauSys: { id: "work.intake.mode.longchau.sys", defaultMessage: "Hệ thống của nhà thuốc", description: "Nhãn 'Hệ thống nội bộ' ở chế độ Long Châu (P:305)" },
  vaccineSys: { id: "work.intake.mode.vaccine.sys", defaultMessage: "Hệ thống của trung tâm tiêm chủng", description: "Nhãn 'Hệ thống nội bộ' ở chế độ Tiêm chủng LC" },
  labSys: { id: "work.intake.mode.lab.sys", defaultMessage: "Hệ thống của phòng xét nghiệm", description: "Nhãn 'Hệ thống nội bộ' ở chế độ Lab" },
  officeStory: { id: "work.intake.mode.office.story-hint", defaultMessage: "Kể lần lượt từng bước như đang chỉ việc cho người mới. Mỗi bước làm ở một nơi; trong bước, kể lần lượt từng thao tác 1.1, 1.2, 1.3: mở đâu, bấm gì, chọn gì, nhập gì. Kèm file hoặc ảnh chụp màn hình của một lần làm gần đây. Che thông tin cá nhân nếu có.", description: "Gợi ý dưới câu 'qua những bước nào' ở chế độ văn phòng (P:303)" },
  shopStory: { id: "work.intake.mode.shop.story-hint", defaultMessage: "Kể 2 đến 3 bước là đủ. Trong mỗi bước, ghi từng thao tác 1.1, 1.2 (mở đâu, bấm gì), kèm ảnh chụp màn hình hoặc ảnh tờ giấy đang ghi. Che thông tin khách hàng.", description: "Gợi ý dưới câu 'qua những bước nào' ở chế độ shop/nhà thuốc (P:301)" },
  officePic: { id: "work.intake.mode.office.pic", defaultMessage: "Người quyết định cuối cùng", description: "Nhãn ô người phụ trách ở chế độ văn phòng (P:303)" },
  shopPic: { id: "work.intake.mode.shop.pic", defaultMessage: "Quản lý trực tiếp", description: "Nhãn ô người phụ trách ở chế độ shop/nhà thuốc (P:301)" },
});

/** Nhãn nơi làm = từ của chế độ + tên chuỗi (`tenants.display_name`, server trả); ghép bằng ICU để EN đổi được thứ tự. */
const WP = defineMessages({
  office: { id: "work.intake.workplace.office", defaultMessage: "Khối văn phòng", description: "Nơi làm: khối văn phòng của chính chuỗi" },
  officeChain: { id: "work.intake.workplace.office-chain", defaultMessage: "Khối văn phòng {chain}", description: "Nơi làm: khối văn phòng của một chuỗi, ở tenant hub; {chain} = tên chuỗi" },
  shop: { id: "work.intake.workplace.shop", defaultMessage: "Shop {chain}", description: "Nơi làm: shop; {chain} = tên chuỗi" },
  pharmacy: { id: "work.intake.workplace.pharmacy", defaultMessage: "Nhà thuốc {chain}", description: "Nơi làm: nhà thuốc; {chain} = tên chuỗi" },
  vaccine: { id: "work.intake.workplace.vaccine", defaultMessage: "Tiêm chủng {chain}", description: "Nơi làm: trung tâm tiêm chủng; {chain} = tên chuỗi" },
  lab: { id: "work.intake.workplace.lab", defaultMessage: "Lab {chain}", description: "Nơi làm: lab; {chain} = tên chuỗi" },
  shopBare: { id: "work.intake.workplace.shop-bare", defaultMessage: "Shop", description: "Nơi làm: shop, khi chưa biết chuỗi (bộ lọc)" },
  pharmacyBare: { id: "work.intake.workplace.pharmacy-bare", defaultMessage: "Nhà thuốc", description: "Nơi làm: nhà thuốc, khi chưa biết chuỗi (bộ lọc)" },
  vaccineBare: { id: "work.intake.workplace.vaccine-bare", defaultMessage: "Tiêm chủng", description: "Nơi làm: tiêm chủng, khi chưa biết chuỗi (bộ lọc)" },
  labBare: { id: "work.intake.workplace.lab-bare", defaultMessage: "Lab", description: "Nơi làm: lab, khi chưa biết chuỗi (bộ lọc)" },
});
const WP_NAMED: Record<Exclude<WorkIntakeWorkplaceMode, "office">, MessageDescriptor> = {
  fptshop: WP.shop, longchau: WP.pharmacy, vaccine: WP.vaccine, lab: WP.lab,
};
const WP_BARE: Record<Exclude<WorkIntakeWorkplaceMode, "office">, MessageDescriptor> = {
  fptshop: WP.shopBare, longchau: WP.pharmacyBare, vaccine: WP.vaccineBare, lab: WP.labBare,
};

/** `hub` = chuỗi khác tenant của phiếu / người xem (tenant `frt`) ⇒ khối văn phòng gọi tên chuỗi. Cùng chuỗi với `story.workplace_label` của server. */
export function workplaceLabel({ mode, chainName, hub = false }: {
  mode: WorkIntakeWorkplaceMode; chainName?: string | null; hub?: boolean;
}): string {
  if (mode === "office") return hub && chainName ? t(WP.officeChain, { chain: chainName }) : t(WP.office);
  return chainName ? t(WP_NAMED[mode], { chain: chainName }) : t(WP_BARE[mode]);
}

/** Nhãn nơi làm của một dòng / phiếu: hub khi chuỗi của việc khác tenant của phiếu. */
export const rowWorkplaceLabel = (r: {
  workplace_mode: WorkIntakeWorkplaceMode; workplace_chain: string; workplace_chain_name: string | null; tenant_id: string;
}): string => workplaceLabel({ mode: r.workplace_mode, chainName: r.workplace_chain_name, hub: r.workplace_chain !== r.tenant_id });
export const modeUnit = (m: WorkIntakeWorkplaceMode): string =>
  t({ office: MODE.officeUnit, fptshop: MODE.fptshopUnit, longchau: MODE.longchauUnit, vaccine: MODE.vaccineUnit, lab: MODE.labUnit }[m]);
const MODE_SYS: Record<Exclude<WorkIntakeWorkplaceMode, "office">, MessageDescriptor> = {
  fptshop: MODE.fptshopSys, longchau: MODE.longchauSys, vaccine: MODE.vaccineSys, lab: MODE.labSys,
};
export const modeStoryHint = (m: WorkIntakeWorkplaceMode): string => t(m === "office" ? MODE.officeStory : MODE.shopStory);
export const modePicLabel = (m: WorkIntakeWorkplaceMode): string => t(m === "office" ? MODE.officePic : MODE.shopPic);

/** Nhãn nơi làm trong select / bản đồ tệp: "Hệ thống nội bộ" đổi theo chế độ (`mode.sys`, P:406, P:389). */
export function whereLabelForMode(where: string, m: WorkIntakeWorkplaceMode): string {
  if (where === "internal_system" && m !== "office") return t(MODE_SYS[m]);
  return whereLabel(where);
}

// ---- cách chạy (RUN P:398) + đơn vị (P:231) -----------------------------------------------------------

const RUN = defineMessages({
  schedule: { id: "work.intake.run.schedule", defaultMessage: "Tự động theo lịch", description: "Chip cách chạy (P:398)" },
  scheduleQ: { id: "work.intake.run.schedule.detail", defaultMessage: "Chạy lúc nào?", description: "Nhãn ô chi tiết của cách chạy theo lịch (P:398)" },
  schedulePh: { id: "work.intake.run.schedule.placeholder", defaultMessage: "Ví dụ: 8 giờ sáng thứ Hai hằng tuần", description: "Gợi ý ô chi tiết (P:398)" },
  on_new_data: { id: "work.intake.run.on-new-data", defaultMessage: "Tự động khi có dữ liệu mới", description: "Chip cách chạy (P:398)" },
  on_new_dataQ: { id: "work.intake.run.on-new-data.detail", defaultMessage: "Dữ liệu mới là gì?", description: "Nhãn ô chi tiết (P:398)" },
  on_new_dataPh: { id: "work.intake.run.on-new-data.placeholder", defaultMessage: "Ví dụ: có email mới, có file mới trong thư mục", description: "Gợi ý ô chi tiết (P:398)" },
  manual: { id: "work.intake.run.manual", defaultMessage: "Tôi bấm chạy khi cần (thủ công)", description: "Chip cách chạy (P:398)" },
  other: { id: "work.intake.run.other", defaultMessage: "Khác", description: "Chip cách chạy khác (P:398)" },
  otherQ: { id: "work.intake.run.other.detail", defaultMessage: "Điều kiện chạy khác là gì?", description: "Nhãn ô chi tiết (P:398)" },
  otherPh: { id: "work.intake.run.other.placeholder", defaultMessage: "Ví dụ: chạy sau khi kế toán chốt sổ, chạy khi tồn kho dưới mức tối thiểu", description: "Gợi ý ô chi tiết (P:398)" },
});

export const RUN_KINDS: readonly WorkIntakeRunKind[] = ["schedule", "on_new_data", "manual", "other"];
export const runLabel = (k: WorkIntakeRunKind): string => t(RUN[k]);
/** Ô chi tiết của cách chạy: `null` khi chip không hỏi chi tiết (thủ công). */
export function runDetail(k: WorkIntakeRunKind): { label: string; placeholder: string } | null {
  switch (k) {
    case "schedule": return { label: t(RUN.scheduleQ), placeholder: t(RUN.schedulePh) };
    case "on_new_data": return { label: t(RUN.on_new_dataQ), placeholder: t(RUN.on_new_dataPh) };
    case "other": return { label: t(RUN.otherQ), placeholder: t(RUN.otherPh) };
    case "manual": return null;
  }
}

const PER = defineMessages({
  day: { id: "work.intake.per.day", defaultMessage: "ngày", description: "Đơn vị thời gian của khối lượng (P:231)" },
  week: { id: "work.intake.per.week", defaultMessage: "tuần", description: "Đơn vị thời gian của khối lượng (P:231)" },
  month: { id: "work.intake.per.month", defaultMessage: "tháng", description: "Đơn vị thời gian của khối lượng (P:231)" },
});
export const VOLUME_PERS: readonly WorkIntakeVolumePer[] = ["day", "week", "month"];
export const perLabel = (p: WorkIntakeVolumePer): string => t(PER[p]);

// ---- 9 mục (NEED_ALL P:290) ---------------------------------------------------------------------------

const NEED = defineMessages({
  title: { id: "work.intake.need.title", defaultMessage: "Việc muốn giao", description: "Mục của thanh tiến độ (P:290)" },
  steps: { id: "work.intake.need.steps", defaultMessage: "Các bước đang làm", description: "Mục của thanh tiến độ (P:290)" },
  input_files: { id: "work.intake.need.input-files", defaultMessage: "File hoặc ảnh ở ít nhất một bước", description: "Mục của thanh tiến độ (P:290)" },
  volume_count: { id: "work.intake.need.volume-count", defaultMessage: "Số lần làm", description: "Mục của thanh tiến độ (P:290)" },
  volume_minutes: { id: "work.intake.need.volume-minutes", defaultMessage: "Phút mỗi lần", description: "Mục của thanh tiến độ (P:290)" },
  run_mode: { id: "work.intake.need.run-mode", defaultMessage: "Chạy tự động hay bấm tay", description: "Mục của thanh tiến độ (P:290)" },
  recipient: { id: "work.intake.need.recipient", defaultMessage: "Kết quả gửi cho ai", description: "Mục của thanh tiến độ (P:290)" },
  pic: { id: "work.intake.need.pic", defaultMessage: "Người quyết định", description: "Mục của thanh tiến độ (P:290)" },
  go_live: { id: "work.intake.need.go-live", defaultMessage: "Ngày cần chạy", description: "Mục của thanh tiến độ (P:290)" },
});
export const needLabel = (k: WorkIntakeChecklistKey): string => t(NEED[k]);

// ---- phiếu 6 RÕ (RO P:431-437, tag P:441) -------------------------------------------------------------

const RO = defineMessages({
  "problem.current": { id: "work.intake.six.problem-current", defaultMessage: "Thực trạng hiện nay", description: "Ô phiếu 6 RÕ (P:432)" },
  "problem.pain": { id: "work.intake.six.problem-pain", defaultMessage: "Khó khăn và số liệu", description: "Ô phiếu 6 RÕ (P:432)" },
  "problem.ask": { id: "work.intake.six.problem-ask", defaultMessage: "Yêu cầu Oshin số làm gì", description: "Ô phiếu 6 RÕ (P:432)" },
  "problem.kpi": { id: "work.intake.six.problem-kpi", defaultMessage: "Hiệu quả kỳ vọng và cách đo", description: "Ô phiếu 6 RÕ (P:432)" },
  "goal.why": { id: "work.intake.six.goal-why", defaultMessage: "Lý do cần làm", description: "Ô phiếu 6 RÕ (P:433)" },
  "goal.systems": { id: "work.intake.six.goal-systems", defaultMessage: "Làm trên hệ thống nào", description: "Ô phiếu 6 RÕ (P:433)" },
  "goal.users": { id: "work.intake.six.goal-users", defaultMessage: "Ai sử dụng kết quả", description: "Ô phiếu 6 RÕ (P:433)" },
  "deadline.target": { id: "work.intake.six.deadline-target", defaultMessage: "Thời gian mong muốn và lý do", description: "Ô phiếu 6 RÕ (P:434)" },
  "deadline.roadmap": { id: "work.intake.six.deadline-roadmap", defaultMessage: "Lộ trình: thử trước ở đâu, hay áp dụng toàn bộ", description: "Ô phiếu 6 RÕ (P:434)" },
  "output.steps": { id: "work.intake.six.output-steps", defaultMessage: "Các bước nghiệp vụ", description: "Ô phiếu 6 RÕ (P:435)" },
  "output.result": { id: "work.intake.six.output-result", defaultMessage: "Kết quả mong đợi", description: "Ô phiếu 6 RÕ (P:435)" },
  "owner.pic": { id: "work.intake.six.owner-pic", defaultMessage: "Người quyết định cuối cùng", description: "Ô phiếu 6 RÕ (P:436)" },
  "owner.teacher": { id: "work.intake.six.owner-teacher", defaultMessage: "Người dạy việc cho Oshin số", description: "Ô phiếu 6 RÕ (P:436)" },
  "owner.units": { id: "work.intake.six.owner-units", defaultMessage: "Phòng ban liên quan", description: "Ô phiếu 6 RÕ (P:436)" },
  budget: { id: "work.intake.six.budget", defaultMessage: "Nguồn và loại ngân sách", description: "Ô phiếu 6 RÕ (P:437)" },
});
export const sixClearLabel = (f: WorkIntakeSixClearFieldId): string => t(RO[f]);

const RO_GROUP = defineMessages({
  problem: { id: "work.intake.six.group.problem", defaultMessage: "1. Rõ bài toán", description: "Nhóm phiếu 6 RÕ (P:432)" },
  goal: { id: "work.intake.six.group.goal", defaultMessage: "2. Rõ mục tiêu", description: "Nhóm phiếu 6 RÕ (P:433)" },
  deadline: { id: "work.intake.six.group.deadline", defaultMessage: "3. Rõ thời hạn", description: "Nhóm phiếu 6 RÕ (P:434)" },
  output: { id: "work.intake.six.group.output", defaultMessage: "4. Rõ kết quả đầu ra", description: "Nhóm phiếu 6 RÕ (P:435)" },
  owner: { id: "work.intake.six.group.owner", defaultMessage: "5. Rõ người phụ trách", description: "Nhóm phiếu 6 RÕ (P:436)" },
  budget: { id: "work.intake.six.group.budget", defaultMessage: "6. Rõ ngân sách", description: "Nhóm phiếu 6 RÕ (P:437)" },
});
const RO_GROUP_SHORT = defineMessages({
  problem: { id: "work.intake.six.group-short.problem", defaultMessage: "Rõ bài toán", description: "Mục rail tiến độ 6 RÕ (tên nhóm bỏ số, P:444)" },
  goal: { id: "work.intake.six.group-short.goal", defaultMessage: "Rõ mục tiêu", description: "Mục rail tiến độ 6 RÕ (P:444)" },
  deadline: { id: "work.intake.six.group-short.deadline", defaultMessage: "Rõ thời hạn", description: "Mục rail tiến độ 6 RÕ (P:444)" },
  output: { id: "work.intake.six.group-short.output", defaultMessage: "Rõ kết quả đầu ra", description: "Mục rail tiến độ 6 RÕ (P:444)" },
  owner: { id: "work.intake.six.group-short.owner", defaultMessage: "Rõ người phụ trách", description: "Mục rail tiến độ 6 RÕ (P:444)" },
  budget: { id: "work.intake.six.group-short.budget", defaultMessage: "Rõ ngân sách", description: "Mục rail tiến độ 6 RÕ (P:444)" },
});

/** 6 nhóm theo tiền tố khoá (`problem.*` …), thứ tự lần đầu gặp trong danh sách ô của server. */
export type SixClearGroup = keyof typeof RO_GROUP;
export const sixClearGroupOf = (f: WorkIntakeSixClearFieldId): SixClearGroup => f.split(".")[0] as SixClearGroup;
export const sixClearGroupTitle = (g: SixClearGroup): string => t(RO_GROUP[g]);
export const sixClearGroupShort = (g: SixClearGroup): string => t(RO_GROUP_SHORT[g]);

const TAG = defineMessages({
  override: { id: "work.intake.six.tag.override", defaultMessage: "Anh/chị đã sửa", description: "Nhãn trạng thái ô 6 RÕ (P:441)" },
  story: { id: "work.intake.six.tag.story", defaultMessage: "Điền sẵn từ lời kể", description: "Nhãn trạng thái ô 6 RÕ (P:441)" },
  answer: { id: "work.intake.six.tag.answer", defaultMessage: "Điền sẵn từ câu xác nhận", description: "Nhãn trạng thái ô 6 RÕ (P:441)" },
  suggested: { id: "work.intake.six.tag.suggested", defaultMessage: "Gợi ý của Oshin số", description: "Nhãn trạng thái ô 6 RÕ (P:441)" },
  missing: { id: "work.intake.six.tag.missing", defaultMessage: "Cần anh/chị điền", description: "Nhãn trạng thái ô 6 RÕ (P:442)" },
  optional: { id: "work.intake.six.tag.optional", defaultMessage: "Không bắt buộc", description: "Nhãn trạng thái ô 6 RÕ (P:442)" },
});
/** Nhãn + class biến thể của tag (`SRC` P:440: story/override ⇒ `u`, answer ⇒ `a`, optional ⇒ `n`, còn lại nền accent). */
export function sixClearTag(state: WorkIntakeSixClearState): { label: string; variant: "" | "u" | "a" | "n" } {
  const variant = state === "story" || state === "override" ? "u" : state === "answer" ? "a" : state === "optional" ? "n" : "";
  return { label: t(TAG[state]), variant };
}

// ---- nhãn nguồn câu hỏi (spec §Design "Hợp đồng câu hỏi") ---------------------------------------------

const SOURCE = defineMessages({
  scale: { id: "work.intake.question.from.scale", defaultMessage: "Để xếp ưu tiên", description: "Nhãn nguồn của câu hỏi đơn vị khác (P:297)" },
  missing: { id: "work.intake.question.from.missing", defaultMessage: "Chưa thấy trong lời kể", description: "Nhãn nguồn câu hỏi (P:295)" },
  file: { id: "work.intake.question.from.file", defaultMessage: "Kiểm tra file đã gửi", description: "Nhãn nguồn câu hỏi (P:292)" },
  story: { id: "work.intake.question.from.story", defaultMessage: "Từ lời kể", description: "Nhãn nguồn câu hỏi (P:293)" },
  story_table: { id: "work.intake.question.from.story-table", defaultMessage: "Từ lời kể và cột trong file", description: "Nhãn nguồn câu hỏi có file bảng (P:312)" },
  story_image: { id: "work.intake.question.from.story-image", defaultMessage: "Từ lời kể và ảnh", description: "Nhãn nguồn câu hỏi có ảnh (P:343)" },
});
export const sourceLabel = (k: SourceLabelKind): string => t(SOURCE[k]);

// ---- sơ đồ luồng (P:378-384, P:428) -------------------------------------------------------------------

const FLOW = defineMessages({
  waitConfirm: { id: "work.intake.flow.wait-confirm", defaultMessage: "Chờ xác nhận", description: "Dòng phụ node sơ đồ khi câu chưa trả lời (P:428)" },
  waitHow: { id: "work.intake.flow.wait-how", defaultMessage: "Chờ xác nhận cách lấy", description: "Dòng phụ node nguồn khi chưa biết cách lấy (P:427)" },
  sendTo: { id: "work.intake.flow.send-to", defaultMessage: "gửi {to}", description: "Dòng phụ node kết quả; {to} = người nhận (P:428)" },
  waitReviewer: { id: "work.intake.flow.wait-reviewer", defaultMessage: "chờ xác nhận người duyệt", description: "Dòng phụ node kết quả khi chưa biết người duyệt (P:428)" },
  defaultResult: { id: "work.intake.flow.default-result", defaultMessage: "Kết quả", description: "Tên kết quả khi chưa bước nào ghi 'có gì trong tay' (D7)" },
  noFile: { id: "work.intake.flow.no-file", defaultMessage: "Chưa có file", description: "Node nguồn khi chưa có tệp (P:377)" },
  tagSrc: { id: "work.intake.flow.tag.src", defaultMessage: "Lấy dữ liệu", description: "Nhãn làn nguồn của sơ đồ (P:378)" },
  tagDo: { id: "work.intake.flow.tag.do", defaultMessage: "Xử lý", description: "Nhãn làn xử lý của sơ đồ (P:380)" },
  tagOut: { id: "work.intake.flow.tag.out", defaultMessage: "Trả kết quả", description: "Nhãn làn kết quả của sơ đồ (P:381)" },
});

export const flowNoFile = (): string => t(FLOW.noFile);
export const flowTag = (kind: "src" | "do" | "out"): string => t({ src: FLOW.tagSrc, do: FLOW.tagDo, out: FLOW.tagOut }[kind]);

/** `IntakeCopy` của model (chữ đi qua `t()`; dựng lại mỗi lần render để theo ngôn ngữ đang chọn). */
export function intakeCopy(): IntakeCopy {
  return {
    whereLabel,
    defaultResult: t(FLOW.defaultResult),
    flow: {
      waitConfirm: t(FLOW.waitConfirm), waitHow: t(FLOW.waitHow), sendTo: (to) => t(FLOW.sendTo, { to }),
      waitReviewer: t(FLOW.waitReviewer),
    },
  };
}
