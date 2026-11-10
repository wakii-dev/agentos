/**
 * Office zones (scene metres, origin = floor centre, +z = front/entrance side). DEMO layout; names
 * follow where the digital workers belong. Names go on the hanging zone signs, so keep them short:
 * long ones shrink until they are hard to read.
 *
 * Stage 6B: ten team pods over three floors (src/demo/layout.ts; the floor of a zone is
 * `DEPARTMENT_FLOOR`). A zone frames its pods with 1.5 m to spare; AMS & IT spans the three IT pods of
 * the back row. The executive zone holds no desks: it is the executive meeting space on the
 * back-office floor, beside the Finance pod.
 */
import type { Department, DepartmentId } from "@/domain/types";

/** A zone around pods whose heads sit at row `zHead`, `cols` pods wide centred on `x`. */
const around = (x: number, zHead: number, cols = 1) => ({ x, z: zHead - 2.25, w: 10 * cols, d: 8 });

export const DEPARTMENTS: Department[] = [
  { id: "executive", name: { vi: "Khu điều hành", en: "Executive" }, token: "executive", color: "#a78bfa", zone: { x: 15, z: 1.2, w: 9, d: 7 } },
  { id: "it_ops", name: { vi: "Vận hành AMS & CNTT", en: "AMS & IT Operations" }, token: "it-ops", color: "#22d3ee", zone: around(-5, -7, 3) },
  { id: "finance", name: { vi: "Tài chính & Đối soát", en: "Finance Reconciliation" }, token: "finance", color: "#34d399", zone: around(5, 2.2) },
  { id: "hr", name: { vi: "Nhân sự", en: "Human Resources" }, token: "hr", color: "#f472b6", zone: around(15, -7) },
  { id: "legal", name: { vi: "Pháp chế & Lao động", en: "Legal & Labour Relations" }, token: "legal", color: "#93a4d4", zone: around(-15, 11.4) },
  { id: "business_ops", name: { vi: "Vận hành chuỗi", en: "Store-Chain Operations" }, token: "business-ops", color: "#fb923c", zone: around(-5, 2.2) },
  { id: "fpt_shop", name: { vi: "FPT Shop", en: "FPT Shop" }, token: "fpt-shop", color: "#f87171", zone: { x: 10, z: 4.55, w: 20, d: 17.2 } },
  { id: "pharmacy", name: { vi: "Nhà thuốc Long Châu", en: "Long Châu Pharmacies" }, token: "pharmacy", color: "#60a5fa", zone: { x: -10, z: -4.65, w: 20, d: 17.2 } },
  { id: "vaccination", name: { vi: "Tiêm chủng Long Châu", en: "Long Châu Vaccination" }, token: "vaccination", color: "#2dd4bf", zone: around(15, 2.2) },
];

export const DEPARTMENT_BY_ID: Record<DepartmentId, Department> = Object.fromEntries(
  DEPARTMENTS.map((d) => [d.id, d]),
) as Record<DepartmentId, Department>;
