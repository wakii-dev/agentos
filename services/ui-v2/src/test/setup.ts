/**
 * Setup chung cho vitest (jsdom). Đăng ký cleanup của React Testing Library sau
 * mỗi test để không rò DOM giữa các case. Import ở `vite.config.ts` (test.setupFiles).
 */
import { afterEach } from "vitest";
import { cleanup, configure } from "@testing-library/react";

// findBy* / waitFor chờ tối đa 3s thay vì 1s mặc định (#3154): runner CI chạy song song ~350 file,
// luồng async bình thường (mock reject → setState → render) có lúc vượt 1s. findBy vẫn trả ngay
// khi phần tử hiện; chỉ test sai thật mới chờ đủ 3s.
configure({ asyncUtilTimeout: 3000 });

// React cần cờ này để act(...) hoạt động đúng trong môi trường test (RTL + vitest).
(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

afterEach(() => {
  cleanup();
});
