/**
 * One request per key, however many times the effect runs.
 *
 * ## The bug this generalizes
 *
 * A fresh confirmation link showed *"That link did not work"* while the account it named was
 * being successfully confirmed. Verified three ways on 2026-08-06: the page, the backend log
 * — one 200 and one 400 per confirmation, with `one_time_token_rejected` between them — and
 * the database, where `email_confirmed_at` was set on the account being told to request a new
 * link.
 *
 * The cause is StrictMode's deliberate mount → unmount → remount in development racing two
 * redemptions of a single-use token. It is development-only in effect. It is **not**
 * development-only as a shape: the same one produced 39 failed `/refresh` calls against 156
 * successes, because refresh tokens rotate. Any effect that performs a single-use or
 * rotating-token mutation carries it latent.
 *
 * That is why this exists as a hook rather than as a note. Spec 003 adds screens, screens add
 * effects, and the next one to redeem a token would have rediscovered this from the symptom
 * — which took a page, a server log and a database query to believe the first time.
 *
 * ## Why the ref holds a promise and not a boolean
 *
 * The obvious guard is a ref saying "already ran", and it is wrong. Skipping the second run
 * outright leaves the only live request owned by the first mount, whose cleanup has already
 * set its cancelled flag — so the answer arrives, is discarded, and the page waits on a
 * skeleton forever. That is a worse bug than the one being fixed, because it does not
 * intermittently show the wrong message; it never finishes.
 *
 * So the ref holds the in-flight promise, keyed. The request is created **once per key** and
 * every run attaches its own handlers to the same promise. Whichever mount is alive when it
 * settles is the one that renders the result.
 *
 * ## Why `api.ts`'s `refreshInFlight` is not folded into this
 *
 * It looks like the same thing and is not. `refresh()` clears its in-flight promise in a
 * `finally`, so it deduplicates *concurrent* callers and deliberately allows a later refresh
 * to run again — the access token has to be renewable more than once. This hook never clears
 * the entry: a consumed token must not be redeemed a second time no matter how much later.
 *
 * **Single-flight and once-per-key are different guarantees**, and merging them behind a
 * flag would produce a helper that is a lie in one of its two modes. They stay separate, and
 * this paragraph is here so the next reader does not "unify" them.
 *
 * ## The guard was verified by breaking it
 *
 * `tests/use-once-per-key.test.tsx` was checked by mutation rather than by watching it go
 * green: replacing the keyed promise below with the boolean guard fails two of its eight
 * tests, and both fail by **hanging on `working`** rather than by reporting a wrong value —
 * which is the exact signature of the regression described above. A guard that cannot be
 * shown to fail is worse than none, because it gets trusted.
 */

import { useEffect, useRef, useState } from 'react';

export type OncePerKeyState<T> =
  /** No key yet — nothing has been requested. */
  | { status: 'idle' }
  | { status: 'working' }
  | { status: 'done'; value: T }
  | { status: 'failed'; error: unknown };

/**
 * Runs `request(key)` at most once for each distinct key and reports the outcome.
 *
 * Pass `null` for the key when there is nothing to request — a missing token in the URL —
 * and the state stays `idle` without the request ever being made.
 *
 * `request` is read from a ref rather than listed as a dependency. Callers write it inline
 * (`(token) => confirmEmail(token)`), which is a new function identity on every render; as a
 * dependency it would re-run the effect on every render, and the whole point here is that
 * the effect's *re-runs are the hazard*. The key is the dependency, which is the honest one:
 * a new key is a new request and nothing else is.
 */
export function useOncePerKey<T>(
  key: string | null,
  request: (key: string) => Promise<T>,
): OncePerKeyState<T> {
  const [state, setState] = useState<OncePerKeyState<T>>(() =>
    key === null ? { status: 'idle' } : { status: 'working' },
  );

  const pending = useRef<{ key: string; result: Promise<T> } | null>(null);

  const latestRequest = useRef(request);
  latestRequest.current = request;

  useEffect(() => {
    if (key === null) {
      setState({ status: 'idle' });
      return;
    }

    let cancelled = false;
    setState({ status: 'working' });

    // The one line the whole hook exists for: created once per key, reused by every
    // subsequent run — including StrictMode's second mount.
    if (pending.current?.key !== key) {
      pending.current = { key, result: latestRequest.current(key) };
    }

    pending.current.result
      .then((value) => {
        if (!cancelled) setState({ status: 'done', value });
      })
      .catch((error: unknown) => {
        if (!cancelled) setState({ status: 'failed', error });
      });

    return () => {
      cancelled = true;
    };
  }, [key]);

  return state;
}
