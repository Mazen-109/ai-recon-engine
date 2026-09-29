/**
 * The account menu — appearance, density and sign-out behind one masthead disclosure.
 *
 * ## This reverses T039's ruling, deliberately
 *
 * `InstrumentPanel`'s header argued the opposite case and it is worth restating rather than
 * quietly deleting: a popover "would need focus management, an escape key, an outside-click,
 * and a decision about where focus lands when it closes — new behaviour nothing scheduled,
 * in service of hiding two controls that are the direction's own motif."
 *
 * Every one of those costs is real and every one of them is paid below. What changed is the
 * other side of the ledger. Five controls were living permanently in the masthead — three
 * appearance stops, two density stops — plus a sign-out button, and at 640px they took a
 * whole second row of a band that also has to carry the mark, three destinations and the
 * tenant Readout beneath it. Settings that are changed once a week were spending the most
 * expensive strip on every signed-in screen, all the time.
 *
 * The motif argument survives the move: the panel is still the same instrument, still two
 * labelled axes of native radios, and it is now *legible* at the size an instrument should
 * be read at instead of squeezed into a masthead's leftovers.
 *
 * ## It is a disclosure, not a menu and not a modal
 *
 * No `role="menu"`. That role's children must be `menuitem`s, which would mean rebuilding
 * two radio groups out of `menuitemradio` and re-implementing the arrow-key behaviour the
 * platform hands us for free — and T039's binding constraint is that operating these
 * controls must not disturb focus. `aria-expanded` + `aria-controls` on the trigger is the
 * whole contract, and the panel is ordinary markup.
 *
 * No `aria-modal` either, in **either** presentation. `ConfirmDelete`'s note is the
 * precedent: a claim of modality the keyboard does not honour is worse than no claim. This
 * panel is next in the DOM after its trigger, so Tab walks into it and out of it naturally,
 * and moving focus out closes it. That is the honest behaviour for a settings popover, and
 * it is what a focus trap here would have to fight.
 *
 * ## Sign-out moved here whole, including its failure
 *
 * The failure Notice used to be a full-bleed band under the masthead. Below 768px this panel
 * is a bottom sheet over a scrim, so a message rendered *behind* it would be the one thing a
 * user never sees at the moment they most need to — being told nothing after pressing sign
 * out on a shared machine is the failure `frames.test.tsx` was written for. The message now
 * renders beside the control that produced it, and the menu stays open to hold it.
 *
 * The *request* arrives as a prop while the busy and failed states stay here, and the split
 * is deliberate: this component does not reach for the session, so it can be rendered by
 * anything — including `/_styleguide`, which mounts outside any provider and is the review
 * surface every other shipped pattern already appears on. A `useAuth()` call inside would
 * have made the one control that is now the entire masthead cluster the only one that
 * cannot be reviewed there.
 *
 * ## Two presentations, one markup
 *
 * Dropdown at 768px and up, bottom sheet below. The switch is entirely in the stylesheet —
 * no component branches on viewport width, for the same reason none branches on density
 * (R10). The one place JavaScript asks about width is the swipe-to-dismiss gesture, which is
 * a *behaviour* that only exists on the sheet rather than a difference in what is rendered.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import type {
  AnimationEvent as ReactAnimationEvent,
  FocusEvent as ReactFocusEvent,
  JSX,
  PointerEvent as ReactPointerEvent,
} from 'react';

import { Button } from './Button';
import { IconClose, IconMenu } from './icons';
import { InstrumentPanel } from './InstrumentPanel';
import { Notice } from './Notice';
import { cx } from '../lib/ui';
import styles from './AccountMenu.module.css';

export interface AccountMenuProps {
  /** Ends the session. Supplied by the frame that has one — see the header. */
  signOut: () => Promise<void>;
}

const PANEL_ID = 'account-menu-panel';

/**
 * Matches the stylesheet's sheet breakpoint **exactly**, `.98` included — see the note in
 * `AccountMenu.module.css`. A gesture that thought it was on a sheet while the cascade was
 * drawing a dropdown is the specific bug a rounded copy of this number would produce.
 */
const SHEET_QUERY = '(max-width: 767.98px)';

/** How far the sheet must be pulled down before releasing dismisses it. */
const DISMISS_DISTANCE = 72;

/**
 * `closing` keeps the panel mounted for its exit animation and nothing else.
 *
 * The alternative — leaving the panel permanently mounted and hiding it with CSS — is worse
 * in the way that matters here: its five radios and its sign-out button would stay in the
 * tab order and in the accessibility tree of every signed-in screen, which is the closed
 * menu still being operable while claiming to be closed.
 */
