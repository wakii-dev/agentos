// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '@/lib/api';

afterEach(() => vi.unstubAllGlobals());

describe('document upload API binding', () => {
  it('sends the file and durable team-session binding as multipart fields', async () => {
    let request: RequestInit | undefined;
    vi.stubGlobal('fetch', vi.fn(async (_url: string, init: RequestInit = {}) => {
      request = init;
      return new Response(JSON.stringify({
        id: 'f2', filename: 'contract.pdf', path: '/p2', key: 'k2',
      }), { status: 200, headers: { 'content-type': 'application/json' } });
    }));
    const document = new File(['%PDF'], 'contract.pdf', { type: 'application/pdf' });
    await api.upload(document, {
      sessionId: 'ts_1', inputName: 'Contract', contentKind: 'document',
    });
    const bound = request?.body as FormData;
    expect(bound.get('file')).toBe(document);
    expect(bound.get('session_id')).toBe('ts_1');
    expect(bound.get('input_name')).toBe('Contract');
    expect(bound.get('content_kind')).toBe('document');
  });
});
