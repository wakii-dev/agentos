/**
 * Màn "Thiết bị" (spec R-2). Mỗi case khoá một hành vi CÓ THẬT ở ranh giới với
 * `routes_devices.py` / `routes_device_grants.py`, không chỉ "render ra chữ":
 *
 *  • vocab enum (`STATUS_VALUES`, `CAPABILITY_VALUES`) hiện bằng tiếng Việt;
 *  • lọc + phân trang đi vào QUERY của `GET /devices` (server-side keyset);
 *  • `scope=tenant` chỉ mở cho `devices.manage`;
 *  • liên kết máy = phát deep link rồi DỪNG (Portal không gọi `/devices/enroll`);
 *  • cấp thư mục = PUT **thay thế toàn bộ**, và lỗi 400 của backend hiện nguyên văn;
 *  • thu hồi = PATCH `status:"revoked"` + lý do, rồi làm mới danh sách.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { DevicesPage } from "@/pages/Devices";
import { ApiError } from "@/lib/http";
import { devicesApi, type Device, type DevicePage } from "@/lib/devicesApi";
import { deviceWriteApi } from "@/lib/deviceWriteApi";
import { NAV_ITEMS, activeNavPath } from "@/lib/nav";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: { me: vi.fn(), isAuthed: () => true, currentUser: () => ({ username: "finance.lead" }) },
}));

vi.mock("@/lib/devicesApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/devicesApi")>();
  return {
    ...actual,
    devicesApi: {
      listDevices: vi.fn(),
      createPairing: vi.fn(),
      revokeDevice: vi.fn(),
      replaceGrants: vi.fn(),
    },
  };
});

// Khu R-13 trên cùng trang (xác nhận gửi biểu mẫu / tự duyệt) có test riêng ở
// `components/devices/*.test.tsx`; ở đây chỉ chặn mạng, trả danh sách rỗng.
vi.mock("@/lib/deviceWriteApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/deviceWriteApi")>();
  return {
    ...actual,
    deviceWriteApi: {
      listConfirmations: vi.fn().mockResolvedValue({ items: [] }),
      decide: vi.fn(),
      listStanding: vi.fn().mockResolvedValue({ items: [], standing_enabled: true }),
      revokeStanding: vi.fn(),
    },
  };
});

// Thẻ "Tải RAI Cowork" (spec cowork-appcenter-distribution R-6) có test riêng ở
// `components/devices/CoworkDownloadCard.test.tsx`; ở đây mọi nền tảng "chưa có bản" ⇒
// thẻ không thêm `role=alert` và không gọi mạng thật.
vi.mock("@/lib/coworkReleasesApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/coworkReleasesApi")>();
  return {
    ...actual,
    coworkReleasesApi: {
      latest: vi.fn(async (platform: string) => ({
        platform, version_id: null, version: null, version_code: null, release_notes: null,
        is_force: false, show_popup: false, update_available: false,
      })),
      downloadLink: vi.fn(),
    },
  };
});

function device(id: string, name: string, over: Partial<Device> = {}): Device {
  return {
    device_id: id,
    display_name: name,
    user_sub: "finance.lead",
    os_info: { os: "macos", ver: "unknown", arch: "aarch64", app_version: "0.1.9" },
    capabilities: ["record_web", "replay_web"],
    status: "active",
    credential_kid: "kid_1",
    pubkey_fp: "fp_1",
    last_seen_at: "2026-10-19T09:00:00Z",
    created_at: "2026-10-18T09:00:00Z",
    revoked_at: null,
    revoke_reason: null,
    online: true,
    ...over,
  };
}

const page = (items: Device[], over: Partial<DevicePage> = {}): DevicePage =>
  ({ items, next_cursor: null, has_more: false, ...over });

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter><DevicesPage /></MemoryRouter>
    </QueryClientProvider>,
  );
}

/** Mọi role đã đăng nhập đều có `devices.link`; `devices.manage` là của IT. */
const asUser = () =>
  vi.mocked(api.me).mockResolvedValue({ username: "finance.lead", capabilities: ["devices.link"] });
const asIt = () =>
  vi.mocked(api.me).mockResolvedValue({
    username: "it.admin", capabilities: ["devices.link", "devices.manage"],
  });

