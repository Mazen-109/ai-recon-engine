/**
 * Production dependency audit for CI (Constitution: "A vulnerability scan runs in CI;
 * known-exploitable criticals block the merge").
 *
 * Wraps `npm audit --omit=dev` rather than calling it directly, for one reason: npm
 * has no way to accept a specific advisory. The choices it offers are "fail the build"
 * or "lower --audit-level until it passes", and the second silently stops reporting
 * every *other* vulnerability at that severity. This script keeps the gate at `high`
 * and makes each exception an explicit, dated, reviewable entry instead.
 *
 * Two deliberate scope decisions:
 *
 * `--omit=dev` — dev tooling (eslint, vitest, glob, minimatch) is not shipped to any
 * user. It is not zero risk, but it is a different risk with a different response, and
 * mixing the two produced a permanently red gate that everybody learned to ignore. A
 * red gate nobody reads is worse than a narrower gate people act on.
 *
 * The allowlist is **per advisory, not per package.** Accepting GHSA-x on react-router
 * does not accept the next react-router advisory; that one fails the build until
 * somebody looks at it.
 */

import { execFileSync } from 'node:child_process';

/**
 * Advisories that have been assessed and accepted, with the reasoning that makes them
 * acceptable *for this application*. Anything not listed here fails the build.
 *
 * Adding an entry is a claim that someone read the advisory and checked the code path.
 * `expires` forces that claim to be re-made rather than inherited forever.
 */
const ACCEPTED = [
  {
    id: 'GHSA-qwww-vcr4-c8h2',
    package: 'react-router',
    severity: 'high',
    title: 'RSC Mode CSRF Bypass Allows Action Execution Before 400 Response',
    reason:
      'The advisory is specific to React Server Components mode. This is a pure SPA: ' +
      'it mounts createBrowserRouter in frontend/src/routes.tsx, ships no server ' +
      'runtime, and imports nothing from react-router/rsc. The vulnerable code path ' +
      'is not reachable. The only remediation npm offers is a downgrade to 7.11.0, ' +
      'which reverts the deliberate 6.30.4 -> 7.18.2 migration in b268bf4.',
    reviewed: '2026-08-01',
    // Re-assess at the next dependency bump, or here, whichever comes first. A fixed
    // 7.x release should be taken as soon as one exists.
    expires: '2026-11-01',
  },
];

const acceptedById = new Map(ACCEPTED.map((entry) => [entry.id, entry]));
const BLOCKING = new Set(['high', 'critical']);

function runAudit() {
  try {
    // Windows needs a shell: since Node 20.12 `spawnSync` refuses to launch `npm.cmd`
    // directly (EINVAL). DEP0190 warns that shell mode concatenates rather than
    // escapes arguments — which matters when any argument is user-controlled. Every
    // argument here is a literal constant three lines above, so there is nothing to
    // escape; CI runs on Linux and takes the direct path regardless.
    const onWindows = process.platform === 'win32';
    return execFileSync(onWindows ? 'npm.cmd' : 'npm', ['audit', '--omit=dev', '--json'], {
      encoding: 'utf8',
      shell: onWindows,
    });
  } catch (error) {
    // npm exits non-zero whenever it finds anything, so a non-zero exit is the normal
    // case and the JSON is still on stdout. Only a genuinely empty stdout is a failure
    // to run.
    if (error.stdout) return error.stdout;
    console.error('npm audit could not be run:', error.message);
    process.exit(2);
  }
}

/** Collect `{id, url, title}` for every advisory attached to a vulnerability entry. */
function advisoriesOf(vulnerability) {
  return (vulnerability.via ?? [])
    .filter((via) => typeof via === 'object' && via.url)
    .map((via) => ({
      id: (via.url.match(/GHSA-[a-z0-9-]+/i) ?? [via.url])[0],
      url: via.url,
      title: via.title ?? '(no title)',
      severity: via.severity ?? vulnerability.severity,
    }));
}

const report = JSON.parse(runAudit());
const vulnerabilities = Object.values(report.vulnerabilities ?? {});

const blocking = [];
const accepted = [];
const today = new Date().toISOString().slice(0, 10);

for (const vulnerability of vulnerabilities) {
  if (!BLOCKING.has(vulnerability.severity)) continue;

  const advisories = advisoriesOf(vulnerability);

  // A vulnerability with no direct advisory is transitive: it is only here because
  // something it depends on is affected. That dependency is reported on its own, so
  // judging it there avoids reporting the same finding several times over.
  if (advisories.length === 0) continue;

  for (const advisory of advisories) {
    const exception = acceptedById.get(advisory.id);
    if (!exception) {
      blocking.push({ package: vulnerability.name, ...advisory });
    } else if (exception.expires < today) {
      blocking.push({
        package: vulnerability.name,
        ...advisory,
        note: `accepted on ${exception.reviewed}, but that acceptance expired on ${exception.expires} — re-assess it`,
      });
    } else {
      accepted.push({ package: vulnerability.name, ...advisory, expires: exception.expires });
    }
  }
}

if (accepted.length > 0) {
  console.log('Accepted advisories (documented in scripts/audit-ci.mjs):');
  for (const item of new Map(accepted.map((a) => [a.id, a])).values()) {
    console.log(`  - ${item.id}  ${item.package}  ${item.severity}  expires ${item.expires}`);
    console.log(`      ${item.title}`);
  }
  console.log('');
}

if (blocking.length > 0) {
  console.error('Blocking advisories in production dependencies:');
  for (const item of new Map(blocking.map((a) => [a.id, a])).values()) {
    console.error(`  - ${item.id}  ${item.package}  ${item.severity}`);
    console.error(`      ${item.title}`);
    console.error(`      ${item.url}`);
    if (item.note) console.error(`      ${item.note}`);
  }
  console.error('');
  console.error(
    'Fix the dependency, or add a dated entry to ACCEPTED in this file stating why the\n' +
      'vulnerable code path is not reachable from this application.',
  );
  process.exit(1);
}

console.log(
  `No blocking advisories in production dependencies ` +
    `(${vulnerabilities.length} total entries scanned, dev dependencies omitted).`,
);
