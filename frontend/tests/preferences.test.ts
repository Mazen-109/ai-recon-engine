/**
 * T036 — appearance and density preferences (FR-017, FR-018, data-model.md §5, R3, R10).
 *
 * Written before `services/preferences.ts` exists, because this is the only new *logic* in
 * Spec 002 — everything else in the feature is presentation over markup the suite already
 * queries. A module that reads user-writable storage and decides what the whole interface
 * looks like is exactly the kind that should be specified by its tests first.
 *
 * ## Why `localStorage` is treated as hostile input
 *
 * It is writable by anything on the origin, including the user with devtools open and any
 * script that ever ran there. `recon.appearance = "neon"` must produce the default, not an
 * exception thrown during the pre-paint script — which would leave the page unstyled and
 * the app unmounted. Every read is validated against the known states rather than trusted
 * because the app wrote it.
 *
 * ## What is deliberately not asserted here
 *
 * That dark tokens *apply*. jsdom implements neither layout nor the cascade, so an
 * assertion about the rendered colour would measure nothing — the same reasoning
 * `primitives.test.tsx` and `frames.test.tsx` state. What this file asserts is the
 * mechanism JavaScript owns: which attribute lands on the root, and which of the two
 * appearances wins when the OS and the user disagree. The colours themselves are measured
 * in `contrast.test.ts`.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  APPEARANCE_KEY,
  DENSITY_KEY,
  applyPreferences,
  effectiveAppearance,
  readAppearance,
  readDensity,
  setAppearance,
  setDensity,
  watchAppearance,
} from '../src/services/preferences';

/**
 * jsdom implements no `matchMedia` at all, so every test that cares about the OS signal
 * installs one. Returning a real listener registry rather than a bare `vi.fn()` lets the
 * subscription tests assert *that a listener was attached* and then fire it.
 */
function stubMatchMedia(prefersDark: boolean) {
  const listeners = new Set<(event: { matches: boolean }) => void>();
  const addEventListener = vi.fn((_type: string, listener: (event: { matches: boolean }) => void) => {
    listeners.add(listener);
  });
  const removeEventListener = vi.fn(
    (_type: string, listener: (event: { matches: boolean }) => void) => {
      listeners.delete(listener);
    },
  );

  const query = {
    matches: prefersDark,
    media: '(prefers-color-scheme: dark)',
    addEventListener,
    removeEventListener,
  };

  const matchMedia = vi.fn(() => query);
  Object.defineProperty(window, 'matchMedia', {
    configurable: true,
    writable: true,
    value: matchMedia,
  });

  return {
    matchMedia,
    addEventListener,
    removeEventListener,
    /** Fire an OS appearance change at every attached listener. */
    emit: (matches: boolean) => {
      query.matches = matches;
      for (const listener of listeners) listener({ matches });
    },
  };
}

beforeEach(() => {
  window.localStorage.clear();
  document.documentElement.removeAttribute('data-appearance');
  document.documentElement.removeAttribute('data-density');
});

afterEach(() => {
  vi.restoreAllMocks();
  Reflect.deleteProperty(window, 'matchMedia');
});

/* ------------------------------------------------------------------ *
 * Defaults and round-trip
 * ------------------------------------------------------------------ */

describe('defaults', () => {
  it('starts at system appearance and comfortable density', () => {
    // `system` is a real third state, not the absence of a choice: a user who has never
    // chosen and a user who explicitly wants to follow their OS behave differently the
    // moment the OS setting changes (R3).
    expect(readAppearance()).toBe('system');
    expect(readDensity()).toBe('comfortable');
  });

  it('applies both defaults to the root element', () => {
    applyPreferences();

    expect(document.documentElement.getAttribute('data-appearance')).toBe('system');
    expect(document.documentElement.getAttribute('data-density')).toBe('comfortable');
  });
});

describe('round-trip through localStorage', () => {
  it.each(['light', 'dark', 'system'] as const)('persists and reads back appearance %s', (value) => {
    setAppearance(value);

    expect(window.localStorage.getItem(APPEARANCE_KEY)).toBe(value);
    expect(readAppearance()).toBe(value);
    expect(document.documentElement.getAttribute('data-appearance')).toBe(value);
  });

  it.each(['comfortable', 'compact'] as const)('persists and reads back density %s', (value) => {
    setDensity(value);

    expect(window.localStorage.getItem(DENSITY_KEY)).toBe(value);
    expect(readDensity()).toBe(value);
    expect(document.documentElement.getAttribute('data-density')).toBe(value);
  });

  it('survives a reload — a stored value is applied without being set again', () => {
    window.localStorage.setItem(APPEARANCE_KEY, 'dark');
    window.localStorage.setItem(DENSITY_KEY, 'compact');

    applyPreferences();

    expect(document.documentElement.getAttribute('data-appearance')).toBe('dark');
    expect(document.documentElement.getAttribute('data-density')).toBe('compact');
  });
});

/* ------------------------------------------------------------------ *
 * Storage is a trust boundary
 * ------------------------------------------------------------------ */