type Phase = 'closed' | 'open' | 'closing';

export function AccountMenu({ signOut }: AccountMenuProps): JSX.Element {
  const [phase, setPhase] = useState<Phase>('closed');
  const [signingOut, setSigningOut] = useState(false);
  const [signOutFailed, setSignOutFailed] = useState(false);

  const wrapperRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const dragFrom = useRef<number | null>(null);

  const open = phase === 'open';

  /**
   * `restoreFocus` is a choice, not a constant.
   *
   * Escape, the close button and a swipe all end with the trigger focused — the user asked
   * for the menu to go away and their place in the page is the control that opened it. An
   * outside click must *not* restore, because focus belongs to whatever was just clicked;
   * pulling it back to the masthead is how a popover steals the field a user was aiming at.
   */
  const close = useCallback((restoreFocus: boolean): void => {
    setPhase((current) => (current === 'open' ? 'closing' : current));
    if (restoreFocus) triggerRef.current?.focus();
  }, []);

  useEffect(() => {
    if (!open) return;

    function onPointerDown(event: PointerEvent): void {
      const node = wrapperRef.current;
      const target = event.target;
      if (node === null || !(target instanceof Node)) return;
      if (!node.contains(target)) close(false);
    }

    function onKeyDown(event: KeyboardEvent): void {
      if (event.key === 'Escape') close(true);
    }

    // `pointerdown` rather than `click`: a menu that survives until mouseup is a menu that is
    // still on screen while the user is already pressing something behind it.
    document.addEventListener('pointerdown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open, close]);

  /**
   * The panel is about to be removed, so nothing inside it may still hold focus.
   *
   * The case is the outside click: it does not restore focus, and `pointerdown` fires before
   * the browser has moved focus to whatever was clicked — so at that moment the active
   * element is still a radio in a panel with 600ms to live. Left alone, focus lands on
   * `<body>` when it unmounts, and the next Tab starts from the top of the document. If the
   * click landed on something focusable that element has taken focus by now and this does
   * nothing, which is the correct outcome for both halves.
   */
  const settleClosed = useCallback((): void => {
    const panel = panelRef.current;
    const active = document.activeElement;
    if (panel !== null && active !== null && panel.contains(active)) triggerRef.current?.focus();
    setPhase((current) => (current === 'closing' ? 'closed' : current));
  }, []);

  /* The exit is driven by the animation, with a timer only as a backstop.
   *
   * Reading the end of the animation rather than restating its duration in JavaScript is
   * what keeps the two from drifting — `--motion-base` can be retuned in `tokens.css`
   * without anyone remembering this file. The timeout is deliberately far longer than any
   * duration the token layer would plausibly hold: it exists for the environments where the
   * event never arrives at all (jsdom paints nothing), not as the mechanism. */
  useEffect(() => {
    if (phase !== 'closing') return;
    const timer = window.setTimeout(settleClosed, 600);
    return () => { window.clearTimeout(timer); };
  }, [phase, settleClosed]);

  function onPanelAnimationEnd(event: ReactAnimationEvent<HTMLDivElement>): void {
    // The busy rule on a loading button animates too, and it bubbles through here.
    if (event.target !== event.currentTarget) return;
    settleClosed();
  }

  /**
   * Tab out of the panel closes it — the non-modal half of the disclosure contract.
   *
   * `relatedTarget === null` is deliberately *not* treated as leaving: it is what a click on
   * the panel's own padding reports, and what a window losing focus reports, and closing on
   * either would make the menu impossible to hold open while alt-tabbing to read something.
   */
  function onFocusOut(event: ReactFocusEvent<HTMLDivElement>): void {
    const next = event.relatedTarget;
    if (next === null) return;
    if (wrapperRef.current?.contains(next) === true) return;
    close(false);
  }

  function onSignOut(): void {
    setSigningOut(true);
    setSignOutFailed(false);
    // `.catch` is terminal, never `.finally`: `.finally` re-throws rather than handling,
    // which is how `ResetPassword.tsx` turned a failed request into an unhandled rejection
    // and a non-zero exit from the frontend suite.
    //
    // Nothing resets `signingOut` on the success path, and that is deliberate — a successful
    // sign-out flips `authenticated`, which redirects to `/sign-in` and unmounts this
    // component. Resetting there would be a write to an unmounted tree.
    void signOut().catch(() => {
      setSignOutFailed(true);
      setSigningOut(false);
    });
  }

  /* ---------------------------------------------------------------- *
   * Swipe to dismiss — the sheet presentation only.
   *
   * Three gates, and each rules out a different wrong drag:
   *
   * - **`pointerType`** — a mouse drag across a settings panel is a text selection, not a
   *   dismissal.
   * - **The media query** — a touchscreen laptop at 1440px gets the dropdown, and dragging a
   *   dropdown down the screen is meaningless. `pointerType` alone would not catch it. This
   *   is the one width question in the component, and it decides a *gesture*, not markup.
   * - **`scrollTop`** — a sheet whose content is scrolled must scroll, not dismiss.
   * ---------------------------------------------------------------- */

  function onDragStart(event: ReactPointerEvent<HTMLDivElement>): void {
    if (event.pointerType !== 'touch') return;
    if (typeof window.matchMedia !== 'function' || !window.matchMedia(SHEET_QUERY).matches) return;

    const panel = panelRef.current;
    if (panel === null || panel.scrollTop > 0) return;

    dragFrom.current = event.clientY;
    panel.style.transition = 'none';
  }

  function onDragMove(event: ReactPointerEvent<HTMLDivElement>): void {
    const from = dragFrom.current;
    if (from === null) return;
    // Downward only. An upward pull on a sheet already at the bottom of the screen has
    // nowhere to go, and letting it track the finger would open a gap under the sheet.
    const travelled = Math.max(0, event.clientY - from);
    panelRef.current?.style.setProperty('--sheet-drag', `${String(travelled)}px`);
  }

  function endDrag(event: ReactPointerEvent<HTMLDivElement>): void {
    const from = dragFrom.current;
    if (from === null) return;
    dragFrom.current = null;

    const panel = panelRef.current;
    panel?.style.removeProperty('--sheet-drag');
    panel?.style.removeProperty('transition');

    if (event.clientY - from > DISMISS_DISTANCE) close(true);
  }

  function cancelDrag(): void {
    if (dragFrom.current === null) return;
    dragFrom.current = null;
    const panel = panelRef.current;
    panel?.style.removeProperty('--sheet-drag');
    panel?.style.removeProperty('transition');
  }

  return (
    <div className={styles.menu} ref={wrapperRef} onBlur={onFocusOut}>
      <button
        ref={triggerRef}
        type="button"
        className={styles.trigger}
        aria-expanded={open}
        aria-controls={PANEL_ID}
        onClick={() => {
          if (open) close(true);
          else setPhase('open');
        }}
      >
        <IconMenu />
        {/* A real label rather than `aria-label`, per the contract in `icons.tsx`: every
            glyph is `aria-hidden` and every caller supplies the words. The name stays
            "Menu" in both states — `aria-expanded` is what says which one it is, and a
            control whose name changes under the user is a control they have to re-learn. */}
        <span className="sr-only">Menu</span>
      </button>

      {phase === 'closed' ? null : (
        <>
          {/* Sheet presentation only — `display: none` above the breakpoint. It is what
              "tapping outside" means when the panel covers the width of the screen, and it
              is presentation rather than a control, so it carries no role. */}
          <div
            className={cx(styles.scrim, phase === 'closing' ? styles.closing : undefined)}
            onClick={() => { close(false); }}
            aria-hidden="true"
          />

          <div
            ref={panelRef}
            id={PANEL_ID}
            className={cx(styles.panel, phase === 'closing' ? styles.closing : undefined)}
            aria-label="Menu"
            onAnimationEnd={onPanelAnimationEnd}
            onPointerDown={onDragStart}
            onPointerMove={onDragMove}
            onPointerUp={endDrag}
            onPointerCancel={cancelDrag}
          >
            <span className={styles.grip} aria-hidden="true" />

            <div className={styles.header}>
              <p className={styles.heading}>Menu</p>
              <button
                type="button"
                className={styles.close}
                onClick={() => { close(true); }}
              >
                <IconClose />
                <span className="sr-only">Close menu</span>
              </button>
            </div>

            <InstrumentPanel />

            <div className={styles.actions}>
              {signOutFailed ? (
                <Notice tone="error" alert>
                  We could not end your session. Check your connection and try again.
                </Notice>
              ) : null}

              <Button className={styles.signOut} onClick={onSignOut} loading={signingOut}>
                Sign out
              </Button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
