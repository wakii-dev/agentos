import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import type { BffFrame, CoreComponents, CorePaths } from '../src/contracts.js';

const CONTRACTS_SRC = fileURLToPath(new URL('../src/contracts.ts', import.meta.url));
const GENERATED_SCHEMAS = fileURLToPath(
  new URL('../../../contracts/generated/ts/schemas.ts', import.meta.url),
);

describe('src/contracts.ts', () => {
  it('re-export từ contracts/generated, không copy định nghĩa', () => {
    const source = readFileSync(CONTRACTS_SRC, 'utf8');

    expect(source).toContain('../../../contracts/generated/ts/schemas.js');
    expect(source).toContain('../../../contracts/generated/ts/openapi.js');
    // Copy = có định nghĩa type/interface của riêng mình trong file này.
    expect(source).not.toMatch(/^\s*(export\s+)?(interface|enum)\s/m);
    expect(source).not.toMatch(/^\s*export\s+type\s+\w+\s*=/m);
  });

  it('nguồn re-export tồn tại thật (đường dẫn tương đối đúng)', () => {
    const generated = readFileSync(GENERATED_SCHEMAS, 'utf8');
    expect(generated).toContain('GENERATED FILE — DO NOT EDIT');
  });

  it('chỉ chứa export type — bất biến cho phép tsconfig.build.json loại file này khỏi emit', () => {
    const source = readFileSync(CONTRACTS_SRC, 'utf8');
    const code = source
      .replace(/\/\*[\s\S]*?\*\//g, '')
      .replace(/^\s*\/\/.*$/gm, '')
      .split('\n')
      .map((line) => line.trim())
      .filter((line) => line !== '');

    // Mọi dòng code phải thuộc một khối `export type { … } from '…'`.
    const statements = code.join(' ').split(';').filter((s) => s.trim() !== '');
    expect(statements.length).toBeGreaterThan(0);
    for (const statement of statements) {
      expect(statement.trim()).toMatch(/^export type \{/);
    }
  });
});

describe('type của hợp đồng dùng được từ BFF', () => {
  it('BffFrame giữ đúng shape envelope SSE', () => {
    const frame: BffFrame = {
      event: 'run.succeeded',
      data: { run_id: 'run_1' },
      ts: '2026-10-15T04:38:47.307Z',
    };

    expect(frame.event).toBe('run.succeeded');
    expect(frame.ts).toMatch(/Z$/);
  });

  it('CorePaths/CoreComponents trỏ đúng sang hợp đồng OpenAPI của core', () => {
    // Kiểm ở tầng type (tsc --noEmit là cổng thật); phần runtime chỉ chốt rằng
    // tên đã re-export dùng được mà không cần import chéo file generated.
    type RunsGet = CorePaths['/runs']['get'];
    type Error = CoreComponents['schemas']['Error'];
    const check: [RunsGet, Error] | undefined = undefined;

    expect(check).toBeUndefined();
  });
});
