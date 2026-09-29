/**
 * The account menu — the disclosure behaviour, asserted rather than reviewed.
 *
 * ## Why this file exists
 *
 * `InstrumentPanel`'s header refused a popover on the grounds that it "would need focus
 * management, an escape key, an outside-click, and a decision about where focus lands when
 * it closes — new behaviour nothing scheduled." The decision was reversed and that behaviour
 * now exists, which makes this the bill for it: every one of those four is a test below.
 *
 * The shape being guarded is the one this project has been burned by three times — markup
 * that is written, reviewed, and never executed. `frames.test.tsx` says it plainly:
 * "a component that is written, reviewed, and never executed is indistinguishable from one
 * that works." A disclosure is worse than most, because the failure mode is *silent*: a menu
 * that never closes, or one that drops focus to `<body>` on Escape, looks identical in a
 * screenshot to one that behaves.
 *
 * Following `primitives.test.tsx` and `frames.test.tsx`, **no assertion here reads a class
 * name or a colour.** jsdom implements neither layout nor paint, so the two presentations —
 * dropdown at 768px and up, bottom sheet below — cannot be told apart in this environment
 * and are not asserted here. They are a stylesheet's job and the `/_styleguide` review
 * gate's; what is testable is the behaviour, which is identical in both by construction.
 */

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { JSX } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AccountMenu } from '../src/components/AccountMenu';

let signOut: ReturnType<typeof vi.fn>;

