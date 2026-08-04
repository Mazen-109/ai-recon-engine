/**
 * T010 — the direction checks (research.md R12).
 *
 * ## Why this script exists
 *
 * The first execution of Spec 002 violated **no requirement** and still produced the
 * wrong result. Every acceptance criterion it had was satisfiable by construction, so it
 * was satisfied by construction, and the phase closed green on an interface the product
 * owner described as unfinished.
 *
 * The lesson encoded here is that "calm and precise" is unfalsifiable and "no rounded
 * cards" is not. Each rule below is a non-negotiable from `design/design-brief.md` §3 that
 * someone could otherwise satisfy in prose while doing the opposite in CSS. They are cheap,
 * they run beside eslint, and a deliberate exception is a visible edit to *this file*
 * rather than a quiet edit to a stylesheet.
 *
 * ## The 2026-08-04 amendment
 *
 * Two rules changed shape when the direction did. `no-corner-rounding` and `no-elevation`
 * forbade `border-radius` and `box-shadow` outright, because the specimen direction had
 * neither. That direction was replaced (`design-brief.md` §3, amended) and depth came back —
 * at which point the old rules made the restored `--radius-*` and `--shadow-*` tokens
 * unreachable: declaring them passed, using them failed. A token no stylesheet may consume
 * is not a design decision, it is a dead entry in a contract.
 *
 * They are now scale rules rather than bans. Rounding and elevation must come *from the
 * tokens*, which is the property that was actually load-bearing: the thing that made the
 * old interface read as the category default was arbitrary values chosen per component,
 * and the two palettes cast shadow differently, so a hand-written one is wrong in one
 * appearance by construction. This is the exception the header describes — visible, in
 * this file, with its reasoning attached.
 *
 * ## What it explicitly does not claim
 *
 * That a green run means the design is good. It prevents one specific, observed regression
 * — the direction reverting to the category default. Quality is what the `/_styleguide`
 * review gate and the SC-001 five-user review are for, and treating this exit code as
 * approval would repeat the original mistake wearing a new coat.
 */

import { readFileSync, readdirSync, statSync } from 'node:fs';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const FRONTEND = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const ROOT = join(FRONTEND, 'src');

/**
 * The one file allowed to contain a literal colour. Everything else references a token —
 * that is what makes an appearance change a one-file edit instead of a repo-wide
 * find-and-replace, and what makes light/dark divergence detectable at all.
 */
const TOKEN_LAYER = join('src', 'styles', 'tokens.css');

/** Comment bodies are blanked, not removed, so reported line numbers stay true. */
function blank(text) {
  return text.replace(/[^\n]/g, ' ');
}

