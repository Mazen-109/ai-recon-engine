/**
 * T037 — appearance and density (FR-017, FR-018, data-model.md §5, R3, R10).
 *
 * The only new logic in Spec 002, and the only state this product persists on the device.
 * Two preferences, one mechanism: each is stored under its own key, validated on read, and
 * applied as its own attribute on `<html>`. Everything downstream is CSS.
 *
 * ## Client-only, and that is a decision rather than an omission
 *
 * Neither preference is sent to the server, written to a profile, or audited (R3,
 * Principle VI). It is a per-device display setting carrying no tenant data — the same
 * person wants dark on a laptop at 23:00 and light on a phone at noon, so a server-side
 * value would be wrong on one of their devices by construction. Storing it there would buy
 * a column, a migration, an endpoint, an authorization check and a tenancy question in
 * exchange for a worse behaviour.
 *
 * ## Storage is user-writable, so it is validated rather than trusted
 *
 * Anything on the origin can write `recon.appearance`, including the user with devtools
 * open. A value that is not one of the known states resolves to that preference's default;
 * it never throws, and a bad value in one key never prevents the other from being applied.
 * The failure being avoided is a blank interface — this code runs before first paint, where
 * an exception leaves the page unstyled and React unmounted.
 *
 * ## Nothing here is on a React render path
 *
 * `applyPreferences` and the two setters write an attribute and return. The cascade does
 * the rest, so switching density recomposes a 2,000-row table in one style recalculation
 * with no re-render and no prop threaded anywhere (R10). A component that branches on
 * density in JavaScript is a defect, not an implementation detail — which is why this
 * module exposes no way to ask "am I compact?" beyond the stored value itself.
 *
 * ## Why a subscription exists at all
 *
 * The CSS already follows the OS on its own: `data-appearance="system"` matches neither
 * attribute block, so `tokens.css` falls through to its `prefers-color-scheme` media query
 * and re-resolves without any help. `watchAppearance` is not what makes system mode work.
 *
 * It exists so the *control* can say which appearance "System" is currently resolving to.
 * Without it the instrument panel would label an OS switch-over with a stale word, which on
 * the one control whose whole purpose is following something else is the state that matters
 * most. Only `system` subscribes, because only `system` can change without the user acting.
 */

export type Appearance = 'light' | 'dark' | 'system';
export type Density = 'comfortable' | 'compact';
/** What `system` resolves to right now. Density has no equivalent, deliberately. */
export type EffectiveAppearance = 'light' | 'dark';

export const APPEARANCE_KEY = 'recon.appearance';
export const DENSITY_KEY = 'recon.density';

export const APPEARANCES: readonly Appearance[] = ['light', 'dark', 'system'];
export const DENSITIES: readonly Density[] = ['comfortable', 'compact'];

export const DEFAULT_APPEARANCE: Appearance = 'system';
export const DEFAULT_DENSITY: Density = 'comfortable';

const DARK_QUERY = '(prefers-color-scheme: dark)';

/**
 * `localStorage` behind a guard, matching `services/drafts.ts`.
 *
 * Merely *touching* `window.localStorage` throws in some privacy configurations, which is
 * why the access is inside the `try` rather than the read that follows it.
 */
function storage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function read<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  const store = storage();
  if (store === null) return fallback;

  let raw: string | null;
  try {
    raw = store.getItem(key);
  } catch {
    return fallback;
  }

  // The one line that makes storage a validated input rather than a trusted one. Note it
  // is an exact match: `DARK` and ` dark ` are not `dark`, because a near-miss is far more
  // likely to be corruption than intent.
  return allowed.includes(raw as T) ? (raw as T) : fallback;
}

function write(key: string, value: string): void {
  const store = storage();
  if (store === null) return;
  try {
    store.setItem(key, value);
  } catch {
    // Quota, or a blocked origin. The attribute is still applied by the caller, so the
    // user's choice takes effect now and simply does not survive the reload — which beats
    // a control that visibly does nothing.
  }
}

export function readAppearance(): Appearance {
  return read(APPEARANCE_KEY, APPEARANCES, DEFAULT_APPEARANCE);
}

export function readDensity(): Density {
  return read(DENSITY_KEY, DENSITIES, DEFAULT_DENSITY);
}

/** The stored preference, or `null` where the browser gives no signal to follow. */
function darkQuery(): MediaQueryList | null {
  // Guarded rather than assumed: jsdom implements no `matchMedia`, and neither do some
  // embedded webviews. This is used to label a control, so an absent signal degrades to a
  // word instead of taking the panel down.
  return typeof window.matchMedia === 'function' ? window.matchMedia(DARK_QUERY) : null;
}

/**
 * What the chosen appearance resolves to right now.
 *
 * An explicit choice is returned unchanged — that is the whole point of storing it, and the
 * CSS agrees because `tokens.css` excludes `[data-appearance='light']` from its dark media
 * query and gives `[data-appearance='dark']` its own block.
 */
export function effectiveAppearance(appearance: Appearance): EffectiveAppearance {
  if (appearance !== 'system') return appearance;
  return darkQuery()?.matches === true ? 'dark' : 'light';
}

/**
 * Report OS appearance changes while the choice is `system`. Returns an unsubscribe that is
 * always safe to call, including when nothing was subscribed.
 */
export function watchAppearance(
  appearance: Appearance,
  onChange: (effective: EffectiveAppearance) => void,
): () => void {
  if (appearance !== 'system') return () => undefined;

  const query = darkQuery();
  if (query === null) return () => undefined;

  const handler = (event: MediaQueryListEvent): void => {
    onChange(event.matches ? 'dark' : 'light');
  };

  query.addEventListener('change', handler);
  return () => {
    query.removeEventListener('change', handler);
  };
}

/**
 * Write both attributes from storage.
 *
 * Each preference is read independently, so a corrupt appearance cannot cost the user their
 * density — the interface degrades one setting at a time or not at all.
 */
export function applyPreferences(): void {
  const root = document.documentElement;
  root.setAttribute('data-appearance', readAppearance());
  root.setAttribute('data-density', readDensity());
}

export function setAppearance(value: Appearance): void {
  write(APPEARANCE_KEY, value);
  document.documentElement.setAttribute('data-appearance', value);
}

export function setDensity(value: Density): void {
  write(DENSITY_KEY, value);
  document.documentElement.setAttribute('data-density', value);
}
