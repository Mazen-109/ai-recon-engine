/**
 * Spec 005 T033, T041 — the second step of sign-in (FR-006 to FR-015, FR-029 to FR-031,
 * component-states.md).
 *
 * Reached only from the password step, which hands over the challenge in navigation state.
 * The pending sign-in itself is an `HttpOnly` cookie this page never sees (research R2), so
 * a page opened any other way has nothing to complete and goes back to `/sign-in`.
 *
 * **Choosing how.** With more than one factor the user picks one; a texted factor is shown
 * only by the last two digits of its number (FR-031). An emailed or texted code is sent
 * only when asked for (FR-029), and "Send another" says how many sends are left; at none it
 * is disabled with the reason (FR-030). Each send replaces the code before it.
 *
 * **A recovery code** is one more way, offered while unused codes remain (FR-015). Its field
 * takes the code as people copy it, spaces, dashes and lower case included, and signing in
 * with one carries the count that remains to where the user lands (D10), as does any
 * sign-in once three or fewer remain. **A pending delayed recovery** is announced here,
 * because signing in with a factor is one of the ways to cancel it (FR-036); someone who
 * has lost everything is offered the way to start one.
 *
 * Three refusals, each with its own next step (Spec 001 FR-034):
 *
 * - **a wrong code** — one sentence for wrong, expired and replayed alike (FR-014); the
 *   field keeps focus so the next attempt is one keystroke away;
 * - **the throttle** — inputs disabled until the wait passes (FR-012); a refused *send*
 *   disables only sending, since a code already sent may still work;
 * - **the pending sign-in ended** — five minutes passed or it was voided, so the password
 *   is needed again; the only useful control is a link back.
 */
import { useState } from 'react';
import type { FormEvent, JSX } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';

import { AuthScreen } from './AuthScreen';
import styles from './auth.module.css';
import { Button } from '../../components/Button';
import type { SignedInNotice } from '../../components/RecoveryNotices';
import { ChoiceGroup } from '../../components/Choice';
import type { ChoiceOption } from '../../components/Choice';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
import type { CodeSent, FactorKind, SecondFactorChallenge } from '../../lib/schemas';
import { maskedPhone } from '../settings/factorLabels';
import { sendSecondFactorCode } from '../../services/api';
import { describeProblem, problemCode, useAuth } from '../../services/auth';

interface SecondFactorState {
  challenge?: SecondFactorChallenge;
  from?: string;
}

type SentKind = 'email_code' | 'sms_code';
type Method = FactorKind | 'recovery_code';

const CODE_ID = 'second-factor-code';
const METHODS: readonly Method[] = ['totp', 'sms_code', 'email_code', 'recovery_code'];

/** `Field` does not forward a ref, and the input's id is already the label's anchor. */
function focusCode(): void {
  document.getElementById(CODE_ID)?.focus();
}

function isSent(kind: Method): kind is SentKind {
  return kind === 'email_code' || kind === 'sms_code';
}

function label(kind: Method, phone: string): string {
  if (kind === 'totp') return 'Authenticator app';
  if (kind === 'sms_code') return `Text message to ${phone}`;
  if (kind === 'recovery_code') return 'Use a recovery code';
  return 'Email';
}

type Refusal =
  { kind: 'invalid'; message: string } | { kind: 'throttled'; message: string } | { kind: 'ended' };

