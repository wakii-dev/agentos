/**
 * ZIP auto-extraction of intake sample uploads — real end-to-end against the running
 * backend (spec docs/specs/teams-new-zip-sample-upload.html, RZ-01/RZ-05).
 *
 * API-driven (no LLM/UI pipeline dependency, so it is fast + self-contained): login →
 * create a team session (description-only from-requirement) → POST a `.zip` to
 * /intake/sample-columns and assert the server extracts it. A zip-of-one CSV is
 * accepted and its INNER columns detected (RZ-05); a zip-of-many and a zip-with-no-
 * tabular-member are rejected with the documented 4xx codes (RZ-04).
 *
 * The UI surface is a one-line `accept=".csv,…,.zip"` change covered by tsc + eslint +
 * the OpChainEditor vitest; ALL extraction logic is server-side and exercised here +
 * in services/tests/test_intake_archive.py / test_intake_zip_upload.py.
 *
 * Run singly (kind PG connection-exhaustion caution, 2026-06-15):
 *   E2E_BASE_URL=https://agentops.test npx playwright test usecases/zip-sample-upload --workers=1
 */
import { test, expect, request as pwRequest } from '@playwright/test';
import type { APIRequestContext } from '@playwright/test';
import zlib from 'node:zlib';

const BASE_URL = process.env.E2E_BASE_URL || 'https://agentops.test';

const CSV = Buffer.from(
  'So hoa don\tNgay lap\tTong tien thanh toan\n' +
  'INV-001\t2026-01-02\t1500000\n' +
  'INV-002\t2026-01-03\t2750000\n',
);

// ── Minimal DEFLATE zip writer (no dependency). Builds a spec-valid archive the
//    backend's stdlib zipfile reads exactly like a real one. ───────────────────
function crc32(buf: Buffer): number {
  let crc = ~0;
  for (let i = 0; i < buf.length; i++) {
    crc ^= buf[i];
    for (let j = 0; j < 8; j++) crc = (crc >>> 1) ^ (0xedb88320 & -(crc & 1));
  }
  return ~crc >>> 0;
}

function buildZip(files: Record<string, Buffer>): Buffer {
  const locals: Buffer[] = [];
  const centrals: Buffer[] = [];
  let offset = 0;
  for (const [name, data] of Object.entries(files)) {
    const nameBuf = Buffer.from(name, 'utf8');
    const comp = zlib.deflateRawSync(data);
    const crc = crc32(data);

    const lh = Buffer.alloc(30);
    lh.writeUInt32LE(0x04034b50, 0);      // local file header signature
    lh.writeUInt16LE(20, 4);              // version needed
    lh.writeUInt16LE(0, 6);               // flags
    lh.writeUInt16LE(8, 8);               // compression = DEFLATE
    lh.writeUInt16LE(0, 10);              // mod time
    lh.writeUInt16LE(0, 12);              // mod date
    lh.writeUInt32LE(crc, 14);            // crc32
    lh.writeUInt32LE(comp.length, 18);    // compressed size
    lh.writeUInt32LE(data.length, 22);    // uncompressed size
    lh.writeUInt16LE(nameBuf.length, 26); // filename length
    lh.writeUInt16LE(0, 28);              // extra length
    const localRec = Buffer.concat([lh, nameBuf, comp]);
    locals.push(localRec);

    const ch = Buffer.alloc(46);
    ch.writeUInt32LE(0x02014b50, 0);      // central dir header signature
    ch.writeUInt16LE(20, 4);              // version made by
    ch.writeUInt16LE(20, 6);              // version needed
    ch.writeUInt16LE(0, 8);               // flags
    ch.writeUInt16LE(8, 10);              // compression
    ch.writeUInt16LE(0, 12);              // mod time
    ch.writeUInt16LE(0, 14);              // mod date
    ch.writeUInt32LE(crc, 16);            // crc32
    ch.writeUInt32LE(comp.length, 20);    // compressed size
    ch.writeUInt32LE(data.length, 24);    // uncompressed size
    ch.writeUInt16LE(nameBuf.length, 28); // filename length
    ch.writeUInt16LE(0, 30);              // extra length
    ch.writeUInt16LE(0, 32);              // comment length
    ch.writeUInt16LE(0, 34);              // disk number start
    ch.writeUInt16LE(0, 36);              // internal attrs
    ch.writeUInt32LE(0, 38);              // external attrs
    ch.writeUInt32LE(offset, 42);         // local header offset
    centrals.push(Buffer.concat([ch, nameBuf]));

    offset += localRec.length;
  }
  const central = Buffer.concat(centrals);
  const eocd = Buffer.alloc(22);
  eocd.writeUInt32LE(0x06054b50, 0);                 // EOCD signature
  eocd.writeUInt16LE(centrals.length, 8);            // CD records on this disk
  eocd.writeUInt16LE(centrals.length, 10);           // total CD records
  eocd.writeUInt32LE(central.length, 12);            // CD size
  eocd.writeUInt32LE(offset, 16);                    // CD offset
  return Buffer.concat([...locals, central, eocd]);
}

