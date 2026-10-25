/**
 * Spec 005 T034 — run a security change behind the five-minute confirmation (FR-003, D7).
 *
 * On a `403 reauthentication_required` the change is paused, `ReauthenticateDialog` asks
 * for the password (and a code, once a factor is active), and the change is retried
 * **once**. A second refusal after a fresh confirmation would mean the server and this page
 * disagree about the window; retrying again would loop, so it is thrown to the caller.
 *
 * Its own file because it is a hook, and a file that exports a component and anything else
 * breaks fast refresh for that file.
 */
import { useCallback, useRef, useState } from 'react';
import type { JSX } from 'react';

import { ReauthenticateDialog } from './Reauthenticate';
import type { FactorSummary } from '../../lib/schemas';
import { problemCode } from '../../services/auth';

/**
 * Run a security change, confirming first when the server asks. Returns `run` and the
 * dialog to render; `run` resolves with the change's result, or `undefined` when the user
 * cancelled the confirmation.
 */
export function useReauthentication(factors: readonly FactorSummary[]): {
  run: <T>(change: () => Promise<T>) => Promise<T | undefined>;
  dialog: JSX.Element | null;
} {
  const [open, setOpen] = useState(false);
  const pending = useRef<{ resolve: (confirmed: boolean) => void } | null>(null);

  const ask = useCallback(
    () =>
      new Promise<boolean>((resolve) => {
        pending.current = { resolve };
        setOpen(true);
      }),
    [],
  );

  const settle = useCallback((confirmed: boolean) => {
    setOpen(false);
    pending.current?.resolve(confirmed);
    pending.current = null;
  }, []);

  const run = useCallback(
    async <T,>(change: () => Promise<T>): Promise<T | undefined> => {
      try {
        return await change();
      } catch (err) {
        if (problemCode(err) !== 'reauthentication_required') throw err;
      }
      if (!(await ask())) return undefined;
      return change();
    },
    [ask],
  );

  const dialog = open ? (
    <ReauthenticateDialog
      factors={factors}
      onConfirmed={() => {
        settle(true);
      }}
      onCancel={() => {
        settle(false);
      }}
    />
  ) : null;

  return { run, dialog };
}
