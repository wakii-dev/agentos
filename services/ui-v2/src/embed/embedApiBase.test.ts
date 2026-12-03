import { describe, expect, it } from "vitest";
import { resolveEmbedApiBase, safeEmbedApiBase } from "@/embed/embedApiBase";

describe("resolveEmbedApiBase", () => {
  it("có cấu hình hợp lệ thì dùng cấu hình, bỏ qua apiBase của portal", () => {
    expect(resolveEmbedApiBase("https://relay.example/kb-chat-api/", "/api")).toBe("https://relay.example/kb-chat-api");
    expect(resolveEmbedApiBase("/embed-api", "/api")).toBe("/embed-api");
  });

  it("không cấu hình ⇒ dùng API cùng origin của portal (/api), như deploy chỉ đổi image", () => {
    expect(resolveEmbedApiBase("", "/api")).toBe("/api");
    expect(resolveEmbedApiBase("   ", "/api/")).toBe("/api");
  });

  it("đã cấu hình nhưng sai ⇒ báo lỗi, KHÔNG lùi về mặc định (không âm thầm đổi đích gửi token)", () => {
    expect(resolveEmbedApiBase("http://relay.example/api", "/api")).toBeNull();
    expect(resolveEmbedApiBase("//evil.example", "/api")).toBeNull();
    expect(resolveEmbedApiBase("javascript:alert(1)", "/api")).toBeNull();
    expect(resolveEmbedApiBase("relay.example", "/api")).toBeNull();
  });

  it("không cấu hình và apiBase của portal là địa chỉ tuyệt đối ⇒ KHÔNG dùng (gửi token sang domain khác phải tường minh)", () => {
    expect(resolveEmbedApiBase("", "https://api.other.example/api")).toBeNull();
    expect(resolveEmbedApiBase("", "//other.example/api")).toBeNull();
    expect(resolveEmbedApiBase("", "")).toBeNull();
  });

  it("apiBase của portal sai dạng ⇒ null", () => {
    expect(resolveEmbedApiBase("", "/api?x=1")).toBeNull();
    expect(resolveEmbedApiBase("", "/a\\b")).toBeNull();
  });
});

describe("safeEmbedApiBase", () => {
  it("nhận https và bỏ dấu / cuối", () => {
    expect(safeEmbedApiBase("https://relay.example/kb-chat-api/")).toBe("https://relay.example/kb-chat-api");
    expect(safeEmbedApiBase("https://relay.example")).toBe("https://relay.example");
    expect(safeEmbedApiBase("https://relay.example:8443/a/b//")).toBe("https://relay.example:8443/a/b");
  });

  it("nhận đường dẫn cùng origin", () => {
    expect(safeEmbedApiBase("/embed-api")).toBe("/embed-api");
    expect(safeEmbedApiBase("  /embed-api/  ")).toBe("/embed-api");
  });

  it("nhận http chỉ khi là loopback (dev)", () => {
    expect(safeEmbedApiBase("http://localhost:8787/api")).toBe("http://localhost:8787/api");
    expect(safeEmbedApiBase("http://127.0.0.1:8787")).toBe("http://127.0.0.1:8787");
    expect(safeEmbedApiBase("http://relay.example/api")).toBeNull();
  });

  it("từ chối giá trị trống", () => {
    expect(safeEmbedApiBase("")).toBeNull();
    expect(safeEmbedApiBase("   ")).toBeNull();
    expect(safeEmbedApiBase(undefined)).toBeNull();
    expect(safeEmbedApiBase(null)).toBeNull();
    expect(safeEmbedApiBase("/")).toBeNull();
  });

  it("từ chối protocol-relative và biến thể backslash (origin khác)", () => {
    expect(safeEmbedApiBase("//evil.example/api")).toBeNull();
    expect(safeEmbedApiBase("/\\evil.example")).toBeNull();
    expect(safeEmbedApiBase("https:\\\\evil.example")).toBeNull();
  });

  it("từ chối scheme lạ", () => {
    expect(safeEmbedApiBase("javascript:alert(1)")).toBeNull();
    expect(safeEmbedApiBase("data:text/html,x")).toBeNull();
    expect(safeEmbedApiBase("ftp://relay.example")).toBeNull();
    expect(safeEmbedApiBase("relay.example/api")).toBeNull();
  });

  it("từ chối userinfo, query, hash", () => {
    expect(safeEmbedApiBase("https://user:pass@relay.example")).toBeNull();
    expect(safeEmbedApiBase("https://relay.example/api?x=1")).toBeNull();
    expect(safeEmbedApiBase("https://relay.example/api#frag")).toBeNull();
    expect(safeEmbedApiBase("/api?x=1")).toBeNull();
    expect(safeEmbedApiBase("/api#frag")).toBeNull();
  });

  it("từ chối khoảng trắng và ký tự điều khiển bên trong", () => {
    expect(safeEmbedApiBase("https://relay.example/a b")).toBeNull();
    expect(safeEmbedApiBase("https://relay.example/a\nb")).toBeNull();
    expect(safeEmbedApiBase("/a\tb")).toBeNull();
  });
});