async function newSession(ctx: APIRequestContext): Promise<string> {
  const res = await ctx.post('/api/v1/teams/from-requirement', {
    multipart: {
      description: 'Đối soát hóa đơn từ cổng BI với file CQT. Join theo Số hóa đơn.',
      name: 'Đội intake zip e2e',
    },
  });
  expect(res.status(), await res.text()).toBe(200);
  return (await res.json()).data.session_id;
}

test.describe('intake sample upload — ZIP auto-extraction (API e2e)', () => {
  let ctx: APIRequestContext;

  test.beforeAll(async () => {
    ctx = await pwRequest.newContext({ baseURL: BASE_URL, ignoreHTTPSErrors: true });
    const login = await ctx.post('/api/auth/login', {
      data: { username: 'finance.lead', password: 'demo' },
    });
    expect(login.status(), await login.text()).toBe(200);
    const token = (await login.json()).access_token;
    await ctx.dispose();
    ctx = await pwRequest.newContext({
      baseURL: BASE_URL,
      ignoreHTTPSErrors: true,
      extraHTTPHeaders: { Authorization: `Bearer ${token}` },
    });
  });

  test.afterAll(async () => { await ctx.dispose(); });

  test('zip-of-one CSV is auto-extracted and its inner columns detected (RZ-05)', async () => {
    const sessionId = await newSession(ctx);
    const zip = buildZip({ 'bcbh.csv': CSV });
    const res = await ctx.post(`/api/v1/teams/${sessionId}/intake/sample-columns`, {
      multipart: {
        input_name: 'bcbh',
        file: { name: 'month.zip', mimeType: 'application/zip', buffer: zip },
      },
    });
    expect(res.status(), await res.text()).toBe(200);
    const data = (await res.json()).data;
    expect(data.filename).toBe('bcbh.csv'); // the INNER file, not the .zip
    expect(data.columns).toEqual(['So hoa don', 'Ngay lap', 'Tong tien thanh toan']);
  });

  test('zip with multiple files is rejected on a single-file surface (ZIP_MULTIPLE)', async () => {
    const sessionId = await newSession(ctx);
    const zip = buildZip({ 'a.csv': CSV, 'b.csv': CSV });
    const res = await ctx.post(`/api/v1/teams/${sessionId}/intake/sample-columns`, {
      multipart: { file: { name: 'two.zip', mimeType: 'application/zip', buffer: zip } },
    });
    expect(res.status()).toBe(400);
    expect((await res.json()).detail.error).toBe('ZIP_MULTIPLE');
  });

  test('zip with no tabular member is rejected (ZIP_NO_TABULAR)', async () => {
    const sessionId = await newSession(ctx);
    const zip = buildZip({ 'readme.pdf': Buffer.from('%PDF-1.4 not tabular') });
    const res = await ctx.post(`/api/v1/teams/${sessionId}/intake/sample-columns`, {
      multipart: { file: { name: 'docs.zip', mimeType: 'application/zip', buffer: zip } },
    });
    expect(res.status()).toBe(400);
    expect((await res.json()).detail.error).toBe('ZIP_NO_TABULAR');
  });
});
