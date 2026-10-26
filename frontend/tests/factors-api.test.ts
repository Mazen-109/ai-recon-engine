/**
 * Spec 005 T032 — `factors.ts`, against a mocked `api` object.
 *
 * Split from `factors-service.test.ts` because a module mock is hoisted over the whole
 * file, and that file needs the real `api.ts` under a mocked `fetch`. Found at the Phase 3
 * checkpoint: `factors.ts` sat at **0% coverage**, the hole `account-service.test.ts`
 * describes, since every page test mocks the module. What it does is parse what the
 * server returns, and these responses carry a secret and recovery codes the user sees
 * once, so a shape the server did not send must fail here and not render.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import {
  cancelMyRecovery,
  getOverview,
  proveEnrollment,
  reauthenticate,
  regenerateRecoveryCodes,
  removeFactor,
  sendReauthenticationCode,
  startEnrollment,
} from '../src/services/factors';
import * as apiModule from '../src/services/api';

vi.mock('../src/services/api', async () => {
  const actual = await vi.importActual<typeof apiModule>('../src/services/api');
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() } };
});

type MockedApi = {
  get: ReturnType<typeof vi.fn>;
  post: ReturnType<typeof vi.fn>;
  delete: ReturnType<typeof vi.fn>;
};
const api = (apiModule as unknown as { api: MockedApi }).api;

const OVERVIEW = {
  factors: [
    {
      kind: 'totp',
      proved_at: '2026-10-23T10:00:00Z',
      last_used_at: null,
      phone_last_digits: null,
    },
  ],
  recovery_codes_remaining: 10,
  recovery: null,
  enrollable: ['totp'],
};

beforeEach(() => vi.clearAllMocks());

describe('getOverview', () => {
  it('requests the overview and parses it', async () => {
    api.get.mockResolvedValue(OVERVIEW);
    const overview = await getOverview();
    expect(api.get).toHaveBeenCalledWith('/me/second-factors');
    expect(overview.factors[0]?.kind).toBe('totp');
  });

  it('refuses a factor of a kind the client does not know', async () => {
    api.get.mockResolvedValue({ ...OVERVIEW, factors: [{ ...OVERVIEW.factors[0], kind: 'x' }] });
    await expect(getOverview()).rejects.toThrow();
  });
});

describe('startEnrollment', () => {
  it('sends the kind and parses the pending enrollment', async () => {
    api.post.mockResolvedValue({
      kind: 'totp',
      expires_in: 900,
      totp_secret: 'JBSWY3DPEHPK3PXP',
      totp_qr_svg: '<svg xmlns="http://www.w3.org/2000/svg"></svg>',
      code_sent: false,
    });
    const pending = await startEnrollment('totp');
    expect(api.post).toHaveBeenCalledWith('/me/second-factors', { kind: 'totp' });
    expect(pending.totp_secret).toBe('JBSWY3DPEHPK3PXP');
  });

  it('sends the number with a texted factor, and only then', async () => {
    api.post.mockResolvedValue({ kind: 'sms_code', expires_in: 900, code_sent: true });
    await startEnrollment('sms_code', '+447700900123');
    expect(api.post).toHaveBeenCalledWith('/me/second-factors', {
      kind: 'sms_code',
      phone: '+447700900123',
    });
  });

  it('refuses a response without `code_sent`', async () => {
    api.post.mockResolvedValue({ kind: 'totp', expires_in: 900 });
    await expect(startEnrollment('totp')).rejects.toThrow();
  });
});

describe('proveEnrollment', () => {
  it('sends the code with the acknowledgement, and returns the codes', async () => {
    const codes = Array.from({ length: 10 }, (_, i) => `AAAAA-BBBB${String(i)}`);
    api.post.mockResolvedValue({ overview: OVERVIEW, sessions_ended: 2, recovery_codes: codes });
    const activated = await proveEnrollment('totp', '123456');
    expect(api.post).toHaveBeenCalledWith('/me/second-factors/totp/proof', {
      code: '123456',
      acknowledged_recovery_terms: true,
    });
    expect(activated.recovery_codes).toEqual(codes);
  });

  it('refuses recovery codes that are not a list of strings', async () => {
    api.post.mockResolvedValue({ overview: OVERVIEW, sessions_ended: 0, recovery_codes: 'x' });
    await expect(proveEnrollment('totp', '123456')).rejects.toThrow();
  });
});

describe('reauthenticate', () => {
  it('sends the password alone when no factor is given', async () => {
    api.post.mockResolvedValue(undefined);
    await reauthenticate('Recon!Engine7');
    expect(api.post).toHaveBeenCalledWith('/me/reauthenticate', { password: 'Recon!Engine7' });
  });

  it('sends the factor beside the password when one is given', async () => {
    api.post.mockResolvedValue(undefined);
    await reauthenticate('Recon!Engine7', { method: 'totp', code: '123456' });
    expect(api.post).toHaveBeenCalledWith('/me/reauthenticate', {
      password: 'Recon!Engine7',
      method: 'totp',
      code: '123456',
    });
  });
});

describe('sendReauthenticationCode', () => {
  it('asks for a code by the method, and parses what is left', async () => {
    api.post.mockResolvedValue({ expires_in: 300, sends_remaining: 9 });
    const sent = await sendReauthenticationCode('email_code');
    expect(api.post).toHaveBeenCalledWith('/me/reauthenticate/send', { method: 'email_code' });
    expect(sent.sends_remaining).toBe(9);
  });

  it('refuses a body without the count', async () => {
    api.post.mockResolvedValue({ expires_in: 300 });
    await expect(sendReauthenticationCode('sms_code')).rejects.toThrow();
  });
});

describe('recovery', () => {
  it('asks for a new set and parses the ten codes', async () => {
    const codes = Array.from({ length: 10 }, (_, i) => `AAAAA-BBBB${String(i)}`);
    api.post.mockResolvedValue({ codes });
    expect(await regenerateRecoveryCodes()).toEqual({ codes });
    expect(api.post).toHaveBeenCalledWith('/me/recovery-codes');
  });

  it('refuses a set that is not ten codes', async () => {
    api.post.mockResolvedValue({ codes: ['AAAAA-BBBBB'] });
    await expect(regenerateRecoveryCodes()).rejects.toThrow();
  });

  it('cancels a pending recovery from this session', async () => {
    api.delete.mockResolvedValue(undefined);
    await cancelMyRecovery();
    expect(api.delete).toHaveBeenCalledWith('/me/recovery');
  });
});

describe('removeFactor', () => {
  it('asks once without the email confirmation, and parses the overview', async () => {
    api.delete.mockResolvedValue(OVERVIEW);
    await removeFactor('totp', false);
    expect(api.delete).toHaveBeenCalledWith('/me/second-factors/totp');
  });

  it('carries the email confirmation when given', async () => {
    api.delete.mockResolvedValue(OVERVIEW);
    await removeFactor('totp', true);
    expect(api.delete).toHaveBeenCalledWith('/me/second-factors/totp?confirm_email_removal=true');
  });
});
