/**
 * Spec 005 T034, T041 — enrolling (or replacing) a second factor.
 *
 * **Setup starts on a click, not on mount.** Starting creates a pending enrollment and
 * replaces any earlier one, so a request fired by an effect would run twice under
 * StrictMode's double mount and leave the page showing a secret the server had already
 * replaced, or send two codes of which only the second works. A button makes the request
 * exactly once without needing `useOncePerKey` for it.
 *
 * - **An authenticator app**: the QR code is the server's SVG shown as an image (`data:`
 *   URI), not inserted as markup, so nothing in it can run on this page. The secret is
 *   shown beside it for manual entry.
 * - **Text message codes**: the number is entered in international form and checked by the
 *   server, which answers a malformed one with `422 invalid_phone_number`; the user stays
 *   on the number to correct it. Sending the code is what starts the setup (FR-031).
 * - **Email codes**: the code goes to the account's address. The overview offers this only
 *   beside another factor (FR-032).
 *
 * A sent code can be sent again, which starts the setup again and voids the code before.
 * Proving it needs the acknowledgement that recovery without codes takes seven days
 * (FR-028). On the first factor the server returns ten recovery codes, once, and they are
 * shown in `RecoveryCodes`, which cannot be left until the user says they saved them.
 */
import { useEffect, useState } from 'react';
import type { FormEvent, JSX } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';

import { RecoveryCodes } from './RecoveryCodes';
import { useReauthentication } from './useReauthentication';
import { Button } from '../../components/Button';
import { Choice } from '../../components/Choice';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
import { factorKindSchema } from '../../lib/schemas';
import type { FactorKind, PendingEnrollment, SecondFactorOverview } from '../../lib/schemas';
import { describeProblem } from '../../services/auth';
import { getOverview, proveEnrollment, startEnrollment } from '../../services/factors';
import styles from '../workspace.module.css';

/** What the heading calls each kind, with and without its article. */
const NOUN: Record<FactorKind, { add: string; replace: string }> = {
  totp: { add: 'an authenticator app', replace: 'authenticator app' },
  sms_code: { add: 'text message codes', replace: 'text message codes' },
  email_code: { add: 'email codes', replace: 'email codes' },
};

const BEFORE: Record<FactorKind, string> = {
  totp:
    'You need an authenticator app on your phone. Setting one up shows a QR code and a ' +
    'secret; nothing changes until you enter a code from the app.',
  sms_code:
    'Enter the number of a phone that receives text messages. We send it a 6-digit code; ' +
    'nothing changes until you enter it here.',
  email_code:
    'We send a 6-digit code to your email address; nothing changes until you enter it here.',
};

export function EnrollFactorPage(): JSX.Element {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const parsedKind = factorKindSchema.safeParse(params.get('kind'));
  const kind = parsedKind.success ? parsedKind.data : 'totp';
  const sends = kind !== 'totp';

  const [overview, setOverview] = useState<SecondFactorOverview | null>(null);
  const [pending, setPending] = useState<PendingEnrollment | null>(null);
  const [phone, setPhone] = useState('');
  const [code, setCode] = useState('');
  const [acknowledged, setAcknowledged] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    void getOverview()
      .then((result) => {
        if (!cancelled) setOverview(result);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  const replacing = overview?.factors.some((f) => f.kind === kind) ?? false;
  const { run, dialog } = useReauthentication(overview?.factors ?? []);

  async function begin(): Promise<void> {
    setBusy(true);
    setError(null);
    try {
      const started = await run(() =>
        kind === 'sms_code' ? startEnrollment(kind, phone.trim()) : startEnrollment(kind),
      );
      if (started !== undefined) {
        setPending(started);
        setCode('');
      }
    } catch (err) {
      setError(describeProblem(err));
    } finally {
      setBusy(false);
    }
  }

  async function activate(event: FormEvent): Promise<void> {
    event.preventDefault();
    const entered = code.replace(/\s+/g, '');
    setBusy(true);
    setError(null);
    try {
      const activated = await run(() => proveEnrollment(kind, entered));
      if (activated === undefined) return;
      if (activated.recovery_codes !== null) {
        setCodes(activated.recovery_codes);
      } else {
        void navigate('/settings/security');
      }
    } catch (err) {
      setError(describeProblem(err));
      setCode('');
    } finally {
      setBusy(false);
    }
  }

  const heading =
    pending === null
      ? 'Before you start'
      : sends
        ? 'Enter the code we sent'
        : 'Scan, then enter a code';

  return (
    <main className={styles.page}>
      <div className={styles.pageHead}>
        <h1 className={styles.title}>
          {replacing ? `Replace your ${NOUN[kind].replace}` : `Add ${NOUN[kind].add}`}
        </h1>
      </div>

      <section aria-labelledby="enroll-heading" className={styles.panel}>
        <h2 id="enroll-heading" className={styles.panelTitle}>
          {heading}
        </h2>

        {pending === null ? (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void begin();
            }}
            noValidate
            className={styles.stack}
          >
            <p className={styles.prose}>
              {BEFORE[kind]}
              {replacing ? ' What you have now keeps working until then.' : ''}
            </p>
            {kind === 'sms_code' && (
              <Field
                id="enroll-phone"
                label="Phone number"
                type="tel"
                inputMode="tel"
                autoComplete="tel"
                value={phone}
                onChange={(e) => {
                  setPhone(e.target.value);
                }}
                hint="International form: + and the country code, then the number, with no spaces. For example +447700900123."
                required
              />
            )}
            <div className={styles.actions}>
              <Link to="/settings/security" className={styles.panelLink}>
                Cancel
              </Link>
              <Button type="submit" variant="primary" loading={busy}>
                {sends ? 'Send code' : 'Begin setup'}
              </Button>
            </div>
          </form>
        ) : (
          <form onSubmit={(e) => void activate(e)} noValidate className={styles.stack}>
            {pending.totp_qr_svg != null && (
              <img
                className={styles.qr}
                src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(pending.totp_qr_svg)}`}
                alt="QR code to scan with your authenticator app"
                width={200}
                height={200}
              />
            )}
            {pending.totp_secret != null && (
              <p className={styles.prose}>
                Can't scan it? Enter this key instead:{' '}
                <span className={styles.technical}>{pending.totp_secret}</span>
              </p>
            )}
            <Field
              id="enroll-code"
              label={sends ? 'Code' : 'Authentication code'}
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
            <Choice
              id="enroll-acknowledge"
              type="checkbox"
              label="I understand that without my recovery codes, recovering this account takes 7 days."
              checked={acknowledged}
              onChange={(e) => {
                setAcknowledged(e.target.checked);
              }}
            />
            <div className={styles.actions}>
              {sends && (
                <Button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    void begin();
                  }}
                >
                  Send another
                </Button>
              )}
              <Button
                type="submit"
                variant="primary"
                loading={busy}
                disabled={!acknowledged || code.trim() === ''}
              >
                Turn on
              </Button>
            </div>
          </form>
        )}

        {error !== null && (
          <Notice tone="error" alert>
            {error}
          </Notice>
        )}
      </section>

      {dialog}
      {codes !== null && (
        <RecoveryCodes
          codes={codes}
          onDone={() => {
            setCodes(null);
            void navigate('/settings/security');
          }}
        />
      )}
    </main>
  );
}
