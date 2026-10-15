/**
 * Cấu hình của BFF — module DUY NHẤT trong service này đọc `process.env`
 * (rules §6.3 "config tập trung"). Mọi file khác nhận `BffConfig` đã resolve;
 * `process.env` ở file khác là lỗi eslint (`no-restricted-syntax` trong
 * eslint.config.js), nên luật này được máy giữ, không phải trông vào review.
 *
 * Tiền tố biến: `AGENTOS_BFF_*` (ADR-0069 — env prefix `AGENTOS_*`).
 *
 * Fail-loud: ở `production`, biến bắt buộc thiếu hoặc sai dạng thì **ném lỗi
 * lúc boot** thay vì rơi về default của dev. Một BFF âm thầm trỏ về
 * `localhost` core nguy hiểm hơn một BFF từ chối khởi động.
 *
 * Thông điệp lỗi chỉ nêu **tên biến + dạng mong đợi**, KHÔNG in giá trị:
 * biến cấu hình của T-36 sẽ gồm cookie secret / client secret, và một lần
 * echo giá trị vào log là một lần rò (rules §9).
 */

/** Tên service — dùng cho log, metric label và payload /healthz. */
export const BFF_SERVICE_NAME = 'agentos-bff';

export type BffEnvironment = 'development' | 'test' | 'production';

const ENVIRONMENTS: readonly BffEnvironment[] = ['development', 'test', 'production'];

/** Mức log của pino (Fastify dùng pino) — `silent` để tắt hẳn trong test. */
export type BffLogLevel = 'fatal' | 'error' | 'warn' | 'info' | 'debug' | 'trace' | 'silent';

const LOG_LEVELS: readonly BffLogLevel[] = [
  'fatal',
  'error',
  'warn',
  'info',
  'debug',
  'trace',
  'silent',
];

/** Default chỉ áp cho `development`/`test` (xem `loadConfig`). */
export const CONFIG_DEFAULTS = {
  environment: 'development',
  host: '0.0.0.0',
  port: 8081,
  logLevel: 'info',
  /** Core API lúc dev: `kubectl port-forward svc/agentos-api 8080:8000`. */
  coreBaseUrl: 'http://localhost:8080',
} as const satisfies {
  environment: BffEnvironment;
  host: string;
  port: number;
  logLevel: BffLogLevel;
  coreBaseUrl: string;
};

export interface BffConfig {
  readonly environment: BffEnvironment;
  /** Địa chỉ bind. `0.0.0.0` để probe của k8s vào được từ ngoài pod. */
  readonly host: string;
  readonly port: number;
  readonly logLevel: BffLogLevel;
  /**
   * Base URL của core API (không có dấu `/` cuối). BFF chuyển tiếp request
   * của user sang đây kèm token của chính user — core vẫn là nơi DUY NHẤT
   * kiểm RBAC/tenant (ADR-0068 §5). T-36 là chỗ dùng biến này.
   */
  readonly coreBaseUrl: string;
}

/** Lỗi cấu hình — gom TẤT CẢ vấn đề, không dừng ở cái đầu tiên. */
export class BffConfigError extends Error {
  readonly problems: readonly string[];

  constructor(problems: readonly string[]) {
    super(
      `Cấu hình AGENTOS_BFF_* không hợp lệ:\n${problems.map((p) => `  - ${p}`).join('\n')}`,
    );
    this.name = 'BffConfigError';
    this.problems = problems;
  }
}

export type EnvSource = Readonly<Record<string, string | undefined>>;

/** Đọc một biến: trim, và coi chuỗi rỗng như "không đặt". */
function read(source: EnvSource, name: string): string | undefined {
  const raw = source[name];
  if (raw === undefined) return undefined;
  const trimmed = raw.trim();
  return trimmed === '' ? undefined : trimmed;
}

function parseEnvironment(raw: string | undefined, problems: string[]): BffEnvironment {
  if (raw === undefined) return CONFIG_DEFAULTS.environment;
  if ((ENVIRONMENTS as readonly string[]).includes(raw)) return raw as BffEnvironment;
  problems.push(`AGENTOS_BFF_ENV phải là một trong: ${ENVIRONMENTS.join(' | ')}`);
  return CONFIG_DEFAULTS.environment;
}

