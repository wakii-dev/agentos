/**
 * Hàm thuần của sơ đồ tổ chức. Cây mẫu dựng theo đúng shape
 * `services/api/routes_org_chart.py::_assemble`.
 */
import { describe, expect, it } from "vitest";
import type { OrgChartWorker, OrgUnitNode } from "@/lib/workforceApi";
import { countVisibleWorkers, filterOrgTree, findJobRoleSkillTypes, flattenOrgUnitOptions, jobRoleOptions } from "@/components/workforce/orgChartModel";

function worker(id: string, name: string): OrgChartWorker {
  return { worker_id: id, display_name: name, visibility: "tenant", workplace: "cluster", delegation_level: 1, status: "active" };
}

const anKe = worker("wk_01", "An Kế");
const anThue = worker("wk_02", "An Thuế");
const anKho = worker("wk_03", "An Kho");

const TREE: OrgUnitNode[] = [
  {
    org_unit_id: "ou_fin", tenant_id: "ho", slug: "finance", name: "Khối Tài chính", kind: "division",
    head_sub: null, job_roles: [], workers: [], worker_count: 3,
    children: [
      {
        org_unit_id: "ou_acc", tenant_id: "ho", slug: "accounting", name: "Phòng Kế toán", kind: "department",
        head_sub: null,
        job_roles: [
          { job_role_id: "jr_led", name: "Kế toán tổng hợp", default_skill_types: ["transform", "reconcile"], delegation_level: 2, workers: [anKe] },
          { job_role_id: "jr_tax", name: "Kế toán thuế", default_skill_types: [], delegation_level: 3, workers: [anThue] },
        ],
        workers: [anKe, anThue, anKho], children: [], worker_count: 3,
      },
    ],
  },
  {
    org_unit_id: null, tenant_id: "ho", slug: "unassigned", name: "Chưa thuộc bộ phận", kind: "unit",
    head_sub: null, job_roles: [], workers: [worker("wk_09", "An Vận hành")], children: [], worker_count: 1,
  },
];

describe("filterOrgTree", () => {
  it("không có từ khoá thì trả cây gốc nguyên vẹn", () => {
    expect(filterOrgTree(TREE, "   ")).toBe(TREE);
  });

  it("giữ nhánh cha khi chỉ bộ phận con khớp", () => {
    const out = filterOrgTree(TREE, "Kế toán");
    expect(out).toHaveLength(1);
    expect(out[0].name).toBe("Khối Tài chính");
    expect(out[0].children.map((c) => c.name)).toEqual(["Phòng Kế toán"]);
  });

  it("bộ phận khớp thì giữ TRỌN nhân sự bên trong", () => {
    const dept = filterOrgTree(TREE, "Phòng Kế toán")[0].children[0];
    expect(dept.workers.map((w) => w.display_name)).toEqual(["An Kế", "An Thuế", "An Kho"]);
    expect(dept.job_roles).toHaveLength(2);
  });

  it("tìm theo tên nhân viên số thì chỉ giữ người khớp", () => {
    const out = filterOrgTree(TREE, "An Thuế");
    const dept = out[0].children[0];
    expect(dept.workers.map((w) => w.worker_id)).toEqual(["wk_02"]);
    expect(dept.job_roles.map((r) => r.job_role_id)).toEqual(["jr_tax"]);
    // Rổ "Chưa thuộc bộ phận" không khớp ⇒ bị loại khỏi kết quả.
    expect(out).toHaveLength(1);
  });

  it("tìm được theo mã loại kỹ năng của chức danh", () => {
    const roles = filterOrgTree(TREE, "reconcile")[0].children[0].job_roles;
    expect(roles.map((r) => r.job_role_id)).toEqual(["jr_led"]);
  });

  it("không khớp gì thì trả mảng rỗng, KHÔNG trả cây gốc", () => {
    expect(filterOrgTree(TREE, "marketing")).toEqual([]);
  });

  it("không đổi cây gốc (thuần)", () => {
    const before = JSON.stringify(TREE);
    filterOrgTree(TREE, "An Kế");
    expect(JSON.stringify(TREE)).toBe(before);
  });
});

describe("countVisibleWorkers", () => {
  it("đếm nhân viên số của cả cây sau lọc (gồm rổ chưa thuộc bộ phận)", () => {
    expect(countVisibleWorkers(TREE)).toBe(4);
    expect(countVisibleWorkers(filterOrgTree(TREE, "An Thuế"))).toBe(1);
  });
});

describe("findJobRoleSkillTypes", () => {
  it("tìm được chức danh ở nhánh con", () => {
    expect(findJobRoleSkillTypes(TREE, "jr_led")).toEqual(["transform", "reconcile"]);
  });

  it("chức danh khai rỗng khác với chức danh không tồn tại", () => {
    expect(findJobRoleSkillTypes(TREE, "jr_tax")).toEqual([]);
    expect(findJobRoleSkillTypes(TREE, "jr_bay_gio_khong_co")).toBeNull();
    expect(findJobRoleSkillTypes(TREE, null)).toBeNull();
  });
});

describe("flattenOrgUnitOptions", () => {
  it("làm phẳng theo thứ tự cha trước con, nhãn kèm đường dẫn", () => {
    const out = flattenOrgUnitOptions(TREE);
    expect(out.map((u) => u.org_unit_id)).toEqual(["ou_fin", "ou_acc"]);
    expect(out[1].label).toBe("Khối Tài chính › Phòng Kế toán");
    expect(out[1].name).toBe("Phòng Kế toán");
  });

  it("LOẠI rổ org_unit_id=null — gán vào đó là 422 unknown org_unit", () => {
    expect(flattenOrgUnitOptions(TREE).some((u) => u.name === "Chưa thuộc bộ phận")).toBe(false);
  });
});

describe("jobRoleOptions", () => {
  it("chưa chọn bộ phận thì lấy chức danh cả cây", () => {
    expect(jobRoleOptions(TREE, null).map((r) => r.job_role_id)).toEqual(["jr_led", "jr_tax"]);
  });

  it("chọn bộ phận thì chỉ chức danh của đúng bộ phận đó", () => {
    expect(jobRoleOptions(TREE, "ou_acc").map((r) => r.job_role_id)).toEqual(["jr_led", "jr_tax"]);
    // Khối cha không khai chức danh riêng ⇒ rỗng, không "mượn" của phòng con.
    expect(jobRoleOptions(TREE, "ou_fin")).toEqual([]);
  });

  it("bộ phận không tồn tại thì rỗng, không âm thầm trả cả cây", () => {
    expect(jobRoleOptions(TREE, "ou_khong_co")).toEqual([]);
  });

  it("một chức danh ở nhiều nhánh chỉ hiện một lần", () => {
    const shared = TREE[0].children[0].job_roles[0];
    const twice: OrgUnitNode[] = [
      { ...TREE[0], children: [...TREE[0].children, { ...TREE[0].children[0], org_unit_id: "ou_acc2", name: "Kế toán 2", job_roles: [shared] }] },
    ];
    expect(jobRoleOptions(twice, null).filter((r) => r.job_role_id === "jr_led")).toHaveLength(1);
  });
});
