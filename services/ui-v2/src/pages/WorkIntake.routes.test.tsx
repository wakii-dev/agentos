/**
 * spec work-intake T-22 (§FE IA): bảng route THẬT của `App.tsx` cho "Đăng ký Oshin số" — mỗi đường mở đúng màn
 * (qua trang nạp lười) với đúng `view` / `intakeId`; segment tĩnh new/mine/manage thắng `:id`. Vỏ `AppShell` và
 * các component màn được thay stub để chỉ kiểm hợp đồng route (đỏ khi gỡ/đổi một route).
 */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import App from "@/App";

vi.mock("@/lib/api", () => ({ api: { isAuthed: () => true } }));
vi.mock("@/components/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
vi.mock("@/styles/work-intake.css", () => ({}));
vi.mock("@/components/workIntake/WorkIntakeShell", () => ({
  WorkIntakeShell: ({ view, intakeId }: { view: string; intakeId: string | null }) => <p>{`shell:${view}:${intakeId ?? "null"}`}</p>,
}));
vi.mock("@/components/workIntake/MyIntakeList", () => ({ MyIntakeList: () => <p>mine</p> }));
vi.mock("@/components/workIntake/IntakeDetail", () => ({ IntakeDetail: ({ intakeId }: { intakeId: string }) => <p>{`detail:${intakeId}`}</p> }));
vi.mock("@/components/workIntake/ManageList", () => ({ ManageList: () => <p>manage-list</p> }));
vi.mock("@/components/workIntake/ManageDetail", () => ({ ManageDetail: ({ intakeId }: { intakeId: string }) => <p>{`manage-detail:${intakeId}`}</p> }));

describe("route Đăng ký Oshin số (spec work-intake §FE IA)", () => {
  it.each([
    ["/work-intake", "shell:home:null"],
    ["/work-intake/new", "shell:story:null"],
    ["/work-intake/wi-1/story", "shell:story:wi-1"],
    ["/work-intake/wi-1/questions", "shell:questions:wi-1"],
    ["/work-intake/wi-1/six-clear", "shell:six-clear:wi-1"],
    ["/work-intake/mine", "mine"],
    ["/work-intake/wi-1", "detail:wi-1"],
    ["/work-intake/manage", "manage-list"],
    ["/work-intake/manage/wi-1", "manage-detail:wi-1"],
  ])("%s ⇒ %s", async (path, marker) => {
    render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>);
    expect(await screen.findByText(marker)).toBeTruthy();
    expect(screen.queryByTestId("not-found")).toBeNull();
  });

  it("/work-intake/wi-1/khong-co ⇒ Không tìm thấy (không có route đoán mò)", async () => {
    render(<MemoryRouter initialEntries={["/work-intake/wi-1/khong-co"]}><App /></MemoryRouter>);
    expect(await screen.findByTestId("not-found")).toBeTruthy();
  });
});

describe("App.tsx nạp LƯỜI mọi trang Đăng ký Oshin số (review-s3 F-5)", () => {
  const src = readFileSync(join(process.cwd(), "src/App.tsx"), "utf8");
  const pages = readdirSync(join(process.cwd(), "src/pages"))
    .filter((f) => /^WorkIntake\w*\.tsx$/.test(f) && !f.includes(".test."))
    .map((f) => f.replace(/\.tsx$/, ""));

  it("không có import tĩnh nào của @/pages/WorkIntake* (kể cả import type / re-export)", () => {
    expect(pages.length).toBeGreaterThan(0);
    const statics = [...src.matchAll(/^\s*(?:import|export)\b[^;]*?\bfrom\s*["']@\/pages\/(WorkIntake\w*)["']/gm)].map((m) => m[1]);
    const bare = [...src.matchAll(/^\s*import\s*["']@\/pages\/(WorkIntake\w*)["']/gm)].map((m) => m[1]);
    expect([...statics, ...bare]).toEqual([]);
  });

  it("mỗi trang WorkIntake* trong src/pages được nạp qua lazy(() => import(...))", () => {
    const lazies = new Set([...src.matchAll(/lazy\(\s*\(\)\s*=>\s*import\(\s*["']@\/pages\/(WorkIntake\w*)["']\s*\)/g)].map((m) => m[1]));
    expect([...lazies].sort()).toEqual([...pages].sort());
  });
});