describe("trang Thiết bị — danh sách", () => {
  beforeEach(() => {
    asUser();
    vi.mocked(devicesApi.listDevices).mockReset();
  });

  it("hiện tên máy, trạng thái, kết nối, OS và quyền bằng tiếng Việt (không lộ enum)", async () => {
    vi.mocked(devicesApi.listDevices).mockResolvedValue(page([device("dev_1", "Laptop công ty")]));
    renderPage();

    // Scope vào THẺ MÁY: ô lọc trạng thái cũng chứa đúng những nhãn này, nên
    // assert ở phạm vi màn sẽ "đúng" cả khi thẻ chưa render (false-pass).
    const card = await screen.findByRole("region", { name: "Laptop công ty" });
    // U-7 (ui-ux-polish-wave-1): máy active chỉ hiện chip kết nối, không lặp chip "Đang dùng" cạnh nó.
    expect(within(card).queryByText("Đang dùng")).toBeNull();
    expect(within(card).getByText("Đang kết nối")).toBeTruthy();
    // `ver: "unknown"` bị bỏ (host khai thật thay vì bịa số bản) — không hiện "unknown".
    expect(within(card).getByText(/macos · aarch64/)).toBeTruthy();
    expect(within(card).queryByText(/unknown/)).toBeNull();
    expect(within(card).getByText("Ghi thao tác web")).toBeTruthy();
    expect(within(card).getByText("Chạy lại thao tác web")).toBeTruthy();
    expect(within(card).queryByText("replay_web")).toBeNull();
  });

  it("có khu 'Tự duyệt gửi biểu mẫu' (R-13) cuối trang", async () => {
    vi.mocked(devicesApi.listDevices).mockResolvedValue(page([]));
    renderPage();
    expect(await screen.findByRole("heading", { name: "Tự duyệt gửi biểu mẫu" })).toBeTruthy();
    await waitFor(() => expect(deviceWriteApi.listStanding).toHaveBeenCalled());
  });

  it("có thẻ 'Tải RAI Cowork' (cowork-appcenter-distribution R-6) ngay trên trang, không qua mục nav riêng", async () => {
    vi.mocked(devicesApi.listDevices).mockResolvedValue(page([]));
    renderPage();
    expect(await screen.findByRole("region", { name: "Tải RAI Cowork" })).toBeTruthy();
    expect(NAV_ITEMS.some((n) => /cowork/i.test(n.to) || /cowork/i.test(n.label))).toBe(false);
  });

  it("`online=false` nói 'Không kết nối' chứ không im lặng (server tính, FE không tự suy)", async () => {
    vi.mocked(devicesApi.listDevices).mockResolvedValue(
      page([device("dev_1", "Máy cũ", { online: false, last_seen_at: null })]),
    );
    renderPage();
    const card = await screen.findByRole("region", { name: "Máy cũ" });
    expect(within(card).getByText("Không kết nối")).toBeTruthy();
  });

  it("máy đã thu hồi hiện lý do và KHÔNG còn nút thu hồi/cấp quyền", async () => {
    vi.mocked(devicesApi.listDevices).mockResolvedValue(page([
      device("dev_1", "Máy mất", {
        status: "revoked", revoked_at: "2026-10-19T10:00:00Z",
        revoke_reason: "Máy bị mất", online: false,
      }),
    ]));
    renderPage();
    const card = await screen.findByRole("region", { name: "Máy mất" });
    expect(within(card).getByText("Đã thu hồi")).toBeTruthy();
    // U-7: máy đã thu hồi chỉ hiện chip trạng thái, không kèm chip "Không kết nối".
    expect(within(card).queryByText("Không kết nối")).toBeNull();
    expect(within(card).queryByText("Đang kết nối")).toBeNull();
    expect(within(card).getByText(/Máy bị mất/)).toBeTruthy();
    expect(within(card).queryByRole("button", { name: /Thu hồi máy Máy mất/ })).toBeNull();
    expect(within(card).queryByRole("button", { name: /Cấp quyền thư mục cho máy Máy mất/ })).toBeNull();
  });

  it("máy chưa 'Đang dùng' (chờ liên kết / hết hiệu lực) KHÔNG mời cấp thư mục — backend 409 (review P3)", async () => {
    // `routes_device_grants` từ chối mọi máy `status != "active"` bằng 409 kèm câu "Máy đã
    // bị thu hồi…" — với máy CHỜ LIÊN KẾT câu đó còn sai sự thật. Không mời bấm vào lỗi.
    vi.mocked(devicesApi.listDevices).mockResolvedValue(page([
      device("dev_1", "Máy chờ", { status: "pending", online: false }),
      device("dev_2", "Máy cũ", { status: "expired", online: false }),
    ]));
    renderPage();
    for (const name of ["Máy chờ", "Máy cũ"]) {
      const card = await screen.findByRole("region", { name });
      expect(within(card).queryByRole("button", { name: `Cấp quyền thư mục cho máy ${name}` })).toBeNull();
      // Thu hồi vẫn được — dọn một máy chờ/hết hạn là thao tác hợp lệ.
      expect(within(card).getByRole("button", { name: `Thu hồi máy ${name}` })).toBeTruthy();
    }
  });

  it("lọc ở SERVER: trạng thái và 'hiện cả máy đã thu hồi' đi vào query GET /devices", async () => {
    vi.mocked(devicesApi.listDevices).mockResolvedValue(page([device("dev_1", "Laptop công ty")]));
    renderPage();
    await screen.findByText("Laptop công ty");

    await userEvent.selectOptions(screen.getByLabelText("Trạng thái"), "revoked");
    await waitFor(() =>
      expect(vi.mocked(devicesApi.listDevices)).toHaveBeenCalledWith(
        expect.objectContaining({ status: "revoked", scope: "mine" }),
      ));

    await userEvent.click(screen.getByLabelText("Hiện cả máy đã thu hồi"));
    await waitFor(() =>
      expect(vi.mocked(devicesApi.listDevices)).toHaveBeenLastCalledWith(
        expect.objectContaining({ include_revoked: true }),
      ));
  });

  it("phân trang keyset: 'Xem thêm' gửi next_cursor và cộng dồn kết quả", async () => {
    vi.mocked(devicesApi.listDevices)
      .mockResolvedValueOnce(page([device("dev_1", "Máy một")], { next_cursor: "cur_2", has_more: true }))
      .mockResolvedValueOnce(page([device("dev_2", "Máy hai")]));
    renderPage();
    await screen.findByText("Máy một");

    await userEvent.click(screen.getByRole("button", { name: "Xem thêm" }));

    await waitFor(() =>
      expect(vi.mocked(devicesApi.listDevices)).toHaveBeenLastCalledWith(
        expect.objectContaining({ cursor: "cur_2" }),
      ));
    expect(await screen.findByText("Máy hai")).toBeTruthy();
    expect(screen.getByText("Máy một")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Xem thêm" })).toBeNull();
  });

  it("danh sách rỗng thì chỉ đường, không để màn trắng", async () => {
    vi.mocked(devicesApi.listDevices).mockResolvedValue(page([]));
    renderPage();
    expect(await screen.findByText("Chưa có máy nào được liên kết")).toBeTruthy();
  });

  it("lỗi tải thì hiện thông điệp tiếng Việt của backend, không im lặng", async () => {
    vi.mocked(devicesApi.listDevices).mockRejectedValue(
      new ApiError(503, "Service Unavailable",
        JSON.stringify({ detail: "Chưa cấu hình EDGE_GATEWAY_URL." })),
    );
    renderPage();
    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent", "Chưa cấu hình EDGE_GATEWAY_URL.",
    );
  });
});

