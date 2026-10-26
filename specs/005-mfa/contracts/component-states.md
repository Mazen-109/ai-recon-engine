# Component States: Multi-Factor Authentication

**Feature**: [spec.md](../spec.md) · **API**: [openapi.yaml](openapi.yaml)

Every screen below is built from Spec 002's primitives (`AuthScreen`, `Field`, `Button`, `Notice`,
`Choice`, `Dialog`, `Skeleton`). Each state is a test and, where it renders on a reachable route, an
axe and live-DOM sweep surface. Copy is indicative; the wording rule is Spec 001 FR-034: say what
to do next, never why internally.

## Sign-in, second step: `/sign-in/second-factor`

| State | Shows | Leaves by |
|---|---|---|
| No pending sign-in (cookie missing or expired) | Nothing of this screen | Redirect to `/sign-in` with "Sign in again to continue." |
| Choosing a method | One `Choice` per enrolled method, plus "Use a recovery code"; SMS shows `•• 42` (FR-031) | Picking one |
| Authenticator | Code `Field` (numeric, `autocomplete="one-time-code"`), Verify | Submit |
| Email / SMS, not yet sent | "Send a code to …" button | Send → *sent* |
| Email / SMS, sent | Code `Field`, "Send another" with sends remaining, expiry | Submit; "Send another" until the cap, then disabled with the reason |
| Recovery code | Code `Field` accepting spaces and dashes | Submit |
| Wrong code | `Notice` error, one wording for wrong, expired and replayed (FR-014); field keeps focus | Retry |
| Throttled (`429`) | `Notice` with the wait from `Retry-After`; inputs disabled until it passes | Timer, or back to `/sign-in` |
| Pending sign-in voided | "Sign in again to continue." | Link to `/sign-in` |
| Recovery pending (`recovery_pending`) | `Notice` warning: "A recovery of this account is pending. Signing in with your factor cancels it." | Normal sign-in |
| Lost everything | Link "I've lost my factor and my recovery codes" | `/sign-in/recover` |
| Signed in with a recovery code | Dashboard with a `Notice`: codes remaining, link to generate more (D10) | Dismiss |

## Start recovery: `/sign-in/recover`

| State | Shows |
|---|---|
| Explaining | What happens: 7 days, announced by email, phone and on signed-in devices, cancelled by any sign-in with a factor; nothing changes until then |
| Started | "Recovery takes effect on <date, user's time zone>." No session is issued |
| Already pending | The same screen with the existing date; starting again changed nothing (FR-034) |

## Cancel recovery: `/recovery/cancel?token=…`

| State | Shows |
|---|---|
| Working | `Skeleton` |
| Done | "If a recovery was pending for this link, it is cancelled. Your second factor is unchanged." The same sentence for every outcome, so the page reveals nothing (contract) |

Reached only from the email; a stated exemption in `route-reachability.test.ts`, like
`/confirm-email`. The token is single-use from the page's point of view through `useOncePerKey`.

## Settings, Security: `/settings/security`

| State | Shows |
|---|---|
| Loading | `Skeleton` sized to the factor list |
| No factor | What a second factor is, three enroll buttons for the kinds this deployment offers (`enrollable`); email is disabled with "Add an authenticator or SMS first" (FR-032) |
| Factors active | One row per factor: kind, `•• 42` for SMS, added, last used; Replace and Remove. Recovery codes: "7 of 10 unused", Generate new codes |
| Recovery pending | `Notice` warning with the date and a Cancel button (no confirmation needed, FR-036) |
| Reauthentication needed (`403`) | `Dialog`: password, then a second factor if one is active; on success the original action retries once |
| Remove, email would be alone (`409`) | `Dialog`: "Removing this also removes email codes, because email can't be your only second factor." Confirm repeats with `confirm_email_removal=true` |
| Removed or replaced | `Notice` success: "Other devices were signed out." with the count (FR-021) |

## Enroll a factor: `/settings/security/enroll/:kind`

| State | Shows |
|---|---|
| Authenticator | QR (SVG from the API) and the secret for manual entry, once; code `Field` |
| SMS, phone entry | Phone `Field` in international format; Send |
| Email / SMS, sent | Code `Field`, Send another |
| Acknowledgement | `Choice` checkbox: "I understand that without my recovery codes, recovering this account takes 7 days." Required before Activate (FR-028) |
| Wrong code | `Notice` error; the enrollment stays pending |
| Enrollment expired | "This setup expired. Start again." |
| Activated, first factor | → Recovery codes screen |
| Activated, otherwise | Back to Security with a success `Notice` |

## Recovery codes: shown once

| State | Shows |
|---|---|
| Showing | Ten codes in the mono register, Copy, Download (`.txt`), and "I've saved these codes" `Choice` |
| Leaving without acknowledging | Browser and in-app navigation are blocked with a `Dialog`: "These codes won't be shown again." |
| Acknowledged | Back to Security; the codes are dropped from memory and never fetched again |

## Sessions: `/settings/sessions` (existing)

Each row gains its factors: "Password", or "Password + authenticator / email code / SMS code /
recovery code" (FR-022). A password-only session on an enrolled account is labelled so it stands
out.

## Shell notice (every signed-in screen)

While a recovery is pending, `WorkspaceShell` shows a persistent warning `Notice` with the date and
Cancel (FR-035). It cannot be dismissed, only cancelled.
