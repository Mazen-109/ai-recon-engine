/**
 * T119 — profile and password settings (US4, FR-025, FR-026). Restyled at T033.
 *
 * Two forms with deliberately different behaviour around the T121 draft mechanism: the
 * **profile** form is preserved across an involuntary sign-out, and the **password** form
 * is not. A display name is the user's own visible text; the current and new passwords
 * are credentials and never touch storage of any kind (see `services/drafts.ts`).
 *
 * The password form warns before submitting that other sessions will end. FR-026 is a
 * deliberate, useful consequence — it is how a user evicts a device they no longer
 * control — but a user who is not told will read the sign-out on their phone as the
 * change having broken something.
 *
 * ## Four messages, three of them not errors, and the tones say which
 *
 * This screen carries the widest spread of message kinds in the product, and before the
 * restyle all four were the same unstyled paragraph distinguished only by `role`:
 *
 * - the sessions warning — standing copy, present on first render, **never** announced;
 * - the draft-restored notice — a `role="status"` about something that already happened;
 * - "Profile saved" / "Password changed" — `role="status"`, confirmations;
 * - a failed save — `role="alert"`, announced assertively.
 *
 * `Notice` takes `alert` as a prop precisely so a caller states which of these it is. The
 * two `role="status"` messages keep that role rather than becoming `alert`s: a confirmation
 * that interrupts what a screen reader was saying is worse than one that waits its turn.
 * The warning stays un-announced for the stronger reason — it is on screen before the user
 * has done anything, and an assertive region there would read the warning over the page's
 * own heading.
 */

import { useCallback, useEffect, useState } from 'react';
import type { FormEvent, JSX } from 'react';

import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
import { Skeleton } from '../../components/Skeleton';
import { StatusPill } from '../../components/StatusPill';
import { Link } from 'react-router-dom';

import { Table } from '../../components/Table';
import type { Column } from '../../components/Table';
import styles from '../workspace.module.css';
import { describeAuditAction, describeAuditOutcome, formatWhen } from '../../lib/format';
import {
  changePassword,
  fetchCurrentUser,
  listSecurityActivity,
  updateProfile,
} from '../../services/account';
import type { CurrentUser, SecurityActivityEntry } from '../../services/account';
import { describeProblem } from '../../services/auth';
import { onSessionEnded } from '../../services/api';
import { saveDraft, takeDraft } from '../../services/drafts';

const PROFILE_DRAFT = 'settings.profile';

/**
 * Moved here from the Dashboard on 2026-08-05.
 *
 * "Your recent activity" belongs with the account it describes, not on the workspace
 * summary. This page is where the Account nav item lands, so this is the section's home.
 *
 * Columns match `settings/Sessions.tsx` exactly, and that is deliberate rather than
 * duplication left untidied: the same audit rows shown in two places on one product must
 * not be shown two different ways. Sessions keeps the paginated log for the full history;
 * this is the recent extract you meet on arrival.
 */
const ACTIVITY_COLUMNS: Column<SecurityActivityEntry>[] = [
  {
    key: 'action',
    header: 'Event',
    monumental: true,
    render: (entry) => describeAuditAction(entry.action),
  },
  {
    key: 'outcome',
    header: 'Outcome',
    render: (entry) => {
      const { tone, label } = describeAuditOutcome(entry.outcome);
      return <StatusPill tone={tone} label={label} />;
    },
  },
  {
    key: 'occurred_at',
    header: 'When',
    technical: true,
    render: (entry) => (
      <time dateTime={entry.occurred_at} className={styles.timestamp}>
        {formatWhen(entry.occurred_at)}
      </time>
    ),
  },
];

