import { afterEach, describe, expect, it, vi } from "vitest";
import { installExternalOpen, installLinkInterceptor, safeExternalUrl, type HostLinkMessage } from "@/embed/hostLinks";

/** Kênh host ghi lại thông điệp; `online=false` ⇒ không có kênh. */
function channel(online = true) {
  const sent: HostLinkMessage[] = [];
  const post = (message: HostLinkMessage) => {
    if (!online) return false;
    sent.push(message);
    return true;
  };
  return { sent, post };
}

describe("safeExternalUrl", () => {
  it("chỉ nhận https, bỏ userinfo, khoảng trắng, ký tự điều khiển và chuỗi quá dài", () => {
    expect(safeExternalUrl("https://files.example.com/a.pdf?sig=1")).toBe("https://files.example.com/a.pdf?sig=1");
    for (const bad of [
      "http://files.example.com/a.pdf", "javascript:alert(1)", "data:text/html,x", "file:///etc/passwd",
      "intent://x#Intent;end", "tel:123", "mailto:a@b.c", "//evil.example/x", "/runs/1", "",
      "https://user:pass@files.example.com/x", `https://a.example/${"x".repeat(5000)}`,
      "https://a.example/x y", "https://a.example/x\ny", "https://a.example/x\u0000y", "https://a.example/\u007fx",
      " https://a.example/x", "https:///a.example/x",
    ]) {
      expect(safeExternalUrl(bad), bad).toBeNull();
    }
  });
});

describe("installExternalOpen — thay window.open trong WebView", () => {
  const restores: Array<() => void> = [];
  afterEach(() => {
    while (restores.length) restores.pop()?.();
  });
  function setup(online = true) {
    const { sent, post } = channel(online);
    const win = { open: vi.fn(() => null) } as unknown as Window;
    restores.push(installExternalOpen(win, post));
    return { win, sent };
  }

  it("mở thẳng một https: gửi open_url và trả về một đối tượng khác null", () => {
    const { win, sent } = setup();
    const res = win.open("https://files.example.com/a.pdf", "_blank", "noopener");
    expect(res).not.toBeNull();
    expect(sent).toEqual([{ type: "open_url", url: "https://files.example.com/a.pdf" }]);
  });

  it("kiểu 'mở about:blank trước, gán link sau' (CitationList, tải file): chỉ gửi khi có link", () => {
    const { win, sent } = setup();
    const tab = win.open("about:blank", "_blank");
    expect(tab).not.toBeNull();
    expect(sent).toEqual([]); // chưa có link thì chưa gửi gì
    (tab as Window).opener = null;
    (tab as Window).location.replace("https://files.example.com/b.pdf");
    expect(sent).toEqual([{ type: "open_url", url: "https://files.example.com/b.pdf" }]);
  });

  it("gán location.href cũng gửi, và chỉ gửi MỘT lần", () => {
    const { win, sent } = setup();
    const tab = win.open("about:blank", "_blank") as Window;
    tab.location.href = "https://files.example.com/c.pdf";
    tab.location.href = "https://files.example.com/d.pdf";
    expect(sent).toHaveLength(1);
  });

  it("lỗi sau khi mở tab: close() trước khi có link thì không gửi gì", () => {
    const { win, sent } = setup();
    const tab = win.open("about:blank", "_blank") as Window;
    tab.close();
    tab.location.replace("https://files.example.com/e.pdf");
    expect(sent).toEqual([]);
  });

  it.each(["javascript:alert(1)", "http://insecure.example/x", "data:text/html,x", "/runs/1"])(
    "link không an toàn %s bị từ chối: không gửi, trả null",
    (url) => {
      const { win, sent } = setup();
      expect(win.open(url, "_blank")).toBeNull();
      const tab = win.open("about:blank", "_blank") as Window;
      tab.location.replace(url);
      expect(sent).toEqual([]);
    },
  );

  it("không có kênh tới host: open trả null để nơi gọi báo lỗi", () => {
    const { win } = setup(false);
    expect(win.open("https://files.example.com/a.pdf")).toBeNull();
  });

  it("hàm khôi phục trả lại window.open gốc", () => {
    const { sent, post } = channel();
    const original = vi.fn(() => null);
    const win = { open: original } as unknown as Window;
    const restore = installExternalOpen(win, post);
    expect(win.open).not.toBe(original);
    restore();
    expect(win.open).toBe(original);
    expect(sent).toEqual([]);
  });
});