function stripComments(css) {
  return css.replace(/\/\*[\s\S]*?\*\//g, blank);
}

/** Strings are blanked for rules about *properties*; the motif rules read them instead. */
function stripStrings(css) {
  return css.replace(/"[^"\n]*"|'[^'\n]*'/g, blank);
}

const RULES = [
  {
    id: 'radius-from-the-scale',
    source: 'code',
    // Four permitted values, and `--radius-full` is still the pill. A literal is how a
    // system acquires 4px here and 6px there, which reads as carelessness long before
    // anyone can name which corner is wrong.
    match: (line) =>
      /border-radius\s*:/.test(line) && !/var\(--radius-(?:sm|md|lg|full)\)/.test(line),
    why: 'Rounding comes from `var(--radius-sm|-md|-lg|-full)`, never from a literal.',
  },
  {
    id: 'elevation-from-the-scale',
    source: 'code',
    // `text-shadow` stays banned outright rather than being tokenised: CRT glow is a
    // text-shadow, and it is a terminal motif `PRODUCT.md` binds us against.
    match: (line) =>
      /text-shadow\s*:/.test(line) ||
      (/box-shadow\s*:/.test(line) && !/var\(--shadow-(?:sm|md|lg)\)/.test(line)),
    why: 'Elevation comes from `var(--shadow-sm|-md|-lg)`. `text-shadow` is banned outright — CRT glow.',
  },
  {
    id: 'no-gradient',
    source: 'code',
    match: (line) => /gradient\s*\(/.test(line),
    why: 'Surfaces are one flat value each. Depth is a step in the ladder, never a blend.',
  },
  {
    id: 'no-glass',
    source: 'code',
    match: (line) => /backdrop-filter\s*:/.test(line) || /filter\s*:[^;]*\bblur\s*\(/.test(line),
    why: 'No glassmorphism, no blurred surfaces.',
  },
  {
    id: 'no-literal-colour',
    source: 'code',
    skipIn: TOKEN_LAYER,
    match: (line) =>
      /#[0-9a-fA-F]{3,8}\b/.test(line) ||
      /\b(rgba?|hsla?|hwb|oklch|oklab|lab|lch)\s*\(/.test(line),
    why: `Colour lives in ${TOKEN_LAYER.split(sep).join('/')} and nowhere else.`,
  },
  {
    id: 'no-terminal-motif',
    source: 'code',
    // A terminal is a scrolling log with a prompt, a blinking block cursor, phosphor
    // green on black, and ASCII rules. This is a laboratory instrument panel. The
    // distinction is a binding brand commitment in PRODUCT.md, so it is a check.
    match: (line) => /\bblink\b/.test(line) || /\bsteps\s*\(/.test(line),
    why: 'No blinking cursor and no typewriter/`steps()` reveal.',
  },
  {
    id: 'no-terminal-glyph',
    source: 'text',
    // Reads string literals on purpose — these arrive through `content:`.
    match: (line) =>
      /content\s*:\s*(['"])[^'"\n]*[$>~❯➜▸▮█▌][^'"\n]*\1/.test(line) ||
      /content\s*:\s*(['"])[^'"\n]*[─│┌┐└┘├┤┬┴┼═║╔╗╚╝][^'"\n]*\1/.test(line),
    why: 'No prompt characters as decoration and no ASCII box drawing.',
  },
];

function cssFilesUnder(directory) {
  const found = [];
  for (const entry of readdirSync(directory)) {
    const full = join(directory, entry);
    if (statSync(full).isDirectory()) found.push(...cssFilesUnder(full));
    else if (entry.endsWith('.css')) found.push(full);
  }
  return found;
}

const files = cssFilesUnder(ROOT).sort();

// A walk that finds nothing would report a clean run over an empty set — the same
// vacuously-green failure the backend's metrics-emission guard was written to close.
// `tokens.css` and `global.css` always exist, so fewer than two is a broken scan.
if (files.length < 2) {
  console.error(
    `check-direction: found ${String(files.length)} stylesheet(s) under ${relative(FRONTEND, ROOT)}. ` +
      'Expected at least the token layer and the global sheet — the scan is broken, not the code.',
  );
  process.exit(1);
}

const violations = [];

for (const file of files) {
  const shortPath = relative(FRONTEND, file);
  const raw = readFileSync(file, 'utf8');
  const withoutComments = stripComments(raw);
  const sources = {
    text: withoutComments.split('\n'),
    code: stripStrings(withoutComments).split('\n'),
  };

  for (const rule of RULES) {
    if (rule.skipIn !== undefined && shortPath === rule.skipIn) continue;

    sources[rule.source].forEach((line, index) => {
      if (!rule.match(line)) return;
      violations.push({
        file: shortPath.split(sep).join('/'),
        line: index + 1,
        rule,
        text: line.trim(),
      });
    });
  }
}

if (violations.length > 0) {
  console.error(
    `\ncheck-direction: ${String(violations.length)} violation(s) of design/design-brief.md §3.\n`,
  );
  for (const { file, line, rule, text } of violations) {
    console.error(`  ${file}:${String(line)}  [${rule.id}]`);
    console.error(`    ${text}`);
    console.error(`    ${rule.why}\n`);
  }
  console.error(
    'If one of these is genuinely right, change the rule in frontend/scripts/check-direction.mjs\n' +
      'and say why there. An exception belongs in the check, not hidden in a stylesheet.\n',
  );
  process.exit(1);
}

console.log(
  `check-direction: ${String(files.length)} stylesheet(s) clean against ${String(RULES.length)} rules.`,
);
