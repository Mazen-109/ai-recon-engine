/**
 * `useOncePerKey` — the guarantees, asserted directly.
 *
 * ## Why this file exists separately from `auth.test.tsx`
 *
 * That suite already covers the confirmation screen across the StrictMode double mount, and
 * it is the test that caught the bug. It cannot cover the *hook*: it proves one screen
 * redeems one token once, which says nothing about the next screen to call this. Spec 003
 * adds screens and screens add effects, and the point of extracting the hook was that the
 * next single-use mutation inherits the fix rather than rediscovering the symptom.
 *
 * ## The three failure modes, and why each is here
 *
 * The double request is the obvious one. The **discarded answer** is subtler: replacing the
 * promise ref with a "have I already run" boolean makes the first assertion below pass and
 * hangs the page forever, because the only live request belongs to the unmounted first run. A
 * suite that tested only the call count would green-light exactly that regression, so
 * `reports the result even though the first run was cancelled` carries it.
 *
 * The third was found by review after this file shipped, and it is the one this suite was
 * missing: **a key left and returned to**. The hook kept a single `{ key, result }` slot, so
 * "at most once per key" was really "at most once per *current* key" — the whole guarantee,
 * lost on a second navigation. Every test here passed against it. The two returned-to-key
 * tests below are the ones that do not, and the screen-level half is in `auth.test.tsx`.
 *
 * The lesson worth keeping: this file covered the mount lifecycle thoroughly and the *key*
 * lifecycle barely, because the bug it was extracted from was a mount bug. A suite shaped by
 * one incident tests the incident, not the contract.
 */

import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { StrictMode, useState } from 'react';
import type { JSX } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { useOncePerKey } from '../src/lib/useOncePerKey';

/** Renders the hook's state as text, so every assertion reads what a screen would show. */
function Harness({
  keyValue,
  request,
}: {
  keyValue: string | null;
  request: (key: string) => Promise<string>;
}): JSX.Element {
  const state = useOncePerKey(keyValue, request);

  return (
    <output>
      {state.status === 'done'
        ? `done:${state.value}`
        : state.status === 'failed'
          ? `failed:${String((state.error as { message?: string }).message ?? state.error)}`
          : state.status}
    </output>
  );
}

