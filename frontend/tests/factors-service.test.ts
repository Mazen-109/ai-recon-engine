/**
 * Spec 005 T032 — the login's two answers, and the second-factor verification.
 *
 * `login` and `verifySecondFactor` are exercised against a mocked `fetch`, because what
 * they do is decide whether an access token gets set, and that decision is control flow
 * inside `api.ts` that a module mock would skip. `factors.ts`, which only validates
 * responses, is tested against a mocked `api` object in `factors-api.test.ts`.
 *
 * The property that matters most: **a challenge sets no token**. An account with a factor
 * that ended up "signed in" after the password would be the bug this whole spec exists
 * to prevent, repeated in the client.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  cancelRecoveryByLink,
  getAccessToken,
  login,
  sendSecondFactorCode,
  setAccessToken,
  startRecovery,
  verifySecondFactor,
} from '../src/services/api';

const CHALLENGE = {
  second_factor_required: true,
  methods: ['totp'],
  phone_last_digits: null,
  expires_in: 300,
  recovery_pending: false,
};

function respond(status: number, body: unknown): void {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(
      new Response(JSON.stringify(body), {
        status,
        headers: { 'Content-Type': 'application/json' },
      }),
    ),
  );
}

beforeEach(() => {
  setAccessToken(null);
});

afterEach(() => {
  vi.unstubAllGlobals();
  setAccessToken(null);
});

describe('login', () => {
  it('sets the token when the account has no second factor', async () => {
    respond(200, { access_token: 'token-a', token_type: 'Bearer', expires_in: 900 });
    const result = await login('owner@example.com', 'Recon!Engine7');
    expect('second_factor_required' in result).toBe(false);
    expect(getAccessToken()).toBe('token-a');
  });

  it('returns the challenge and sets no token when a second factor is required', async () => {
    respond(200, CHALLENGE);
    const result = await login('owner@example.com', 'Recon!Engine7');
    expect(result).toEqual(CHALLENGE);
    expect(getAccessToken()).toBeNull();
  });

  it('refuses a body that is neither answer', async () => {
    respond(200, { second_factor_required: false });
    await expect(login('owner@example.com', 'Recon!Engine7')).rejects.toThrow();
    expect(getAccessToken()).toBeNull();
  });
});

describe('verifySecondFactor', () => {
  it('sets the token once the code is accepted', async () => {
    respond(200, { access_token: 'token-b', token_type: 'Bearer', expires_in: 900 });
    await verifySecondFactor('totp', '123456');
    expect(getAccessToken()).toBe('token-b');
  });

  it('sets no token when the code is refused', async () => {
    respond(401, {
      type: 'about:blank',
      title: 'Unauthorized',
      status: 401,
      detail: "That code didn't work.",
      error_code: 'second_factor_invalid',
    });
    await expect(verifySecondFactor('totp', '000000')).rejects.toMatchObject({ status: 401 });
    expect(getAccessToken()).toBeNull();
  });

  it('sends the method and code, and nothing else', async () => {
    respond(200, { access_token: 'token-c', token_type: 'Bearer', expires_in: 900 });
    await verifySecondFactor('totp', '654321');
    const [, init] = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0] as [
      string,
      RequestInit,
    ];
    expect(JSON.parse(init.body as string)).toEqual({ method: 'totp', code: '654321' });
  });
});

describe('sendSecondFactorCode', () => {
  it('asks for a code by the method and sets no token', async () => {
    respond(202, { expires_in: 300, sends_remaining: 2 });
    const sent = await sendSecondFactorCode('sms_code');
    expect(sent).toEqual({ expires_in: 300, sends_remaining: 2 });
    const [path, init] = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0] as [
      string,
      RequestInit,
    ];
    expect(path).toMatch(/\/auth\/second-factor\/send$/);
    expect(JSON.parse(init.body as string)).toEqual({ method: 'sms_code' });
    expect(getAccessToken()).toBeNull();
  });
});

describe('delayed recovery, before any session', () => {
  it('starts one from the pending sign-in and sets no token', async () => {
    respond(202, { started_at: '2026-10-25T10:00:00Z', effective_at: '2026-11-01T10:00:00Z' });
    const status = await startRecovery();
    expect(status.effective_at).toBe('2026-11-01T10:00:00Z');
    expect(getAccessToken()).toBeNull();
  });

  it('cancels by the link with the token, and nothing else', async () => {
    respond(200, { message: 'If a recovery was pending for this link, it is cancelled.' });
    await cancelRecoveryByLink('org.secret');
    const [, init] = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0] as [
      string,
      RequestInit,
    ];
    expect(JSON.parse(init.body as string)).toEqual({ token: 'org.secret' });
  });
});
