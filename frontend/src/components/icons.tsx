/**
 * T014/T015 — the glyph set.
 *
 * `design/design-brief.md` §3: thin-line geometric marks in the same grammar as the rest
 * of the direction. No filled icon set, no rounded friendly glyphs, no emoji. They are
 * drawn here rather than installed because the direction is specific enough that no
 * off-the-shelf set matches it, and because the zero-new-dependency constraint is binding.
 *
 * ## Why they live in one module
 *
 * Three primitives need them — a status carries a glyph (R7), a notice carries a glyph,
 * and a field error carries a glyph — and FR-005 requires the *shape* to be the thing that
 * distinguishes one state from another. Shapes that must stay distinguishable from each
 * other belong in one file where that is checkable by looking.
 *
 * ## Why every glyph is `aria-hidden`
 *
 * The glyph is reinforcement, never the message. Every caller renders a text label beside
 * it, so announcing the icon as well would read the same state twice. A glyph that carried
 * meaning alone would fail the same requirement colour-alone fails.
 *
 * Sized in `em` so a glyph tracks the type it sits beside, including through the density
 * axis — no icon size prop, and nothing to keep in sync.
 */

import type { JSX, ReactNode } from 'react';

function Glyph({ children }: { children: ReactNode }): JSX.Element {
  return (
    <svg
      viewBox="0 0 16 16"
      width="1em"
      height="1em"
      fill="none"
      stroke="currentColor"
      /* Square caps and mitred joins: the direction's marks are drafted, not friendly. */
      strokeWidth="1.25"
      strokeLinecap="square"
      strokeLinejoin="miter"
      aria-hidden="true"
      focusable="false"
    >
      {children}
    </svg>
  );
}

/** Verified — confirmed, healthy, ownership proven. */
export function IconCheck(): JSX.Element {
  return (
    <Glyph>
      <path d="M2.5 8.4 6.2 12.1 13.5 4" />
    </Glyph>
  );
}

/** Pending — in progress, awaiting verification. */
export function IconClock(): JSX.Element {
  return (
    <Glyph>
      <circle cx="8" cy="8" r="5.75" />
      <path d="M8 4.3V8.2l2.6 1.9" />
    </Glyph>
  );
}

/** Warning — needs attention, has not failed. */
export function IconTriangle(): JSX.Element {
  return (
    <Glyph>
      <path d="M8 1.9 15 14.1H1Z" />
      <path d="M8 6.2v3.1" />
      <path d="M8 11.1v.7" />
    </Glyph>
  );
}

/** Danger — failed, expired, revoked, critical. Also the field-error mark. */
export function IconOctagon(): JSX.Element {
  return (
    <Glyph>
      <path d="M5.4 1.4h5.2l3.9 3.9v5.4l-3.9 3.9H5.4l-3.9-3.9V5.3Z" />
      <path d="M8 4.6v4.1" />
      <path d="M8 10.5v.7" />
    </Glyph>
  );
}

/** Neutral — informational, archived, inactive. */
export function IconDot(): JSX.Element {
  return (
    <Glyph>
      <circle cx="8" cy="8" r="2.6" fill="currentColor" stroke="none" />
    </Glyph>
  );
}

/**
 * Unavailable — the capability does not exist yet.
 *
 * Deliberately not a severity shape. A dashed boundary around a hatched, uninstrumented
 * field reads as "nothing was measured here", which is the one thing this mark has to say
 * and the one thing an empty result must never be confused with (FR-011).
 */
export function IconHatch(): JSX.Element {
  return (
    <Glyph>
      <path d="M2.2 2.2h11.6v11.6H2.2Z" strokeDasharray="2 2" />
      <path d="M2.2 8 8 2.2M2.2 13.8 13.8 2.2M8 13.8 13.8 8" strokeWidth="0.9" />
    </Glyph>
  );
}

/**
 * Spec 004 — work in progress (a Running or Cancelling scan). A three-quarter arc; the
 * caller decides whether it turns, and it holds still under `prefers-reduced-motion`.
 */
export function IconSpinner(): JSX.Element {
  return (
    <Glyph>
      <path d="M8 2.25A5.75 5.75 0 1 1 2.25 8" />
    </Glyph>
  );
}

