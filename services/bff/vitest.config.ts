import { defineConfig } from 'vitest/config';

// Test của BFF là test Node thuần (không DOM): dựng app bằng `createServer`
// rồi gọi `app.inject()` của Fastify — không mở socket, không cần cluster.
//
// Đây KHÔNG phải E2E. E2E của BFF (login Keycloak thật → cookie → endpoint
// ghép dữ liệu → SSE → logout, qua ingress) thuộc T-36 và chạy bằng runner
// khác, nên nó không được lọt vào `npm test`.
export default defineConfig({
  test: {
    environment: 'node',
    include: ['test/**/*.test.ts'],
  },
});
