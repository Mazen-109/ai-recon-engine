/**
 * Spec 005 T034, T041 — the five-minute confirmation (FR-003, D7, research R9).
 *
 * Security changes answer `403 reauthentication_required` when this session has not
 * confirmed the password (and a factor, once one is active) in the last five minutes. This
 * is the dialog that confirms; `useReauthentication` decides when to show it and retries
 * the change afterwards.
 *
 * With a factor that sends its code (email, SMS), the code is sent only when asked for,
 * from here; an account with several factors chooses which to confirm with. A texted
 * factor is shown only by the last two digits of its number (FR-031).
 *
 * The dialog is the shared `Dialog`: focus moves in and is trapped, Escape cancels, and the
 * scrim does not dismiss it by reflex.
 */
import { useState } from 'react';
import type { FormEvent, JSX } from 'react';

import { maskedPhone } from './factorLabels';
import { Button } from '../../components/Button';
import { ChoiceGroup } from '../../components/Choice';
import { Dialog } from '../../components/Dialog';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
import type { FactorKind, FactorSummary } from '../../lib/schemas';
import { describeProblem } from '../../services/auth';
import { reauthenticate, sendReauthenticationCode } from '../../services/factors';
import styles from '../workspace.module.css';

interface ReauthenticateDialogProps {
  /** The account's active factors; none means the password alone confirms. */
  factors: readonly FactorSummary[];
  onConfirmed: () => void;
  onCancel: () => void;
}

const ORDER: readonly FactorKind[] = ['totp', 'sms_code', 'email_code'];

export function ReauthenticateDialog({
  factors,
  onConfirmed,
  onCancel,
}: ReauthenticateDialogProps): JSX.Element {
  const held = ORDER.filter((kind) => factors.some((f) => f.kind === kind));
  const phone = maskedPhone(factors.find((f) => f.kind === 'sms_code')?.phone_last_digits ?? null);
  const needsCode = held.length > 0;

  const [method, setMethod] = useState<FactorKind | undefined>(held[0]);
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [sent, setSent] = useState<ReadonlySet<FactorKind>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const sends = method === 'email_code' || method === 'sms_code';
  const sentHere = method !== undefined && sent.has(method);
  const showCode = needsCode && (!sends || sentHere);
  const destination = method === 'sms_code' ? phone : 'your email';

  async function send(): Promise<void> {
    if (method !== 'email_code' && method !== 'sms_code') return;
    setBusy(true);
    setError(null);
    try {
      await sendReauthenticationCode(method);
      setSent((current) => new Set(current).add(method));
    } catch (err) {
      setError(describeProblem(err));
    } finally {
      setBusy(false);
    }
  }

  async function onSubmit(event: FormEvent): Promise<void> {
    event.preventDefault();
    if (password === '' || (needsCode && code.trim() === '')) {
      setError(needsCode ? 'Enter your password and a code.' : 'Enter your password.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await reauthenticate(
        password,
        needsCode && method !== undefined ? { method, code: code.replace(/\s+/g, '') } : undefined,
      );
      onConfirmed();
    } catch (err) {
      setError(describeProblem(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      titleId="reauthenticate-title"
      title="Confirm it's you"
      busy={busy}
      onCancel={onCancel}
      initialFocus="#reauthenticate-password"
    >
      <form onSubmit={(e) => void onSubmit(e)} noValidate className={styles.stack}>
        <p className={styles.prose}>
          Changing how your account is protected needs your password
          {needsCode ? ' and a code from your second factor' : ''}.
        </p>
        <Field
          id="reauthenticate-password"
          label="Password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => {
            setPassword(e.target.value);
          }}
          required
        />
        {held.length > 1 && method !== undefined && (
          <ChoiceGroup
            id="reauthenticate-method"
            legend="Confirm with"
            name="reauthenticate-method"
            options={held.map((kind) => ({
              value: kind,
              label:
                kind === 'totp'
                  ? 'Authenticator app'
                  : kind === 'sms_code'
                    ? `Text message to ${phone}`
                    : 'Email',
            }))}
            value={method}
            onChange={(next) => {
              setMethod(next);
              setCode('');
              setError(null);
            }}
            disabled={busy}
          />
        )}
        {needsCode && sends && (
          <Button
            type="button"
            onClick={() => {
              void send();
            }}
            disabled={busy}
          >
            {sentHere ? 'Send another' : `Send a code to ${destination}`}
          </Button>
        )}
        {showCode && (
          <Field
            id="reauthenticate-code"
            label="Authentication code"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={7}
            value={code}
            onChange={(e) => {
              setCode(e.target.value);
            }}
            hint={sends ? 'The code expires in 5 minutes.' : undefined}
            required
          />
        )}
        {error !== null && (
          <Notice tone="error" alert>
            {error}
          </Notice>
        )}
        <div className={styles.actions}>
          <Button type="button" onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" loading={busy}>
            Confirm
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
