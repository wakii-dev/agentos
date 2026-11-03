import { afterEach, describe, expect, it } from "vitest";
import { appBuildId, DEV_BUILD_ID } from "./buildInfo";

function addScript(attrs: Record<string, string>): HTMLScriptElement {
  const el = document.createElement("script");
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  document.head.appendChild(el);
  return el;
}

afterEach(() => {
  document.head.querySelectorAll("script").forEach((el) => el.remove());
});

describe("appBuildId", () => {
  it("trả tên tệp entry đã băm của Vite", () => {
    addScript({ type: "module", crossorigin: "", src: "/assets/index-AbC123.js" });
    expect(appBuildId()).toBe("index-AbC123.js");
  });

  it("bỏ query/fragment và chấp nhận URL tuyệt đối", () => {
    addScript({ type: "module", src: "https://cdn.example.com/app/assets/index-Zz9_x.js?v=1#a" });
    expect(appBuildId()).toBe("index-Zz9_x.js");
  });

  it("dev server (không có /assets/) ⇒ 'dev'", () => {
    addScript({ type: "module", src: "/src/main.tsx" });
    addScript({ type: "module", src: "/@vite/client" });
    expect(appBuildId()).toBe(DEV_BUILD_ID);
  });

  it("bỏ qua script không phải module và tên lạ", () => {
    addScript({ src: "/assets/legacy-1.js" });
    addScript({ type: "module", src: "/assets/" });
    expect(appBuildId()).toBe("dev");
  });

  it("không có document ⇒ 'dev'", () => {
    expect(appBuildId(undefined)).toBe("dev");
  });
});
