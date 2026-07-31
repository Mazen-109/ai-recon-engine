/**
 * T097 — the delete confirmation dialog (FR-020).
 *
 * The user must type the project name, not click "OK". Deletion is hard and
 * unrecoverable, and a modal you can dismiss with the same reflex that opened it is
 * acknowledgement rather than intent. Typing the name forces the user to look at *which*
 * project they are deleting — which is the actual failure mode, not "didn't realise
 * delete deletes".
 *
 * The confirm button stays disabled until the typed name matches, so the destructive
 * action is unreachable rather than merely discouraged. The server checks again anyway;
 * this exists so the user is never surprised, not as the enforcement point.
 */

import { useState } from 'react';
import type { FormEvent, JSX } from 'react';

interface ConfirmDeleteProps {
  projectName: string;
  busy?: boolean;
  error?: string | null;
  onConfirm: (typedName: string) => void;
  onCancel: () => void;
}

export function ConfirmDelete({
  projectName,
  busy = false,
  error = null,
  onConfirm,
  onCancel,
}: ConfirmDeleteProps): JSX.Element {
  const [typed, setTyped] = useState('');

  // Trimmed comparison, matching the server. A trailing space picked up by
  // double-click-to-select would otherwise leave the button dead with nothing on screen
  // to explain why.
  const matches = typed.trim() === projectName.trim();

  function submit(event: FormEvent): void {
    event.preventDefault();
    if (matches && !busy) onConfirm(typed.trim());
  }

  return (
    <div role="dialog" aria-modal="true" aria-labelledby="confirm-delete-title">
      <h2 id="confirm-delete-title">Delete this project?</h2>
      <p>
        This permanently deletes <b>{projectName}</b>. It cannot be undone.
      </p>
      <p>
        If you want to hide it but keep it, <b>archive</b> it instead.
      </p>

      <form onSubmit={submit}>
        <label htmlFor="confirm-name">
          Type <b>{projectName}</b> to confirm
        </label>
        <input
          id="confirm-name"
          type="text"
          value={typed}
          onChange={(e) => { setTyped(e.target.value); }}
          autoComplete="off"
          aria-describedby="confirm-delete-hint"
        />
        <p id="confirm-delete-hint">
          {matches ? 'Names match.' : 'The name must match exactly.'}
        </p>

        {error !== null && <p role="alert">{error}</p>}

        <button type="button" onClick={onCancel} disabled={busy}>
          Cancel
        </button>
        <button type="submit" disabled={!matches || busy}>
          {busy ? 'Deleting…' : 'Delete permanently'}
        </button>
      </form>
    </div>
  );
}