beforeEach(() => {
  vi.clearAllMocks();
  signOut = vi.fn().mockResolvedValue(undefined);
  // Both preferences are read from storage on mount, and a value left behind by a previous
  // test would make "Light is checked" depend on test order.
  window.localStorage.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** Every render goes through here, so the session is the one thing a caller has to supply. */
function menu(): JSX.Element {
  return <AccountMenu signOut={signOut as () => Promise<void>} />;
}

function trigger(): HTMLElement {
  return screen.getByRole('button', { name: /^menu$/i });
}

async function open(user: ReturnType<typeof userEvent.setup>): Promise<void> {
  await user.click(trigger());
  await screen.findByRole('group', { name: /appearance/i });
}

/** The panel itself, found the way a screen reader would — through the trigger's own claim. */
function panel(): HTMLElement {
  const id = trigger().getAttribute('aria-controls');
  const node = document.getElementById(id as string);
  expect(node).not.toBeNull();
  return node as HTMLElement;
}

/**
 * Report the sheet breakpoint as matching.
 *
 * The swipe is the one behaviour in the component that asks about viewport width, and jsdom
 * implements no `matchMedia` at all — the component's guard would decline the gesture
 * outright and the tests below would pass while asserting nothing. This is the stub that
 * makes them mean something.
 */
function pretendSheetWidth(): void {
  vi.stubGlobal(
    'matchMedia',
    vi.fn().mockReturnValue({
      matches: true,
      media: '(max-width: 767px)',
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }),
  );
}

/**
 * A pointer event jsdom will actually carry.
 *
 * `fireEvent.pointerDown(el, { pointerType, clientY })` silently loses both: jsdom
 * implements no `PointerEvent`, so testing-library falls back to the plain `Event`
 * constructor, which ignores every init field the component reads. The gesture tests then
 * pass while driving nothing. A `MouseEvent` carries the coordinates for real, and
 * `pointerType` is defined onto it — React copies both onto the synthetic event.
 */
function pointer(type: string, clientY: number, pointerType = 'touch'): Event {
  const event = new MouseEvent(type, { bubbles: true, cancelable: true, clientY });
  Object.defineProperty(event, 'pointerType', { value: pointerType });
  return event;
}

/** The exit animation keeps the panel mounted briefly; closed means *gone*, so wait for it. */
async function expectClosed(): Promise<void> {
  await waitFor(
    () => {
      expect(screen.queryByRole('button', { name: /sign out/i })).not.toBeInTheDocument();
    },
    { timeout: 2000 },
  );
}

describe('the account menu discloses', () => {
  it('starts closed, and says so on the trigger', () => {
    render(menu());

    expect(trigger()).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('group', { name: /appearance/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /sign out/i })).not.toBeInTheDocument();
  });

  it('offers all three moved controls once opened', async () => {
    // The whole point of the move: appearance, density and sign out are together, one
    // interaction deep, and FR-007's "reachable from every signed-in screen" still holds.
    const user = userEvent.setup();
    render(menu());
    await open(user);

    expect(screen.getByRole('group', { name: /appearance/i })).toBeInTheDocument();
    expect(screen.getByRole('group', { name: /density/i })).toBeInTheDocument();
    for (const name of [/^light$/i, /^dark$/i, /^system$/i, /^comfortable$/i, /^compact$/i]) {
      expect(screen.getByRole('radio', { name })).toBeInTheDocument();
    }
    expect(screen.getByRole('button', { name: /sign out/i })).toBeInTheDocument();
  });

  it('names the panel it controls, so the state is not carried by the icon alone', async () => {
    const user = userEvent.setup();
    render(menu());

    const button = trigger();
    const controls = button.getAttribute('aria-controls');
    expect(controls).not.toBeNull();

    await open(user);
    expect(button).toHaveAttribute('aria-expanded', 'true');
    expect(document.getElementById(controls as string)).toBeInTheDocument();
  });

  it('keeps the trigger named "Menu" in both states', async () => {
    // A control whose accessible name changes under the user is a control they have to
    // re-learn mid-interaction. `aria-expanded` is what reports the state.
    const user = userEvent.setup();
    render(menu());
    await open(user);

    expect(trigger()).toBeInTheDocument();
  });

  it('closes again when the trigger is pressed a second time', async () => {
    const user = userEvent.setup();
    render(menu());
    await open(user);

    await user.click(trigger());

    expect(trigger()).toHaveAttribute('aria-expanded', 'false');
    await expectClosed();
  });
});

describe('the account menu can be dismissed', () => {
  it('closes on Escape and puts focus back on the trigger', async () => {
    // The keyboard half of the bill. Focus landing on `<body>` instead would send the next
    // Tab to the top of the document, which is losing your place in the page.
    const user = userEvent.setup();
    render(menu());
    await open(user);

    screen.getByRole('radio', { name: /^dark$/i }).focus();
    await user.keyboard('{Escape}');

    expect(trigger()).toHaveFocus();
    await expectClosed();
  });

  it('closes when a click lands outside it', async () => {
    const user = userEvent.setup();
    render(
      <div>
        {menu()}
        <button type="button">Somewhere else</button>
      </div>,
    );
    await open(user);

    await user.click(screen.getByRole('button', { name: 'Somewhere else' }));

    await expectClosed();
  });

  it('does not steal focus from what the outside click landed on', async () => {
    // The one dismissal that must *not* restore focus: the user is aiming at something
    // else, and a popover that pulls focus back to the masthead takes the field they were
    // reaching for.
    const user = userEvent.setup();
    render(
      <div>
        {menu()}
        <input aria-label="Somewhere else" />
      </div>,
    );
    await open(user);

    const elsewhere = screen.getByLabelText('Somewhere else');
    await user.click(elsewhere);

    await expectClosed();
    expect(elsewhere).toHaveFocus();
  });

  it('closes when focus leaves it entirely', async () => {
    // The non-modal half of the contract. There is no focus trap here — deliberately, see
    // the component header — so Tabbing past the last control must not leave an open panel
    // behind the user.
    const user = userEvent.setup();
    render(
      <div>
        {menu()}
        <button type="button">Somewhere else</button>
      </div>,
    );
    await open(user);
    screen.getByRole('button', { name: /sign out/i }).focus();

    await user.tab();

    await expectClosed();
  });

  it('offers a labelled close control for the sheet presentation', async () => {
    // Only visible below 768px, where there is no "outside" a thumb can comfortably reach —
    // the sheet covers the width of the screen. It is in the markup at every width because
    // no component here branches on viewport; the stylesheet decides whether it is shown.
    const user = userEvent.setup();
    render(menu());
    await open(user);

    await user.click(screen.getByRole('button', { name: /close menu/i }));

    expect(trigger()).toHaveFocus();
    await expectClosed();
  });
});

describe('the sheet can be swiped away', () => {
  it('dismisses on a downward drag past the threshold', async () => {
    pretendSheetWidth();
    const user = userEvent.setup();
    render(menu());
    await open(user);

    const sheet = panel();
    fireEvent(sheet, pointer('pointerdown', 100));
    fireEvent(sheet, pointer('pointermove', 160));
    fireEvent(sheet, pointer('pointerup', 200));

    await expectClosed();
  });

  it('tracks the finger, and snaps back when the pull was too short', async () => {
    // The half-swipe. Without the live offset the sheet would sit still under a moving
    // finger and then vanish, which reads as a mis-tap rather than as a gesture; without
    // the threshold every incidental drag would dismiss it.
    pretendSheetWidth();
    const user = userEvent.setup();
    render(menu());
    await open(user);

    const sheet = panel();
    fireEvent(sheet, pointer('pointerdown', 100));
    fireEvent(sheet, pointer('pointermove', 130));
    expect(sheet.style.getPropertyValue('--sheet-drag')).toBe('30px');

    fireEvent(sheet, pointer('pointerup', 130));

    expect(sheet.style.getPropertyValue('--sheet-drag')).toBe('');
    expect(trigger()).toHaveAttribute('aria-expanded', 'true');
  });

  it('ignores a drag that is not a touch, so a dropdown cannot be pulled off screen', async () => {
    // A touchscreen laptop at 1440px gets the dropdown, and dragging a dropdown down the
    // page means nothing. The gesture is gated on the presentation, not on the input.
    pretendSheetWidth();
    const user = userEvent.setup();
    render(menu());
    await open(user);

    const sheet = panel();
    fireEvent(sheet, pointer('pointerdown', 100, 'mouse'));
    fireEvent(sheet, pointer('pointermove', 400, 'mouse'));
    fireEvent(sheet, pointer('pointerup', 400, 'mouse'));

    expect(sheet.style.getPropertyValue('--sheet-drag')).toBe('');
    expect(trigger()).toHaveAttribute('aria-expanded', 'true');
  });

  it('abandons the gesture when the browser takes the pointer for a scroll', async () => {
    pretendSheetWidth();
    const user = userEvent.setup();
    render(menu());
    await open(user);

    const sheet = panel();
    fireEvent(sheet, pointer('pointerdown', 100));
    fireEvent(sheet, pointer('pointermove', 180));
    fireEvent(sheet, pointer('pointercancel', 180));
    fireEvent(sheet, pointer('pointerup', 400));

    // The cancelled drag leaves nothing behind and does not dismiss on the release that
    // follows it — a scroll that ended past the threshold is not a swipe.
    expect(sheet.style.getPropertyValue('--sheet-drag')).toBe('');
    expect(trigger()).toHaveAttribute('aria-expanded', 'true');
  });
});

describe('the account menu holds still while it is used', () => {
  it('stays open when an appearance is chosen', async () => {
    // T039's guarantee, now one layer deeper. A menu that closed on selection would make
    // changing both axes a two-open job, and — worse — would unmount the radio group the
    // user is arrowing through, which is where the focus this component promises to keep
    // would actually be lost.
    const user = userEvent.setup();
    render(menu());
    await open(user);

    const dark = screen.getByRole('radio', { name: /^dark$/i });
    dark.focus();
    await user.keyboard('{ArrowRight}');

    const system = screen.getByRole('radio', { name: /^system$/i });
    expect(system).toBeChecked();
    expect(system).toHaveFocus();
    expect(trigger()).toHaveAttribute('aria-expanded', 'true');
  });

  it('applies the choice to the document, so the panel is not a decoration', async () => {
    const user = userEvent.setup();
    render(menu());
    await open(user);

    await user.click(screen.getByRole('radio', { name: /^compact$/i }));

    expect(document.documentElement).toHaveAttribute('data-density', 'compact');
  });
});

describe('signing out from the menu', () => {
  it('ends the session', async () => {
    const user = userEvent.setup();
    render(menu());
    await open(user);

    await user.click(screen.getByRole('button', { name: /sign out/i }));

    await waitFor(() => {
      expect(signOut).toHaveBeenCalledTimes(1);
    });
  });

  it('reports a failure inside the panel and stays open to hold it', async () => {
    // The reason the failure Notice moved out of the shell: below 768px this panel is a
    // sheet over a scrim, and the band it used to render in is behind that scrim.
    signOut.mockRejectedValue(new Error('offline'));
    const user = userEvent.setup();
    render(menu());
    await open(user);

    await user.click(screen.getByRole('button', { name: /sign out/i }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/could not end your session/i);
    expect(trigger()).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('button', { name: /sign out/i })).toBeEnabled();
  });

  it('marks the control busy while the request is in flight', async () => {
    signOut.mockReturnValue(new Promise(() => undefined));
    const user = userEvent.setup();
    render(menu());
    await open(user);

    const button = screen.getByRole('button', { name: /sign out/i });
    await user.click(button);

    expect(button).toHaveAttribute('aria-busy', 'true');
    expect(button).toBeDisabled();
  });
});