/** Spec 004 — Failed: it broke. A cross, so it never reads as Blocked's shield. */
export function IconCross(): JSX.Element {
  return (
    <Glyph>
      <path d="M3.5 3.5 12.5 12.5M12.5 3.5 3.5 12.5" />
    </Glyph>
  );
}

/** Spec 004 — Blocked: policy stopped this. */
export function IconShield(): JSX.Element {
  return (
    <Glyph>
      <path d="M8 1.6 13.6 3.6v4.1c0 3.3-2.4 5.6-5.6 6.7-3.2-1.1-5.6-3.4-5.6-6.7V3.6Z" />
      <path d="M5.6 8h4.8" />
    </Glyph>
  );
}

/** Spec 004 — Cancelled: stopped on request. A slashed circle. */
export function IconSlash(): JSX.Element {
  return (
    <Glyph>
      <circle cx="8" cy="8" r="5.75" />
      <path d="M3.9 12.1 12.1 3.9" />
    </Glyph>
  );
}

/** Info — a statement, not a state. */
export function IconInfo(): JSX.Element {
  return (
    <Glyph>
      <circle cx="8" cy="8" r="5.75" />
      <path d="M8 7.3v4" />
      <path d="M8 4.4v.8" />
    </Glyph>
  );
}

/** Search — the filter control's own mark. */
export function IconSearch(): JSX.Element {
  return (
    <Glyph>
      <circle cx="6.9" cy="6.9" r="4.6" />
      <path d="m10.6 10.6 3.4 3.4" />
    </Glyph>
  );
}

/**
 * Menu — the account menu's disclosure.
 *
 * Three rules at even intervals, drawn to the same 16-unit box and the same 1.25 stroke as
 * every other glyph here, so the masthead's one icon-only control is not a foreign object
 * borrowed from an icon font. Equal length and equal spacing on purpose: the tapering
 * three-line mark reads as decoration, and this direction's marks are drafted.
 */
export function IconMenu(): JSX.Element {
  return (
    <Glyph>
      <path d="M2.5 4h11" />
      <path d="M2.5 8h11" />
      <path d="M2.5 12h11" />
    </Glyph>
  );
}

/**
 * The three sort marks — T046, for `Table`'s column control.
 *
 * They are one family and are drawn together because the requirement is that they be
 * distinguishable **from each other** without colour: `contracts/component-states.md`
 * (Spec 003) carries the direction on the mark's shape and the position of its head, and
 * `contracts/component-states.md` (Spec 002) FR-005 forbids colour as the sole carrier of a
 * state. Muted versus full contrast is the *secondary* cue here, not the distinction.
 *
 * The unsorted mark is deliberately not a faded arrow. A faded up-arrow says "sorted
 * ascending, quietly"; two opposed chevrons with no stem say "this sorts, and it is not
 * sorting now", which is the only sentence the not-sorted state has to speak. It is present
 * rather than hover-revealed for the reason the contract gives — a control that appears on
 * hover is undiscoverable by keyboard and by touch.
 */

/** Sorted ascending — the head at the top of the stem. */
export function IconSortAscending(): JSX.Element {
  return (
    <Glyph>
      <path d="M8 13.4V3.2" />
      <path d="m4.3 6.9 3.7-3.7 3.7 3.7" />
    </Glyph>
  );
}

/** Sorted descending — the same stem, the head at the other end. */
export function IconSortDescending(): JSX.Element {
  return (
    <Glyph>
      <path d="M8 2.6v10.2" />
      <path d="m4.3 9.1 3.7 3.7 3.7-3.7" />
    </Glyph>
  );
}

/** Sortable, not sorted — no stem, so it cannot be mistaken for either direction. */
export function IconSortNone(): JSX.Element {
  return (
    <Glyph>
      <path d="m4.3 6.6 3.7-3.7 3.7 3.7" />
      <path d="m4.3 9.4 3.7 3.7 3.7-3.7" />
    </Glyph>
  );
}

/** Close — dismisses the account menu's sheet presentation. */
export function IconClose(): JSX.Element {
  return (
    <Glyph>
      <path d="m3.6 3.6 8.8 8.8" />
      <path d="m12.4 3.6-8.8 8.8" />
    </Glyph>
  );
}