describe('useOncePerKey', () => {
  it('requests once for a key and reports the value', async () => {
    const request = vi.fn().mockResolvedValue('confirmed');

    render(<Harness keyValue="token-a" request={request} />);

    expect(await screen.findByText('done:confirmed')).toBeInTheDocument();
    expect(request).toHaveBeenCalledTimes(1);
    expect(request).toHaveBeenCalledWith('token-a');
  });

  it('requests once across the StrictMode double mount', async () => {
    // `<StrictMode>` rather than a manual rerender: it reproduces the exact mount /
    // unmount / remount React performs in development, which is the thing that raced two
    // redemptions of one single-use token.
    const request = vi.fn().mockResolvedValue('confirmed');

    render(
      <StrictMode>
        <Harness keyValue="token-b" request={request} />
      </StrictMode>,
    );

    expect(await screen.findByText('done:confirmed')).toBeInTheDocument();
    expect(request).toHaveBeenCalledTimes(1);
  });

  it('reports the result even though the first run was cancelled', async () => {
    // The regression a boolean guard reintroduces. Under StrictMode the first run's cleanup
    // has already fired by the time the promise settles; if the second run skipped instead
    // of attaching its own handlers, this would sit on `working` forever.
    let settle: (value: string) => void = () => undefined;
    const request = vi.fn().mockReturnValue(
      new Promise<string>((resolve) => {
        settle = resolve;
      }),
    );

    render(
      <StrictMode>
        <Harness keyValue="token-c" request={request} />
      </StrictMode>,
    );

    expect(await screen.findByText('working')).toBeInTheDocument();

    settle('confirmed');

    expect(await screen.findByText('done:confirmed')).toBeInTheDocument();
    expect(request).toHaveBeenCalledTimes(1);
  });

  it('reports a rejection as failed, carrying the error through', async () => {
    const request = vi.fn().mockRejectedValue(new Error('one_time_token_rejected'));

    render(<Harness keyValue="token-d" request={request} />);

    expect(await screen.findByText('failed:one_time_token_rejected')).toBeInTheDocument();
    expect(request).toHaveBeenCalledTimes(1);
  });

  it('stays idle and never requests when there is no key', () => {
    const request = vi.fn().mockResolvedValue('confirmed');

    render(<Harness keyValue={null} request={request} />);

    expect(screen.getByText('idle')).toBeInTheDocument();
    expect(request).not.toHaveBeenCalled();
  });

  it('does not re-request the same key after it has settled', async () => {
    // Once-per-key, not single-flight: a consumed token must not be redeemed again however
    // much later. `api.ts`'s `refreshInFlight` deliberately has the opposite behaviour, and
    // the hook's header records why they are not merged.
    const request = vi.fn().mockResolvedValue('confirmed');

    function Remounter(): JSX.Element {
      const [nonce, setNonce] = useState(0);
      return (
        <>
          <button type="button" onClick={() => { setNonce((value) => value + 1); }}>
            rerender
          </button>
          <Harness key="stable" keyValue="token-e" request={request} />
          <span>{nonce}</span>
        </>
      );
    }

    render(<Remounter />);
    expect(await screen.findByText('done:confirmed')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'rerender' }));
    expect(screen.getByText('1')).toBeInTheDocument();

    expect(request).toHaveBeenCalledTimes(1);
  });

  it('issues a new request when the key changes', async () => {
    const request = vi.fn().mockImplementation((key: string) => Promise.resolve(`ok-${key}`));

    const { rerender } = render(<Harness keyValue="token-f" request={request} />);
    expect(await screen.findByText('done:ok-token-f')).toBeInTheDocument();

    rerender(<Harness keyValue="token-g" request={request} />);
    expect(await screen.findByText('done:ok-token-g')).toBeInTheDocument();

    expect(request).toHaveBeenCalledTimes(2);
    expect(request).toHaveBeenLastCalledWith('token-g');
  });

  it('does not re-request a key it left and came back to', async () => {
    // The bug the first version of this hook shipped with. `pending` was a single
    // `{ key, result }` slot, so a key that was replaced and then returned to looked new and
    // was redeemed a second time — "at most once per key" was really "at most once per
    // *current* key". `ConfirmEmail` reaches this by staying mounted across a search-param
    // change, which is what the browser Back button does between two confirmation links; the
    // screen-level half is in `auth.test.tsx`.
    //
    // The count is the whole assertion: three calls for two keys is the regression, and it
    // reports as the original symptom — a rejected second redemption of a token whose account
    // is already confirmed.
    const request = vi.fn().mockImplementation((key: string) => Promise.resolve(`ok-${key}`));

    const { rerender } = render(<Harness keyValue="token-i" request={request} />);
    expect(await screen.findByText('done:ok-token-i')).toBeInTheDocument();

    rerender(<Harness keyValue="token-j" request={request} />);
    expect(await screen.findByText('done:ok-token-j')).toBeInTheDocument();

    rerender(<Harness keyValue="token-i" request={request} />);
    expect(await screen.findByText('done:ok-token-i')).toBeInTheDocument();

    expect(request).toHaveBeenCalledTimes(2);
    expect(request.mock.calls.map((call) => String(call[0]))).toEqual(['token-i', 'token-j']);
  });

  it('replays the first answer for a returned-to key rather than a stale one', async () => {
    // The map holds promises, not values, so the answer a returned-to key reports is the one
    // its single request produced — including a rejection. A token that failed the first time
    // must not look fresh on the way back, which is the state the screen renders a recovery
    // form for.
    const request = vi
      .fn()
      .mockImplementation((key: string) =>
        key === 'token-k'
          ? Promise.reject(new Error('one_time_token_rejected'))
          : Promise.resolve(`ok-${key}`),
      );

    const { rerender } = render(<Harness keyValue="token-k" request={request} />);
    expect(await screen.findByText('failed:one_time_token_rejected')).toBeInTheDocument();

    rerender(<Harness keyValue="token-l" request={request} />);
    expect(await screen.findByText('done:ok-token-l')).toBeInTheDocument();

    rerender(<Harness keyValue="token-k" request={request} />);
    expect(await screen.findByText('failed:one_time_token_rejected')).toBeInTheDocument();

    expect(request).toHaveBeenCalledTimes(2);
  });

  it('does not re-run when the request function identity changes', async () => {
    // Callers write the request inline, so it is a new function every render. Listing it as
    // a dependency would re-run the effect on every render — and re-running the effect is
    // precisely the hazard this hook exists to contain.
    // Typed via the implementation rather than `vi.fn()` alone: a bare mock returns `any`,
    // and the inline wrappers below would then trip `no-unsafe-return`.
    const request = vi.fn((key: string) => Promise.resolve(`ok-${key}`));

    const { rerender } = render(
      <Harness keyValue="token-h" request={(key) => request(key)} />,
    );
    expect(await screen.findByText('done:ok-token-h')).toBeInTheDocument();

    rerender(<Harness keyValue="token-h" request={(key) => request(key)} />);
    rerender(<Harness keyValue="token-h" request={(key) => request(key)} />);

    expect(request).toHaveBeenCalledTimes(1);
  });
});