describe("installLinkInterceptor — bấm link trong trang", () => {
  const restores: Array<() => void> = [];
  afterEach(() => {
    while (restores.length) restores.pop()?.();
    document.body.innerHTML = "";
  });

  function setup(html: string, online = true) {
    document.body.innerHTML = html;
    const { sent, post } = channel(online);
    restores.push(installLinkInterceptor(document, post));
    return { sent };
  }
  function click(selector: string) {
    const el = document.querySelector(selector) as HTMLElement;
    const event = new MouseEvent("click", { bubbles: true, cancelable: true });
    el.dispatchEvent(event);
    return event;
  }

  it("link trong Portal (/runs/…) ⇒ open_portal, chặn điều hướng", () => {
    const { sent } = setup('<a id="a" href="/runs/run_1">Mở lượt chạy</a>');
    const event = click("#a");
    expect(event.defaultPrevented).toBe(true);
    expect(sent).toEqual([{ type: "open_portal", path: "/runs/run_1" }]);
  });

  it("link https ngoài ⇒ open_url", () => {
    const { sent } = setup('<a id="a" href="https://policy.example.com/doc" target="_blank">Quy chế</a>');
    const event = click("#a");
    expect(event.defaultPrevented).toBe(true);
    expect(sent).toEqual([{ type: "open_url", url: "https://policy.example.com/doc" }]);
  });

  it("bấm vào phần tử con của link (biểu tượng) vẫn tính là bấm link", () => {
    const { sent } = setup('<a href="/runs/r2"><svg id="icon"></svg></a>');
    click("#icon");
    expect(sent).toEqual([{ type: "open_portal", path: "/runs/r2" }]);
  });

  it.each([
    '<a id="a" href="javascript:alert(1)">x</a>',
    '<a id="a" href="http://insecure.example/x">x</a>',
    '<a id="a" href="//evil.example/x">x</a>',
    '<a id="a" href="mailto:a@b.c">x</a>',
    '<a id="a" href="/runs?x=1">x</a>',
    '<a id="a" href="/a/../b">x</a>',
  ])("link không hợp lệ %s: chặn điều hướng và không gửi gì", (html) => {
    const { sent } = setup(html);
    const event = click("#a");
    expect(event.defaultPrevented).toBe(true);
    expect(sent).toEqual([]);
  });

  it("nút và vùng khác không bị ảnh hưởng", () => {
    const { sent } = setup('<button id="b">Gửi</button><p id="p">chữ</p>');
    expect(click("#b").defaultPrevented).toBe(false);
    expect(click("#p").defaultPrevented).toBe(false);
    expect(sent).toEqual([]);
  });

  it("chặn trước khi React/Router nhận sự kiện (capture)", () => {
    document.body.innerHTML = '<div id="root"><a id="a" href="/runs/r3">x</a></div>';
    const { sent, post } = channel();
    restores.push(installLinkInterceptor(document, post));
    const reached = vi.fn();
    document.getElementById("root")?.addEventListener("click", reached);
    (document.getElementById("a") as HTMLElement).dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
    expect(reached).not.toHaveBeenCalled();
    expect(sent).toHaveLength(1);
  });

  it("không có kênh host: vẫn chặn điều hướng, không ném lỗi", () => {
    const { sent } = setup('<a id="a" href="/runs/r4">x</a>', false);
    expect(click("#a").defaultPrevented).toBe(true);
    expect(sent).toEqual([]);
  });

  it("hàm khôi phục gỡ bộ chặn", () => {
    document.body.innerHTML = '<a id="a" href="/runs/r5">x</a>';
    const { sent, post } = channel();
    const restore = installLinkInterceptor(document, post);
    restore();
    expect(click("#a").defaultPrevented).toBe(false);
    expect(sent).toEqual([]);
  });
});
