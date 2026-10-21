/**
 * Spec 004 T058 — every scan reason and every eligibility reason has a sentence.
 *
 * Checked against the sources of truth, not against the frontend's own lists: the scan
 * contract's `ScanReason` enum and the backend's `Reason` enum in `eligibility.py`. A reason
 * either side adds later fails here until it has words.
 */

import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import {
  describeEligibilityReason,
  eligibilityReasons,
  eligibilitySentences,
  scanReasonSentences,
  scanReasons,
} from '../src/lib/scanReasons';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(HERE, '../..');

/**
 * A file's text with Windows line endings normalised. The regexes below match `\n`, and a
 * checkout with `core.autocrlf=true` gives these files CRLF, so on Windows both readers
 * returned nothing and this suite failed while CI's Linux checkout passed (2026-10-21).
 */
function source(path: string): string {
  return readFileSync(resolve(ROOT, path), 'utf8').replace(/\r\n/g, '\n');
}

function contractScanReasons(): string[] {
  const text = source('specs/004-scan-engine/contracts/openapi.yaml');
  const block = /ScanReason:\n\s+type: string\n\s+enum:\n((?:\s+- \w+\n)+)/.exec(text)?.[1] ?? '';
  return [...block.matchAll(/- (\w+)/g)].map((m) => m[1] ?? '');
}

function backendEligibilityReasons(): string[] {
  const text = source('backend/src/services/targets/eligibility.py');
  const body = /class Reason\(StrEnum\):([\s\S]*?)\nclass /.exec(text)?.[1] ?? '';
  return [...body.matchAll(/^\s+[A-Z_]+ = "(\w+)"/gm)].map((m) => m[1] ?? '');
}

describe('scan reason sentences', () => {
  it('reads both sources (guards the two regexes)', () => {
    expect(contractScanReasons().length).toBeGreaterThanOrEqual(11);
    expect(backendEligibilityReasons().length).toBeGreaterThanOrEqual(14);
  });

  it('lists exactly the contract’s scan reasons, each with a sentence', () => {
    expect([...scanReasons].sort()).toEqual(contractScanReasons().sort());
    for (const reason of contractScanReasons()) {
      expect(scanReasonSentences[reason], reason).toMatch(/\w{3,}/);
    }
  });

  it('lists exactly the backend’s eligibility reasons, each with a sentence', () => {
    expect([...eligibilityReasons].sort()).toEqual(backendEligibilityReasons().sort());
    for (const reason of backendEligibilityReasons()) {
      expect(eligibilitySentences[reason], reason).toMatch(/\w{3,}/);
    }
  });

  it('never shows a raw code, even for a reason this build has not heard of', () => {
    expect(describeEligibilityReason('a_reason_from_the_future')).not.toContain('_');
  });
});
