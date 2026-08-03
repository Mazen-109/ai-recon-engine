/**
 * T011–T021 — the two pieces of plumbing every primitive needs.
 *
 * Small on purpose. Anything larger that appeared here would be a component in the wrong
 * folder.
 */

/**
 * Joins class names, dropping the absent ones.
 *
 * It exists for a typing reason rather than for brevity: `vite/client` declares a CSS
 * module as `{ readonly [key: string]: string }`, and this project sets
 * `noUncheckedIndexedAccess`, so **every** `styles.foo` is `string | undefined`. A
 * template literal would render a typo as the literal text `undefined` in the DOM, and
 * `.filter(Boolean)` looks like it narrows the type but does not.
 */
export function cx(...values: (string | false | null | undefined)[]): string {
  return values.filter((value): value is string => typeof value === 'string' && value !== '').join(' ');
}

/**
 * A pinned interaction state, for the styleguide only.
 *
 * `contracts/component-states.md` requires every pattern to ship every state, and a state
 * that only exists behind a pseudo-class cannot be reviewed — you would have to hold a
 * mouse button down on each of forty controls to see them. So each stylesheet writes its
 * hover, pressed, focus and selected rules as a **two-selector rule**:
 *
 * ```css
 * .button:hover:not(:disabled),
 * .button[data-demo-state='hover'] { … }
 * ```
 *
 * The demo attribute rides in the same declaration block as the real pseudo-class, so the
 * rendered matrix on `/_styleguide` cannot drift from what a user actually sees — which
 * is the failure a separate set of "example" styles would eventually have.
 *
 * The attribute is inert in the application: nothing sets it outside the styleguide.
 */
export type DemoState = 'hover' | 'pressed' | 'focus' | 'selected';
