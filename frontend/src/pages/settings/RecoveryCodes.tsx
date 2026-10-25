/**
 * Spec 005 T034 — recovery codes, shown exactly once (FR-004, component-states.md).
 *
 * The server returns these codes once and keeps only their digests, so this screen is the
 * only time anyone can read them. It is a modal `Dialog` for that reason: the page behind
 * is inert, so in-app navigation cannot leave it, and Escape does nothing until the user
 * has said they saved the codes. Closing the browser tab is warned about with
 * `beforeunload`. (The router is a `BrowserRouter`, where `useBlocker` is unavailable; the
 * modal is what does the blocking instead.)
 *
 * The codes are held in this component's props only. Nothing writes them to storage, and
 * nothing fetches them again.
 */
import { useEffect, useState } from 'react';
import type { JSX } from 'react';

import { Button } from '../../components/Button';
import { Choice } from '../../components/Choice';
import { Dialog } from '../../components/Dialog';
import { Notice } from '../../components/Notice';
import styles from '../workspace.module.css';

interface RecoveryCodesProps {
  codes: readonly string[];
  onDone: () => void;
}

export function RecoveryCodes({ codes, onDone }: RecoveryCodesProps): JSX.Element {
  const [saved, setSaved] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (saved) return undefined;
    const warn = (event: BeforeUnloadEvent): void => {
      event.preventDefault();
    };
    window.addEventListener('beforeunload', warn);
    return () => {
      window.removeEventListener('beforeunload', warn);
    };
  }, [saved]);

  const text = `AI Recon Engine recovery codes\n\n${codes.join('\n')}\n\nEach code works once.\n`;

  function download(): void {
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'ai-recon-engine-recovery-codes.txt';
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <Dialog
      titleId="recovery-codes-title"
      title="Save your recovery codes"
      onCancel={() => {
        // Escape is a reflex, and these codes cannot be shown again: only the
        // acknowledgement below closes this.
        if (saved) onDone();
      }}
    >
      <div className={styles.stack}>
        <p className={styles.prose}>
          If you lose your second factor, each of these codes signs you in once. They will not be
          shown again. Without them, getting back into your account takes 7 days.
        </p>
        <ol className={styles.codeList} aria-label="Recovery codes">
          {codes.map((code) => (
            <li key={code} className={styles.technical}>
              {code}
            </li>
          ))}
        </ol>
        <div className={styles.actions}>
          <Button
            type="button"
            onClick={() => {
              void navigator.clipboard.writeText(text).then(() => {
                setCopied(true);
              });
            }}
          >
            Copy
          </Button>
          <Button type="button" onClick={download}>
            Download
          </Button>
        </div>
        {copied && (
          <Notice tone="success" status>
            Copied.
          </Notice>
        )}
        <Choice
          id="recovery-codes-saved"
          type="checkbox"
          label="I've saved these codes somewhere safe"
          checked={saved}
          onChange={(e) => {
            setSaved(e.target.checked);
          }}
        />
        <div className={styles.actions}>
          <Button type="button" variant="primary" disabled={!saved} onClick={onDone}>
            Done
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
