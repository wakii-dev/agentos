/**
 * Test session store (T-36).
 *
 * TTL là nơi dễ "đúng ở dev, sai ở prod": bản `memory` không có TTL của riêng
 * nó nên phải tự kiểm lúc đọc, còn bản `redis` phải đặt `EX` bằng
 * min(còn lại tuyệt đối, idle). Hai hành vi đó được chốt ở đây.
 */

import type { Redis } from 'ioredis';
import { describe, expect, it } from 'vitest';

import {
  createSessionStore,
  isExpired,
  newSession,
  randomToken,
  remainingTtlSeconds,
  sessionKey,
} from '../src/session.js';
import { testConfig } from './helpers.js';

const USER = { username: 'finance.lead' } as const;

function session(config = testConfig(), now = Date.now()) {
  return newSession({ loginMethod: 'password', accessToken: 'TOKEN', user: USER, now, config });
}

/** `ioredis` giả: đủ cho get/set EX/del/quit mà store dùng. */
function fakeRedis(): Redis & { readonly entries: Map<string, { value: string; ttl: number }> } {
  const entries = new Map<string, { value: string; ttl: number }>();
  const client = {
    entries,
    async get(key: string) {
      return entries.get(key)?.value ?? null;
    },
    async set(key: string, value: string, _mode: string, ttl: number) {
      entries.set(key, { value, ttl });
      return 'OK';
    },
    async del(key: string) {
      return entries.delete(key) ? 1 : 0;
    },
    async quit() {
      return 'OK';
    },
    on() {
      return client;
    },
  };
  return client as unknown as Redis & { readonly entries: Map<string, { value: string; ttl: number }> };
}

describe('randomToken', () => {
  it('sinh token base64url 32 byte, không lặp lại', () => {
    const a = randomToken();
    const b = randomToken();

    expect(a).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(a).not.toBe(b);
  });
});

describe('TTL', () => {
  it('TTL thật = min(còn lại tuyệt đối, idle)', () => {
    const config = testConfig({ sessionTtlSeconds: 3600, sessionIdleTtlSeconds: 600 });
    const now = Date.now();

    // Phiên mới: tuyệt đối còn 3600 ⇒ idle (600) là cái nhỏ hơn.
    expect(remainingTtlSeconds(session(config, now), config, now)).toBe(600);

    // Gần hết hạn tuyệt đối: tuyệt đối thắng.
    const almostOver = { ...session(config, now), absoluteExpiresAt: now + 60_000 };
    expect(remainingTtlSeconds(almostOver, config, now)).toBe(60);
  });

  it('hết hạn tuyệt đối ⇒ expired dù vừa hoạt động', () => {
    const config = testConfig({ sessionTtlSeconds: 10, sessionIdleTtlSeconds: 10 });
    const now = Date.now();
    const expired = { ...session(config, now), absoluteExpiresAt: now - 1, lastSeenAt: now };

    expect(isExpired(expired, config, now)).toBe(true);
  });

  it('idle quá hạn ⇒ expired dù TTL tuyệt đối còn', () => {
    const config = testConfig({ sessionTtlSeconds: 86_400, sessionIdleTtlSeconds: 60 });
    const now = Date.now();
    const idle = { ...session(config, now), lastSeenAt: now - 61_000 };

    expect(isExpired(idle, config, now)).toBe(true);
  });
});

describe('store memory', () => {
  it('ghi rồi đọc lại được', async () => {
    const config = testConfig();
    const store = createSessionStore(config);
    const created = session(config);

    await store.put(created);

    expect(await store.get(created.sid)).toEqual(created);
    await store.close();
  });

  it('phiên hết hạn KHÔNG đọc được (Map không có TTL nên store phải tự kiểm)', async () => {
    const config = testConfig({ sessionIdleTtlSeconds: 1, sessionTtlSeconds: 1 });
    const store = createSessionStore(config);
    const stale = { ...session(config), lastSeenAt: Date.now() - 5_000 };

    await store.put(stale);

    expect(await store.get(stale.sid)).toBeNull();
    await store.close();
  });

  it('destroy xoá hẳn', async () => {
    const config = testConfig();
    const store = createSessionStore(config);
    const created = session(config);
    await store.put(created);

    await store.destroy(created.sid);

    expect(await store.get(created.sid)).toBeNull();
    await store.close();
  });
});

describe('store redis', () => {
  it('ghi với khoá có tiền tố riêng và TTL bằng min(tuyệt đối, idle)', async () => {
    const config = testConfig({ sessionStore: 'redis', sessionTtlSeconds: 3600, sessionIdleTtlSeconds: 600 });
    const client = fakeRedis();
    const store = createSessionStore(config, { redisClient: client });
    const created = session(config);

    await store.put(created);

    const entry = client.entries.get(sessionKey(created.sid));
    expect(entry?.ttl).toBe(600);
    // Tiền tố riêng để không giẫm key của core (cùng một Redis).
    expect(sessionKey(created.sid)).toContain('agentos:bff:sess:');
    await store.close();
  });

  it('đọc lại được bản ghi vừa ghi', async () => {
    const config = testConfig({ sessionStore: 'redis' });
    const client = fakeRedis();
    const store = createSessionStore(config, { redisClient: client });
    const created = session(config);
    await store.put(created);

    expect(await store.get(created.sid)).toEqual(created);
    await store.close();
  });

  it('bản ghi rác (JSON hỏng) ⇒ trả null và xoá, không ném', async () => {
    const config = testConfig({ sessionStore: 'redis' });
    const client = fakeRedis();
    const store = createSessionStore(config, { redisClient: client });
    client.entries.set(sessionKey('sid-rac'), { value: 'không-phải-json', ttl: 60 });

    expect(await store.get('sid-rac')).toBeNull();
    expect(client.entries.has(sessionKey('sid-rac'))).toBe(false);
    await store.close();
  });

  it('phiên đã hết hạn còn sót trong Redis ⇒ trả null và xoá', async () => {
    const config = testConfig({ sessionStore: 'redis', sessionIdleTtlSeconds: 1, sessionTtlSeconds: 1 });
    const client = fakeRedis();
    const store = createSessionStore(config, { redisClient: client });
    const stale = { ...session(config), lastSeenAt: Date.now() - 5_000 };
    client.entries.set(sessionKey(stale.sid), { value: JSON.stringify(stale), ttl: 60 });

    expect(await store.get(stale.sid)).toBeNull();
    await store.close();
  });
});

describe('bản ghi phiên', () => {
  it('mỗi phiên có sid và csrfToken riêng, khác nhau', () => {
    const a = session();
    const b = session();

    expect(a.sid).not.toBe(b.sid);
    expect(a.csrfToken).not.toBe(b.csrfToken);
    // sid và csrf không được là cùng một giá trị: biết csrf (JS đọc được)
    // không được phép suy ra sid (credential).
    expect(a.sid).not.toBe(a.csrfToken);
  });
});
