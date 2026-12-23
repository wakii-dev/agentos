/**
 * Entrypoint của process. Tách khỏi `server.ts` để import app trong test
 * không kéo theo `listen()`.
 */

import { BFF_SERVICE_NAME, BffConfigError, loadConfig, type BffConfig } from './config.js';
import { createServer } from './server.js';

/** `undefined` = cấu hình sai và đã báo; caller thoát với mã 1. */
function resolveConfig(): BffConfig | undefined {
  try {
    return loadConfig();
  } catch (error) {
    if (error instanceof BffConfigError) {
      // Logger chưa tồn tại ở điểm này (level/đích log đến từ chính config),
      // nên stderr là chỗ duy nhất còn lại. Thông điệp chỉ có tên biến.
      console.error(`[${BFF_SERVICE_NAME}] ${error.message}`);
      return undefined;
    }
    throw error;
  }
}

async function main(): Promise<void> {
  const config = resolveConfig();
  if (config === undefined) {
    process.exitCode = 1;
    return;
  }

  const app = createServer(config);

  // k8s gửi SIGTERM khi rolling update: đóng có trật tự để request đang chạy
  // không bị cắt giữa đường.
  for (const signal of ['SIGINT', 'SIGTERM'] as const) {
    process.once(signal, () => {
      app.log.info({ signal }, 'đang tắt');
      void app.close().then(
        () => process.exit(0),
        () => process.exit(1),
      );
    });
  }

  try {
    await app.listen({ host: config.host, port: config.port });
  } catch (error) {
    app.log.error({ err: error }, 'không listen được');
    process.exitCode = 1;
  }
}

await main();
