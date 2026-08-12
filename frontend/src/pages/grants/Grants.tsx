/**
 * T091 — the authorizations screen (US4).
 *
 * ## A top-level route, not a panel under a project
 *
 * Grants are organization-scoped, because one bug bounty program's scope routinely covers
 * targets in several projects. Nesting this under `/projects/:id` would suggest otherwise
 * and lead a user to record the same engagement once per project — four copies of one
 * authorization, and no way to revoke it once.
 *
 * ## Recording a grant does not make anything scannable, and the screen says so twice
 *
 * Once in the form's success notice and once in the empty state. FR-046's whole point is
 * that a claim is never a basis, and the grant's counterpart of that trap is a user who
 * records the program, sees it listed as "live", and expects their targets to have become
 * eligible. The attachment is the missing step and it happens on the target.
 */

import { useState } from 'react';
import type { JSX } from 'react';

import styles from '../workspace.module.css';
import { GrantDetailPanel } from './GrantDetail';
import { GrantList } from './GrantList';
import { RecordGrant } from './RecordGrant';

export function GrantsPage(): JSX.Element {
  const [changed, setChanged] = useState(0);
  const [openGrantId, setOpenGrantId] = useState<string | null>(null);

  return (
    <div className={styles.page}>
      <div className={styles.pageHead}>
        <h1 className={styles.title}>Authorizations</h1>
        <p className={styles.lede}>
          The second way a target becomes scannable. An ownership proof says an asset is
          yours; an authorization grant says somebody else has given you the right to test
          theirs, and records what they gave you, for how long, and where that is written
          down.
        </p>
      </div>

      <RecordGrant
        onRecorded={() => {
          setChanged((count) => count + 1);
        }}
      />

      {openGrantId !== null ? (
        <GrantDetailPanel
          key={`${openGrantId}:${String(changed)}`}
          grantId={openGrantId}
          onClose={() => {
            setOpenGrantId(null);
          }}
          onRevoked={() => {
            setChanged((count) => count + 1);
          }}
        />
      ) : null}

      <GrantList
        refreshToken={changed}
        onOpen={(grant) => {
          setOpenGrantId(grant.id);
        }}
      />
    </div>
  );
}