export function SettingsPage(): JSX.Element {
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [displayName, setDisplayName] = useState('');
  const [timezone, setTimezone] = useState('');
  const [profileBusy, setProfileBusy] = useState(false);
  const [profileError, setProfileError] = useState<string | null>(null);
  const [profileSaved, setProfileSaved] = useState(false);
  const [restored, setRestored] = useState(false);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [passwordBusy, setPasswordBusy] = useState(false);
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [passwordChanged, setPasswordChanged] = useState(false);

  // Kept out of the page's `loading` gate on purpose: the profile form is why a user comes
  // here, and making it wait on a second request would trade the thing they asked for
  // against the thing they did not. The section renders its own skeleton at full height.
  const [activity, setActivity] = useState<SecurityActivityEntry[] | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const me = await fetchCurrentUser();
      setUser(me);

      // A draft left by a session that ended mid-edit wins over the server's values —
      // it is the newer intent, and discarding it is the outcome T121 exists to avoid.
      const draft = takeDraft(PROFILE_DRAFT);
      setDisplayName(draft?.display_name ?? me.display_name ?? '');
      setTimezone(draft?.timezone ?? me.timezone);
      if (draft) setRestored(true);
    } catch (err) {
      setError(describeProblem(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    // A failed activity fetch leaves the section empty rather than replacing the page with
    // an error: the profile and password forms are independent of it and stay usable. The
    // empty copy below reads the same either way, which is honest — "nothing to show" is
    // what the user can act on, and a second error banner is not.
    void listSecurityActivity()
      .then((page) => { setActivity(page.items); })
      .catch(() => { setActivity([]); });
  }, []);

  // Profile fields only. Passwords are never written to storage.
  useEffect(
    () => onSessionEnded(() => { saveDraft(PROFILE_DRAFT, { display_name: displayName, timezone }); }),
    [displayName, timezone],
  );

  async function onSaveProfile(event: FormEvent): Promise<void> {
    event.preventDefault();
    setProfileBusy(true);
    setProfileError(null);
    setProfileSaved(false);
    setRestored(false);
    try {
      const updated = await updateProfile({
        display_name: displayName.trim() === '' ? null : displayName.trim(),
        timezone,
      });
      setUser(updated);
      setProfileSaved(true);
    } catch (err) {
      setProfileError(describeProblem(err));
    } finally {
      setProfileBusy(false);
    }
  }

  async function onChangePassword(event: FormEvent): Promise<void> {
    event.preventDefault();
    setPasswordBusy(true);
    setPasswordError(null);
    setPasswordChanged(false);
    try {
      await changePassword({ current_password: currentPassword, new_password: newPassword });
      setPasswordChanged(true);
      // Cleared on success so the credentials do not sit in component state afterwards.
      setCurrentPassword('');
      setNewPassword('');
    } catch (err) {
      setPasswordError(describeProblem(err));
    } finally {
      setPasswordBusy(false);
    }
  }

  if (loading) {
    return (
      <main className={styles.page}>
        <div className={styles.pageHead}>
          <h1 className={styles.title}>Settings</h1>
        </div>
        <Skeleton lines={6} label="Loading your account" />
      </main>
    );
  }

  if (error !== null || user === null) {
    return (
      <main className={styles.page}>
        <div className={styles.pageHead}>
          <h1 className={styles.title}>Settings</h1>
        </div>
        <Notice tone="error" alert>
          {error ?? 'We could not load your account.'}
        </Notice>
      </main>
    );
  }

  return (
    <main className={styles.page}>
      <div className={styles.pageHead}>
        <h1 className={styles.title}>Settings</h1>
        <p className={styles.lede} data-register="sans">
          Signed in as <b>{user.email}</b> in {user.organization.name}.
        </p>
      </div>

      <section aria-labelledby="profile-heading" className={styles.panel}>
        <div className={styles.panelHead}>
          <h2 id="profile-heading" className={styles.panelTitle}>
            Profile
          </h2>
        </div>

        {restored ? (
          <Notice tone="info" status>
            We kept the changes you had not saved when your session ended.
          </Notice>
        ) : null}

        <form onSubmit={(e) => void onSaveProfile(e)} className={styles.stack}>
          <div className={styles.fieldRow}>
            <Field
              id="display-name"
              label="Display name"
              value={displayName}
              maxLength={100}
              onChange={(e) => { setDisplayName(e.target.value); }}
            />

            <Field
              id="timezone"
              label="Time zone"
              value={timezone}
              onChange={(e) => { setTimezone(e.target.value); }}
              hint="An IANA identifier, for example Europe/London."
            />
          </div>

          {profileError !== null ? (
            <Notice tone="error" alert>
              {profileError}
            </Notice>
          ) : null}
          {profileSaved ? (
            <Notice tone="success" status>
              Profile saved.
            </Notice>
          ) : null}

          <div className={styles.actions}>
            <Button type="submit" variant="primary" loading={profileBusy}>
              {profileBusy ? 'Saving…' : 'Save profile'}
            </Button>
          </div>
        </form>
      </section>

      <section aria-labelledby="password-heading" className={styles.panel}>
        <div className={styles.panelHead}>
          <h2 id="password-heading" className={styles.panelTitle}>
            Change password
          </h2>
        </div>

        {/* Standing copy, on screen before the user has done anything — so it is a Notice
            with neither `alert` nor `status`. It is the consequence FR-026 makes
            deliberate, and a user who is not told reads the sign-out on their phone as
            this change having broken something. */}
        <Notice tone="warning" title="This ends your other sessions">
          Changing your password signs you out everywhere else. This device stays signed
          in.
        </Notice>

        <form onSubmit={(e) => void onChangePassword(e)} className={styles.stack}>
          {/* Chrome logs "Password forms should have (optionally hidden) username fields
              for accessibility" against this form, and it is right: with no username in
              scope a password manager cannot tell *which* account the new password belongs
              to, so it either saves nothing or offers to overwrite an unrelated entry.
              Hidden from both the screen and the accessibility tree — it carries no
              information the user does not already have from "Signed in as" above; it
              exists for the credential manager. */}
          <input
            type="text"
            name="username"
            autoComplete="username"
            value={user.email}
            readOnly
            hidden
            aria-hidden="true"
            tabIndex={-1}
          />

          <div className={styles.fieldRow}>
            <Field
              id="current-password"
              label="Current password"
              type="password"
              autoComplete="current-password"
              value={currentPassword}
              onChange={(e) => { setCurrentPassword(e.target.value); }}
            />

            <Field
              id="new-password"
              label="New password"
              type="password"
              autoComplete="new-password"
              value={newPassword}
              onChange={(e) => { setNewPassword(e.target.value); }}
            />
          </div>

          {passwordError !== null ? (
            <Notice tone="error" alert>
              {passwordError}
            </Notice>
          ) : null}
          {passwordChanged ? (
            <Notice tone="success" status>
              Password changed. Other sessions were signed out.
            </Notice>
          ) : null}

          <div className={styles.actions}>
            <Button
              type="submit"
              variant="primary"
              loading={passwordBusy}
              disabled={currentPassword === '' || newPassword === ''}
            >
              {passwordBusy ? 'Changing…' : 'Change password'}
            </Button>
          </div>
        </form>
      </section>

      {/* Spec 005. A section with a link rather than the controls themselves: adding or
          replacing a factor is a few steps with a secret and recovery codes on screen, and
          that belongs on a page of its own (`/settings/security`). */}
      <section aria-labelledby="second-factor-heading" className={styles.panel}>
        <div className={styles.panelHead}>
          <h2 id="second-factor-heading" className={styles.panelTitle}>
            Second factor
          </h2>
          <Link to="/settings/security" className={styles.panelLink}>
            Security settings
          </Link>
        </div>
        <p className={styles.prose}>
          Ask for a code from your phone after your password, so a stolen password alone
          cannot sign in.
        </p>
      </section>

      <section aria-labelledby="activity-panel-heading" className={styles.panel}>
        <div className={styles.panelHead}>
          <h2 id="activity-panel-heading" className={styles.panelTitle}>
            Your recent activity
          </h2>
          {/* The other half of the split this section's docstring describes. Until this
              link existed, `/settings/sessions` was reachable only by typing the URL: no
              page in the product linked to it, so the full history *and* the only control
              that ends a session someone else is holding were both unreachable through the
              interface. Found by enumerating every anchor on every signed-in screen. */}
          <Link to="/settings/sessions" className={styles.panelLink}>
            All sessions and activity
          </Link>
        </div>
        {/* The caption is not the heading repeated: `Table` hides it visually, so an
            identical string would announce the same words twice to a screen reader for no
            added information. */}
        <Table
          caption="Recent account activity, most recent first"
          columns={ACTIVITY_COLUMNS}
          rows={activity ?? []}
          rowKey={(entry) => entry.id}
          loading={activity === null}
          empty={<p className={styles.prose}>Nothing recorded yet.</p>}
        />
      </section>
    </main>
  );
}