describe('corrupt stored values', () => {
  it.each(['neon', '', 'DARK', '{"appearance":"dark"}', 'null'])(
    'falls back to the appearance default for %j without throwing',
    (stored) => {
      window.localStorage.setItem(APPEARANCE_KEY, stored);

      expect(() => readAppearance()).not.toThrow();
      expect(readAppearance()).toBe('system');
    },
  );

  it.each(['cozy', '', 'COMPACT', '[]'])(
    'falls back to the density default for %j without throwing',
    (stored) => {
      window.localStorage.setItem(DENSITY_KEY, stored);

      expect(() => readDensity()).not.toThrow();
      expect(readDensity()).toBe('comfortable');
    },
  );

  it('rejects system as a density, because density has no system state', () => {
    // There is no OS-level density signal to follow, and deriving one from viewport width
    // would silently override a choice the user made — the exact failure `system` exists to
    // prevent for appearance (R10). So the word is simply not a density.
    window.localStorage.setItem(DENSITY_KEY, 'system');

    expect(readDensity()).toBe('comfortable');
  });

  it('does not let one corrupt key prevent the other from applying', () => {
    // The failure this guards is a blank or half-styled interface: a single bad value
    // taking the whole preference layer down with it.
    window.localStorage.setItem(APPEARANCE_KEY, 'garbage');
    window.localStorage.setItem(DENSITY_KEY, 'compact');

    applyPreferences();

    expect(document.documentElement.getAttribute('data-appearance')).toBe('system');
    expect(document.documentElement.getAttribute('data-density')).toBe('compact');
  });

  it('does not let one corrupt key prevent the other, in the other direction too', () => {
    window.localStorage.setItem(APPEARANCE_KEY, 'dark');
    window.localStorage.setItem(DENSITY_KEY, 'enormous');

    applyPreferences();

    expect(document.documentElement.getAttribute('data-appearance')).toBe('dark');
    expect(document.documentElement.getAttribute('data-density')).toBe('comfortable');
  });
});

/* ------------------------------------------------------------------ *
 * The user and the OS disagreeing
 * ------------------------------------------------------------------ */

describe('an explicit choice beats the OS preference', () => {
  it('keeps light on a machine set to dark', () => {
    stubMatchMedia(true);
    setAppearance('light');

    expect(effectiveAppearance('light')).toBe('light');
    // The attribute is the mechanism: `tokens.css` excludes `[data-appearance='light']`
    // from its `prefers-color-scheme: dark` block, so this value is what makes the CSS
    // agree with the answer above.
    expect(document.documentElement.getAttribute('data-appearance')).toBe('light');
  });

  it('keeps dark on a machine set to light', () => {
    // Getting only one direction right is the common bug, so both are asserted.
    stubMatchMedia(false);
    setAppearance('dark');

    expect(effectiveAppearance('dark')).toBe('dark');
    expect(document.documentElement.getAttribute('data-appearance')).toBe('dark');
  });

  it.each([
    [true, 'dark'],
    [false, 'light'],
  ] as const)('follows the OS when the choice is system (prefers dark: %s)', (prefersDark, expected) => {
    stubMatchMedia(prefersDark);

    expect(effectiveAppearance('system')).toBe(expected);
  });

  it('answers light rather than throwing where matchMedia does not exist', () => {
    // jsdom has no `matchMedia`, and neither do some embedded webviews. The resolved
    // appearance is used to *label* the system control, so a missing signal must degrade
    // to a word rather than take the panel down.
    expect(() => effectiveAppearance('system')).not.toThrow();
    expect(effectiveAppearance('system')).toBe('light');
  });
});

/* ------------------------------------------------------------------ *
 * Subscription
 * ------------------------------------------------------------------ */

describe('following the OS live', () => {
  it('subscribes to appearance changes in system mode', () => {
    const media = stubMatchMedia(false);
    const onChange = vi.fn();

    watchAppearance('system', onChange);

    expect(media.addEventListener).toHaveBeenCalledTimes(1);

    media.emit(true);
    expect(onChange).toHaveBeenCalledWith('dark');

    media.emit(false);
    expect(onChange).toHaveBeenLastCalledWith('light');
  });

  it.each(['light', 'dark'] as const)('does not subscribe when the choice is %s', (appearance) => {
    // An explicit choice cannot change without the user changing it, so a listener here
    // would be a subscription that can only ever fire wrongly.
    const media = stubMatchMedia(false);

    watchAppearance(appearance, vi.fn());

    expect(media.addEventListener).not.toHaveBeenCalled();
  });

  it('removes its listener when unsubscribed', () => {
    const media = stubMatchMedia(false);
    const onChange = vi.fn();

    const unsubscribe = watchAppearance('system', onChange);
    unsubscribe();

    expect(media.removeEventListener).toHaveBeenCalledTimes(1);
    media.emit(true);
    expect(onChange).not.toHaveBeenCalled();
  });

  it('returns a safe unsubscribe for an explicit appearance', () => {
    stubMatchMedia(false);

    expect(() => {
      watchAppearance('dark', vi.fn())();
    }).not.toThrow();
  });

  it('does not throw where matchMedia does not exist', () => {
    expect(() => {
      watchAppearance('system', vi.fn())();
    }).not.toThrow();
  });
});

/* ------------------------------------------------------------------ *
 * Storage being unavailable
 * ------------------------------------------------------------------ */

describe('when localStorage is unavailable', () => {
  it('reads defaults and still applies them', () => {
    // Blocked by a privacy setting, or a Safari private window historically. Losing the
    // preference is acceptable; failing to render is not.
    vi.spyOn(window.localStorage, 'getItem').mockImplementation(() => {
      throw new Error('access denied');
    });

    expect(readAppearance()).toBe('system');
    expect(readDensity()).toBe('comfortable');
    expect(() => { applyPreferences(); }).not.toThrow();
    expect(document.documentElement.getAttribute('data-density')).toBe('comfortable');
  });

  it('still applies a choice that could not be persisted', () => {
    // The user pressed the control. The interface must change even if the choice will not
    // survive the reload — the alternative is a control that visibly does nothing.
    vi.spyOn(window.localStorage, 'setItem').mockImplementation(() => {
      throw new Error('quota exceeded');
    });

    expect(() => { setDensity('compact'); }).not.toThrow();
    expect(document.documentElement.getAttribute('data-density')).toBe('compact');
  });
});
