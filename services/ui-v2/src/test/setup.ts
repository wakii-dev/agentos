/**
 * Setup chung cho vitest (jsdom). Đăng ký cleanup của React Testing Library sau
 * mỗi test để không rò DOM giữa các case. Import ở `vite.config.ts` (test.setupFiles).
 */
import { afterEach } from "vitest";
import { cleanup } from "@testing-library/react";

// React cần cờ này để act(...) hoạt động đúng trong môi trường test (RTL + vitest).
(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

afterEach(() => {
  cleanup();
});
