/**
 * Spec 005 T034 — the five-minute confirmation (FR-003, D7, research R9).
 *
 * Security changes answer `403 reauthentication_required` when this session has not
 * confirmed the password (and a factor, once one is active) in the last five minutes. This
 * is the dialog that confirms; `useReauthentication` decides when to show it and retries
 * the change afterwards.
 *
 * The dialog is the shared `Dialog`: focus moves in and is trapped, Escape cancels, and the
 * scrim does not dismiss it by reflex.
 */
import { useState } from 'react';
import type { FormEvent, JSX } from 'react';

import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
import { describeProblem } from '../../services/auth';
import { reauthenticate } from '../../services/factors';
import styles from '../workspace.module.css';

interface ReauthenticateDialogProps {
  /** Whether a factor is active, so a code is needed as well as the password. */
  needsCode: boolean;
  onConfirmed: () => void;
  onCancel: () => void;
}

export function ReauthenticateDialog({
  needsCode,
  onConfirmed,
  onCancel,
}: ReauthenticateDialogProps): JSX.Element {
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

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
        needsCode ? { method: 'totp', code: code.replace(/\s+/g, '') } : undefined,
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
          {needsCode ? ' and a code from your authenticator app' : ''}.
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
        {needsCode && (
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