function parseLogLevel(raw: string | undefined, problems: string[]): BffLogLevel {
  if (raw === undefined) return CONFIG_DEFAULTS.logLevel;
  if ((LOG_LEVELS as readonly string[]).includes(raw)) return raw as BffLogLevel;
  problems.push(`AGENTOS_BFF_LOG_LEVEL phải là một trong: ${LOG_LEVELS.join(' | ')}`);
  return CONFIG_DEFAULTS.logLevel;
}

function parsePort(raw: string | undefined, problems: string[]): number {
  if (raw === undefined) return CONFIG_DEFAULTS.port;
  // Kiểm chuỗi trước khi parse: `parseInt('80abc')` trả 80 — đúng kiểu
  // "sai mà vẫn chạy" mà fail-loud phải chặn.
  if (!/^[0-9]{1,5}$/.test(raw)) {
    problems.push('AGENTOS_BFF_PORT phải là số nguyên trong khoảng 1..65535');
    return CONFIG_DEFAULTS.port;
  }
  const port = Number.parseInt(raw, 10);
  if (port < 1 || port > 65535) {
    problems.push('AGENTOS_BFF_PORT phải là số nguyên trong khoảng 1..65535');
    return CONFIG_DEFAULTS.port;
  }
  return port;
}

function parseCoreBaseUrl(
  raw: string | undefined,
  environment: BffEnvironment,
  problems: string[],
): string {
  if (raw === undefined) {
    if (environment === 'production') {
      problems.push(
        'AGENTOS_BFF_CORE_BASE_URL là BẮT BUỘC khi AGENTOS_BFF_ENV=production ' +
          '(dạng: http(s)://host[:port][/path]) — không có default ở production',
      );
      return CONFIG_DEFAULTS.coreBaseUrl;
    }
    return CONFIG_DEFAULTS.coreBaseUrl;
  }

  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    problems.push('AGENTOS_BFF_CORE_BASE_URL phải là URL tuyệt đối (http:// hoặc https://)');
    return CONFIG_DEFAULTS.coreBaseUrl;
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    problems.push('AGENTOS_BFF_CORE_BASE_URL phải dùng scheme http hoặc https');
    return CONFIG_DEFAULTS.coreBaseUrl;
  }
  if (parsed.search !== '' || parsed.hash !== '') {
    problems.push('AGENTOS_BFF_CORE_BASE_URL không được chứa query hay fragment');
    return CONFIG_DEFAULTS.coreBaseUrl;
  }
  // Bỏ `/` cuối để nối đường dẫn ở T-36 không sinh ra `//runs`.
  return parsed.toString().replace(/\/+$/, '');
}

/**
 * Resolve cấu hình từ một nguồn env.
 *
 * Mặc định đọc `process.env` — đây là lần đọc duy nhất trong service. Test
 * truyền thẳng một object nên không cần (và không được) sửa `process.env`.
 *
 * @throws {BffConfigError} khi có bất kỳ biến sai dạng, hoặc thiếu biến bắt
 * buộc ở `production`.
 */
export function loadConfig(source: EnvSource = process.env): BffConfig {
  const problems: string[] = [];

  const environment = parseEnvironment(read(source, 'AGENTOS_BFF_ENV'), problems);
  const host = read(source, 'AGENTOS_BFF_HOST') ?? CONFIG_DEFAULTS.host;
  const port = parsePort(read(source, 'AGENTOS_BFF_PORT'), problems);
  const logLevel = parseLogLevel(read(source, 'AGENTOS_BFF_LOG_LEVEL'), problems);
  const coreBaseUrl = parseCoreBaseUrl(
    read(source, 'AGENTOS_BFF_CORE_BASE_URL'),
    environment,
    problems,
  );

  if (problems.length > 0) throw new BffConfigError(problems);

  return { environment, host, port, logLevel, coreBaseUrl };
}