describe("trang Thiết bị — phạm vi IT", () => {
  beforeEach(() => {
    vi.mocked(devicesApi.listDevices).mockReset();
    vi.mocked(devicesApi.listDevices).mockResolvedValue(page([device("dev_1", "Laptop công ty")]));
  });

  it("không có devices.manage thì KHÔNG mời bấm 'cả pháp nhân' (route sẽ trả 403)", async () => {
    asUser();
    renderPage();
    await screen.findByText("Laptop công ty");
    expect(screen.queryByLabelText("Xem máy của cả pháp nhân (IT)")).toBeNull();
  });

  it("có devices.manage thì bật được scope=tenant", async () => {
    asIt();
    renderPage();
    await screen.findByText("Laptop công ty");

    await userEvent.click(await screen.findByLabelText("Xem máy của cả pháp nhân (IT)"));
    await waitFor(() =>
      expect(vi.mocked(devicesApi.listDevices)).toHaveBeenLastCalledWith(
        expect.objectContaining({ scope: "tenant" }),
      ));
  });
});

describe("trang Thiết bị — liên kết máy mới", () => {
  beforeEach(() => {
    asUser();
    vi.mocked(devicesApi.listDevices).mockReset();
    vi.mocked(devicesApi.listDevices).mockResolvedValue(page([]));
    vi.mocked(devicesApi.createPairing).mockReset();
  });

  it("phát deep link kèm tên máy + quyền đã chọn, rồi DỪNG ở link (Portal không enrol)", async () => {
    vi.mocked(devicesApi.createPairing).mockResolvedValue({
      pairing_id: "pr_1",
      deep_link: "agentos-cowork://pair?token=abc",
      expires_at: "2026-10-19T10:10:00Z",
    });
    renderPage();

    await userEvent.click(screen.getByRole("button", { name: /Liên kết máy mới/ }));
    const dialog = screen.getByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Tên máy"), "Laptop công ty");
    // Mặc định là 2 quyền web; bật thêm đọc tệp.
    await userEvent.click(within(dialog).getByLabelText("Đọc tệp trong thư mục được cấp"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Phát link liên kết" }));

    await waitFor(() =>
      expect(vi.mocked(devicesApi.createPairing)).toHaveBeenCalledWith({
        display_name: "Laptop công ty",
        requested_caps: ["record_web", "replay_web", "file.read"],
      }));
    // Link hiện nguyên văn để copy, kèm hạn dùng — và nói rõ bước sau ở trên MÁY.
    expect(await screen.findByDisplayValue("agentos-cowork://pair?token=abc")).toBeTruthy();
    expect(screen.getByText(/trên chính máy đó/)).toBeTruthy();
    // KHÔNG có đường enrol nào ở Portal: client không hề khai hàm đó.
    expect("enroll" in devicesApi).toBe(false);
  });

  it("chưa nhập tên máy thì không cho phát link", async () => {
    renderPage();
    await userEvent.click(screen.getByRole("button", { name: /Liên kết máy mới/ }));
    expect(screen.getByRole("button", { name: "Phát link liên kết" }).hasAttribute("disabled")).toBe(true);
    expect(vi.mocked(devicesApi.createPairing)).not.toHaveBeenCalled();
  });

  it("bỏ trống hết quyền: nói rõ server áp MẶC ĐỊNH, không để hiểu là 'máy không làm gì'", async () => {
    // `normalise_capabilities`: mảng rỗng ⇒ `DEFAULT_CAPABILITIES`, không phải
    // rỗng. Im lặng ở đây là UI nói sai một trạng thái quyền.
    renderPage();
    await userEvent.click(screen.getByRole("button", { name: /Liên kết máy mới/ }));
    const dialog = screen.getByRole("dialog");
    await userEvent.click(within(dialog).getByLabelText("Ghi thao tác web"));
    expect(within(dialog).queryByText(/nền tảng áp mặc định/)).toBeNull();

    await userEvent.click(within(dialog).getByLabelText("Chạy lại thao tác web"));
    expect(within(dialog).getByText(/nền tảng áp mặc định/)).toBeTruthy();
  });
});

describe("trang Thiết bị — cấp quyền thư mục", () => {
  beforeEach(() => {
    asUser();
    vi.mocked(devicesApi.listDevices).mockReset();
    vi.mocked(devicesApi.listDevices).mockResolvedValue(page([device("dev_1", "Laptop công ty")]));
    vi.mocked(devicesApi.replaceGrants).mockReset();
  });

  const openGrants = async () => {
    renderPage();
    await userEvent.click(
      await screen.findByRole("button", { name: /Cấp quyền thư mục cho máy Laptop công ty/ }),
    );
    return screen.getByRole("dialog");
  };

  it("nói rõ đây là THAY THẾ toàn bộ và Portal chưa đọc lại được danh sách đang cấp", async () => {
    const dialog = await openGrants();
    expect(within(dialog).getByText(/thay thế toàn bộ/)).toBeTruthy();
    expect(within(dialog).getByText(/chưa đọc lại được danh sách hiện có/)).toBeTruthy();
  });

  it("gửi CẢ danh sách (nhiều thư mục + mode) trong một PUT, bỏ dòng trống", async () => {
    vi.mocked(devicesApi.replaceGrants).mockResolvedValue({
      device_id: "dev_1", policy_version: 3,
      grants: [
        { root: "/Users/a/bao-cao", mode: "read" },
        { root: "/Users/a/ket-qua", mode: "read_write" },
      ],
      applies_on_reconnect: true,
    });
    const dialog = await openGrants();

    await userEvent.type(within(dialog).getByLabelText("Thư mục 1"), "/Users/a/bao-cao");
    await userEvent.click(within(dialog).getByRole("button", { name: /Thêm thư mục/ }));
    await userEvent.type(within(dialog).getByLabelText("Thư mục 2"), "/Users/a/ket-qua");
    await userEvent.selectOptions(within(dialog).getByLabelText("Quyền cho thư mục 2"), "read_write");
    // Dòng rỗng không được gửi lên.
    await userEvent.click(within(dialog).getByRole("button", { name: /Thêm thư mục/ }));
    await userEvent.type(within(dialog).getByLabelText("Lý do (ghi vào nhật ký)"), "Báo cáo tháng");
    await userEvent.click(within(dialog).getByRole("button", { name: "Thay thế danh sách" }));

    await waitFor(() =>
      expect(vi.mocked(devicesApi.replaceGrants)).toHaveBeenCalledWith(
        "dev_1",
        [
          { root: "/Users/a/bao-cao", mode: "read" },
          { root: "/Users/a/ket-qua", mode: "read_write" },
        ],
        "Báo cáo tháng",
      ));
    // Nói đúng seam giao hàng: pack đi theo `hello`, máy đang nối giữ pack cũ.
    expect(await screen.findByText(/bản chính sách/)).toBeTruthy();
    expect(screen.getByText(/kết nối lại/)).toBeTruthy();
  });

  it("lỗi 400 đường dẫn: hiện NGUYÊN VĂN câu của backend (FE không viết lại luật)", async () => {
    vi.mocked(devicesApi.replaceGrants).mockRejectedValue(
      new ApiError(400, "Bad Request", JSON.stringify({
        detail: "Thư mục phải là đường dẫn tuyệt đối trên máy: 'bao-cao'.",
      })),
    );
    const dialog = await openGrants();

    await userEvent.type(within(dialog).getByLabelText("Thư mục 1"), "bao-cao");
    await userEvent.click(within(dialog).getByRole("button", { name: "Thay thế danh sách" }));

    expect(await screen.findByText("Thư mục phải là đường dẫn tuyệt đối trên máy: 'bao-cao'.")).toBeTruthy();
  });

  it("máy đã thu hồi: 409 của backend hiện nguyên văn thay vì 'thất bại'", async () => {
    vi.mocked(devicesApi.replaceGrants).mockRejectedValue(
      new ApiError(409, "Conflict", JSON.stringify({
        detail: "Máy đã bị thu hồi — hãy liên kết lại máy trước khi cấp quyền.",
      })),
    );
    const dialog = await openGrants();
    await userEvent.type(within(dialog).getByLabelText("Thư mục 1"), "/Users/a/bao-cao");
    await userEvent.click(within(dialog).getByRole("button", { name: "Thay thế danh sách" }));
    expect(await screen.findByText(/hãy liên kết lại máy trước khi cấp quyền/)).toBeTruthy();
  });
});

describe("trang Thiết bị — thu hồi", () => {
  beforeEach(() => {
    asUser();
    vi.mocked(devicesApi.listDevices).mockReset();
    vi.mocked(devicesApi.listDevices).mockResolvedValue(page([device("dev_1", "Laptop công ty")]));
    vi.mocked(devicesApi.revokeDevice).mockReset();
  });

  it("gửi lý do và nói trước rằng việc đang chờ sẽ bị huỷ + không mở lại được", async () => {
    vi.mocked(devicesApi.revokeDevice).mockResolvedValue(
      device("dev_1", "Laptop công ty", { status: "revoked", online: false }),
    );
    renderPage();
    await userEvent.click(
      await screen.findByRole("button", { name: /Thu hồi máy Laptop công ty/ }),
    );
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/mọi việc đang chờ của máy bị huỷ/)).toBeTruthy();
    expect(within(dialog).getByText(/Không mở lại được/)).toBeTruthy();

    await userEvent.type(within(dialog).getByLabelText("Lý do thu hồi"), "Máy bị mất");
    await userEvent.click(within(dialog).getByRole("button", { name: "Thu hồi máy" }));

    await waitFor(() =>
      expect(vi.mocked(devicesApi.revokeDevice)).toHaveBeenCalledWith("dev_1", "Máy bị mất"));
    // Thu hồi xong thì danh sách phải được tải lại (không để trạng thái cũ).
    await waitFor(() =>
      expect(vi.mocked(devicesApi.listDevices).mock.calls.length).toBeGreaterThan(1));
  });

  it("403 (máy của người khác, thiếu devices.manage) hiện thông điệp quyền", async () => {
    vi.mocked(devicesApi.revokeDevice).mockRejectedValue(new ApiError(403, "Forbidden", ""));
    renderPage();
    await userEvent.click(
      await screen.findByRole("button", { name: /Thu hồi máy Laptop công ty/ }),
    );
    const dialog = screen.getByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Thu hồi máy" }));
    expect(await screen.findByText(/chưa được cấp quyền cho thao tác này/)).toBeTruthy();
  });
});

describe("điều hướng tới màn Thiết bị", () => {
  it("có mục nav /devices gác bằng devices.link", () => {
    const item = NAV_ITEMS.find((i) => i.to === "/devices");
    expect(item?.label).toBe("Thiết bị");
    expect(item?.capability).toBe("devices.link");
  });

  it("ở /devices thì mục Thiết bị là mục đang mở", () => {
    expect(activeNavPath("/devices")).toBe("/devices");
  });
});
