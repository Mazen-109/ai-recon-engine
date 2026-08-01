/**
 * The product identity mark.
 *
 * Typographic, not an illustration. spec.md rules out purchasing a logo, and FR-002 rules
 * out the visual vocabulary a generated one would almost certainly reach for — sparkles,
 * robots, neon glyphs, terminal prompts. A wordmark set in the product's own type sidesteps
 * both and is the honest thing to ship at this stage: it says the name clearly and claims
 * nothing it has not earned.
 *
 * The accent square is a mineral block, not a badge or a shield. Security products reach
 * for shields reflexively, and a shield promises protection this product does not yet
 * provide — it maps an attack surface, it does not defend one.
 */

import type { JSX } from 'react';

import styles from './Wordmark.module.css';

// `| undefined` is explicit because `exactOptionalPropertyTypes` is on and a CSS Module
// lookup is `string | undefined` — omitting it makes every caller cast.
export function Wordmark({ className }: { className?: string | undefined }): JSX.Element {
  return (
    <span className={[styles.wordmark, className].filter(Boolean).join(' ')}>
      <span className={styles.mark} aria-hidden="true" />
      <span className={styles.name}>
        Recon<span className={styles.nameAccent}>Engine</span>
      </span>
    </span>
  );
}
