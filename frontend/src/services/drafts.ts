/**
 * T121 — in-progress form state, preserved across an involuntary sign-out.
 *
 * The spec's edge case: a user is halfway through editing their profile when a password
 * change in another tab revokes this session. Without this they are redirected to
 * sign-in, come back, and find their work gone — punished for a security action they
 * themselves took.
 *
 * **`sessionStorage`, and only for form drafts.** The access token deliberately never
 * goes to web storage (research.md R11) because any injected script can read it. That
 * reasoning applies to *credentials*, not to a display name the user just typed and can
 * see on screen anyway — an attacker who can read this can already read the form. The
 * rule that matters is the one this module cannot break on its own, so it is stated
 * plainly: **never pass a password, token, or secret to `saveDraft`.** `SettingsPage`
 * saves its profile fields and not its password fields, for exactly this reason.
 *
 * `sessionStorage` rather than `localStorage` so a draft dies with the tab instead of
 * outliving the machine's owner.
 */

const PREFIX = 'recon.draft.';

function storage(): Storage | null {
  try {
    return window.sessionStorage;
  } catch {
    // Blocked by a privacy setting or unavailable in this context. Losing a draft is a
    // far better outcome than throwing inside a redirect handler.
    return null;
  }
}

export function saveDraft(key: string, value: Record<string, string>): void {
  const store = storage();
  if (!store) return;
  try {
    store.setItem(PREFIX + key, JSON.stringify(value));
  } catch {
    // Quota exceeded, most likely. Same reasoning as above.
  }
}

/** Read a draft **and remove it** — restoring twice would resurrect stale edits. */
export function takeDraft(key: string): Record<string, string> | null {
  const store = storage();
  if (!store) return null;

  const raw = store.getItem(PREFIX + key);
  if (raw === null) return null;
  store.removeItem(PREFIX + key);

  try {
    const parsed: unknown = JSON.parse(raw);
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) return null;

    // Narrow to string values rather than trusting the shape: this came from storage,
    // which another script on the origin could have written.
    const result: Record<string, string> = {};
    for (const [k, v] of Object.entries(parsed as Record<string, unknown>)) {
      if (typeof v === 'string') result[k] = v;
    }
    return result;
  } catch {
    return null;
  }
}

export function clearDraft(key: string): void {
  storage()?.removeItem(PREFIX + key);
}
