/**
 * Spec 006 T032 — the per-scan Burp proxy bridge control (US3).
 *
 * An operator routes a web scan's proxy-aware traffic through their own Burp upstream, set
 * for this one scan. The endpoint is operator infrastructure, not a scan target, so it is
 * not denylist-checked — but a malformed proxy URL is refused at configuration time with a
 * `422 bridge_endpoint_invalid` rather than discovered as a tool failure mid-scan, and this
 * control surfaces that refusal in place.
 *
 * `enabled: false` is an explicit off that overrides the tenant default, not a removal, so
 * the toggle is a first-class part of the form rather than a delete.
 */

import { useState } from 'react';
import type { JSX } from 'react';

import { Button } from '../../components/Button';
import { Choice } from '../../components/Choice';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
import { ApiError } from '../../services/api';
import { setScanBridge } from '../../services/observations';
import styles from '../workspace.module.css';

export interface BridgeToggleProps {
  scanId: string;
}

export function BridgeToggle({ scanId }: BridgeToggleProps): JSX.Element {
  const [endpoint, setEndpoint] = useState('');
  const [enabled, setEnabled] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  async function save(): Promise<void> {
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      await setScanBridge(scanId, { upstream_endpoint: endpoint, enabled });
      setSaved(true);
    } catch (caught) {
      setError(
        caught instanceof ApiError && caught.problem.rule === 'bridge_endpoint_invalid'
          ? 'That is not a well-formed proxy URL. Use an http:// or https:// address with a host.'
          : 'The bridge could not be saved. Please try again.',
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      className={styles.stack}
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <Field
        id={`bridge-endpoint-${scanId}`}
        label="Burp upstream endpoint"
        hint="An http:// or https:// proxy address, e.g. http://127.0.0.1:8080."
        value={endpoint}
        onChange={(event) => {
          setEndpoint(event.target.value);
          setSaved(false);
        }}
        placeholder="http://127.0.0.1:8080"
      />
      <Choice
        id={`bridge-enabled-${scanId}`}
        type="checkbox"
        label="Route this scan’s traffic through the bridge"
        checked={enabled}
        onChange={(event) => {
          setEnabled(event.target.checked);
          setSaved(false);
        }}
      />
      <div className={styles.actions}>
        <Button type="submit" variant="primary" loading={busy} disabled={endpoint.trim() === ''}>
          Save bridge
        </Button>
      </div>
      {error !== null && (
        <Notice tone="error" alert>
          {error}
        </Notice>
      )}
      {saved && error === null && (
        <Notice tone="success" status>
          {enabled
            ? 'Bridge saved. This scan will route through the upstream.'
            : 'Bridge saved and turned off for this scan.'}
        </Notice>
      )}
    </form>
  );
}