export function SecondFactorPage(): JSX.Element {
  const location = useLocation();
  const navigate = useNavigate();
  const { completeSecondFactor } = useAuth();
  const state = (location.state as SecondFactorState | null) ?? {};
  const held = METHODS.filter((k) => state.challenge?.methods.includes(k) ?? false);
  const phone = maskedPhone(state.challenge?.phone_last_digits ?? null);

  const [method, setMethod] = useState<Method>(held[0] ?? 'totp');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<Refusal | null>(null);
  const [sent, setSent] = useState<Partial<Record<SentKind, CodeSent>>>({});
  const [sending, setSending] = useState(false);
  const [sendRefused, setSendRefused] = useState<string | null>(null);

  if (state.challenge === undefined) {
    return <Navigate to="/sign-in" replace />;
  }

  function choose(next: Method): void {
    setMethod(next);
    setCode('');
    setRefusal(null);
    setSendRefused(null);
  }

  async function send(kind: SentKind): Promise<void> {
    setSending(true);
    setSendRefused(null);
    try {
      const result = await sendSecondFactorCode(kind);
      setSent((current) => ({ ...current, [kind]: result }));
      focusCode();
    } catch (err) {
      if (problemCode(err) === 'pending_sign_in_invalid') {
        setRefusal({ kind: 'ended' });
      } else {
        setSendRefused(describeProblem(err));
      }
    } finally {
      setSending(false);
    }
  }

  async function onSubmit(event: FormEvent): Promise<void> {
    event.preventDefault();
    const recovery = method === 'recovery_code';
    // A recovery code goes as typed: the server normalizes it, so a copy with spaces,
    // dashes or lower case still works. A six-digit code loses its spaces here.
    const entered = recovery ? code.trim() : code.replace(/\s+/g, '');
    if (recovery ? entered === '' : !/^\d{6}$/.test(entered)) {
      setRefusal({
        kind: 'invalid',
        message: recovery
          ? 'Enter one of your recovery codes.'
          : method === 'totp'
            ? 'Enter the 6-digit code from your authenticator app.'
            : 'Enter the 6-digit code we sent you.',
      });
      focusCode();
      return;
    }
    setBusy(true);
    setRefusal(null);
    try {
      const signedIn = await completeSecondFactor(method, entered);
      const notice: SignedInNotice = {};
      if (signedIn.recovery_codes_remaining != null) {
        notice.recoveryCodesRemaining = signedIn.recovery_codes_remaining;
      }
      if (signedIn.recovery_cancelled) notice.recoveryCancelled = true;
      void navigate(state.from ?? '/', { replace: true, state: notice });
    } catch (err) {
      const reason = problemCode(err);
      if (reason === 'pending_sign_in_invalid') {
        setRefusal({ kind: 'ended' });
      } else if (reason === 'rate_limited') {
        setRefusal({ kind: 'throttled', message: describeProblem(err) });
      } else {
        setRefusal({ kind: 'invalid', message: describeProblem(err) });
        setCode('');
        focusCode();
      }
    } finally {
      setBusy(false);
    }
  }

  if (refusal?.kind === 'ended') {
    return (
      <AuthScreen
        title="Sign in again"
        footer={
          <p>
            <Link to="/sign-in">Back to sign in</Link>
          </p>
        }
      >
        <Notice tone="warning" alert>
          Your sign-in timed out. Enter your password again to continue.
        </Notice>
      </AuthScreen>
    );
  }

  const throttled = refusal?.kind === 'throttled';
  const sentHere = isSent(method) ? sent[method] : undefined;
  const awaitingSend = isSent(method) && sentHere === undefined;
  const destination = method === 'sms_code' ? phone : 'your email';
  const intro =
    method === 'totp'
      ? 'Open your authenticator app and enter the 6-digit code it shows for AI Recon Engine.'
      : method === 'recovery_code'
        ? 'Enter one of the recovery codes you saved when you set up your second factor. Each works once.'
        : awaitingSend
          ? `We'll send a 6-digit code to ${destination}.`
          : `Enter the 6-digit code we sent to ${destination}.`;
  const options: ChoiceOption<Method>[] = held.map((k) => ({
    value: k,
    label: label(k, phone),
  }));

  return (
    <AuthScreen
      title="Enter your code"
      intro={intro}
      footer={
        <>
          <p>
            <Link to="/sign-in/recover" state={{ challenge: state.challenge }}>
              I've lost my factor and my recovery codes
            </Link>
          </p>
          <p>
            <Link to="/sign-in">Use a different account</Link>
          </p>
        </>
      }
    >
      <div className={styles.stack}>
        {state.challenge.recovery_pending && (
          <Notice tone="warning">
            A recovery of this account is pending. Signing in with your factor cancels it.
          </Notice>
        )}
        {held.length > 1 && (
          <ChoiceGroup
            id="second-factor-method"
            legend="How do you want to get your code?"
            name="second-factor-method"
            options={options}
            value={method}
            onChange={choose}
            disabled={busy || sending}
          />
        )}

        {awaitingSend ? (
          <Button
            variant="primary"
            className={styles.submit}
            loading={sending}
            disabled={sendRefused !== null}
            onClick={() => {
              if (isSent(method)) void send(method);
            }}
          >
            Send a code to {destination}
          </Button>
        ) : (
          <form onSubmit={(e) => void onSubmit(e)} noValidate className={styles.stack}>
            <Field
              id={CODE_ID}
              label={method === 'recovery_code' ? 'Recovery code' : 'Authentication code'}
              inputMode={method === 'recovery_code' ? 'text' : 'numeric'}
              autoComplete={method === 'recovery_code' ? 'off' : 'one-time-code'}
              maxLength={method === 'recovery_code' ? 16 : 7}
              value={code}
              onChange={(e) => {
                setCode(e.target.value);
              }}
              disabled={throttled}
              hint={sentHere !== undefined ? 'The code expires in 5 minutes.' : undefined}
              required
              autoFocus
            />

            {refusal !== null && (
              <Notice tone="error" alert>
                {refusal.message}
              </Notice>
            )}

            <Button
              type="submit"
              variant="primary"
              className={styles.submit}
              loading={busy}
              disabled={throttled}
            >
              Verify
            </Button>

            {sentHere !== undefined && isSent(method) && (
              <>
                <Button
                  loading={sending}
                  disabled={sentHere.sends_remaining === 0 || sendRefused !== null}
                  onClick={() => {
                    if (isSent(method)) void send(method);
                  }}
                >
                  Send another ({sentHere.sends_remaining} left)
                </Button>
                {sentHere.sends_remaining === 0 && (
                  <p className={styles.prose}>
                    No more codes can be sent for this sign-in. Use the last one, or sign in again
                    to get more.
                  </p>
                )}
              </>
            )}
          </form>
        )}

        {sendRefused !== null && (
          <Notice tone="error" alert>
            {sendRefused}
          </Notice>
        )}
      </div>
    </AuthScreen>
  );
}
