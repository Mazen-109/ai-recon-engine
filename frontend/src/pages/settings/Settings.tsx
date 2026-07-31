/**
 * T119 — profile and password settings (US4, FR-025, FR-026).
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
 */

import { useCallback, useEffect, useState } from 'react';
import type { FormEvent, JSX } from 'react';

import { changePassword, fetchCurrentUser, updateProfile } from '../../services/account';
import type { CurrentUser } from '../../services/account';
import { describeProblem } from '../../services/auth';
import { onSessionEnded } from '../../services/api';
import { saveDraft, takeDraft } from '../../services/drafts';

const PROFILE_DRAFT = 'settings.profile';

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
      <main>
        <h1>Settings</h1>
        <p>Loading your account…</p>
      </main>
    );
  }

  if (error !== null || user === null) {
    return (
      <main>
        <h1>Settings</h1>
        <p role="alert">{error ?? 'We could not load your account.'}</p>
      </main>
    );
  }

  return (
    <main>
      <h1>Settings</h1>

      <section aria-labelledby="profile-heading">
        <h2 id="profile-heading">Profile</h2>
        <p>
          Signed in as <b>{user.email}</b> in {user.organization.name}.
        </p>

        {restored ? (
          <p role="status">
            We kept the changes you had not saved when your session ended.
          </p>
        ) : null}

        <form onSubmit={(e) => void onSaveProfile(e)}>
          <label htmlFor="display-name">Display name</label>
          <input
            id="display-name"
            value={displayName}
            maxLength={100}
            onChange={(e) => { setDisplayName(e.target.value); }}
          />

          <label htmlFor="timezone">Time zone</label>
          <input
            id="timezone"
            value={timezone}
            onChange={(e) => { setTimezone(e.target.value); }}
            aria-describedby="timezone-help"
          />
          <p id="timezone-help">An IANA identifier, for example Europe/London.</p>

          {profileError !== null ? <p role="alert">{profileError}</p> : null}
          {profileSaved ? <p role="status">Profile saved.</p> : null}

          <button type="submit" disabled={profileBusy}>
            {profileBusy ? 'Saving…' : 'Save profile'}
          </button>
        </form>
      </section>

      <section aria-labelledby="password-heading">
        <h2 id="password-heading">Change password</h2>
        <p>
          Changing your password signs you out everywhere else. This device stays signed
          in.
        </p>

        <form onSubmit={(e) => void onChangePassword(e)}>
          <label htmlFor="current-password">Current password</label>
          <input
            id="current-password"
            type="password"
            autoComplete="current-password"
            value={currentPassword}
            onChange={(e) => { setCurrentPassword(e.target.value); }}
          />

          <label htmlFor="new-password">New password</label>
          <input
            id="new-password"
            type="password"
            autoComplete="new-password"
            value={newPassword}
            onChange={(e) => { setNewPassword(e.target.value); }}
          />

          {passwordError !== null ? <p role="alert">{passwordError}</p> : null}
          {passwordChanged ? (
            <p role="status">Password changed. Other sessions were signed out.</p>
          ) : null}

          <button
            type="submit"
            disabled={passwordBusy || currentPassword === '' || newPassword === ''}
          >
            {passwordBusy ? 'Changing…' : 'Change password'}
          </button>
        </form>
      </section>
    </main>
  );
}
