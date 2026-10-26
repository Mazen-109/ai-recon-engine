/**
 * T052 — Zod schemas mirroring `contracts/openapi.yaml`.
 *
 * These are runtime validators, not just types. Parsing responses means a contract
 * drift surfaces at the boundary with a clear message, rather than as
 * `undefined is not an object` three components deeper.
 */

import { z } from 'zod';

// ── Problem details (RFC 9457) ────────────────────────────────────────────────

export const problemSchema = z.object({
  type: z.string(),
  title: z.string(),
  status: z.number(),
  detail: z.string().optional(),
  instance: z.string().optional(),
  error_code: z.string().optional(),
  request_id: z.string().optional(),
  /**
   * Spec 003's `ValidationProblem` (FR-007). The machine-readable *category* of a refusal,
   * distinct from `error_code`, which says what kind of response this is: every target
   * refusal is `validation_error`, and only `rule` tells `address_cgnat` from
   * `domain_public_suffix`. Optional here because Spec 001's endpoints do not send it.
   */
  rule: z.string().optional(),
  /** The field the rule refused, so a form can point at it rather than at itself. */
  field: z.string().nullable().optional(),
  /**
   * For a refused grant scope (`field: 'scope'`): the entry the refusal is about, as typed.
   * Declared because this object drops keys it does not name, and without it the screen
   * could not say which of forty lines was refused.
   */
  entry: z.string().optional(),
  errors: z
    .array(
      z.object({
        field: z.string(),
        code: z.string(),
        message: z.string().optional(),
      }),
    )
    .optional(),
});
export type Problem = z.infer<typeof problemSchema>;

// ── Auth ──────────────────────────────────────────────────────────────────────

export const tokenResponseSchema = z.object({
  access_token: z.string(),
  token_type: z.literal('Bearer'),
  expires_in: z.number(),
});
export type TokenResponse = z.infer<typeof tokenResponseSchema>;

// ── Second factors (Spec 005, contracts/openapi.yaml) ──────────────────────────

export const factorKindSchema = z.enum(['totp', 'email_code', 'sms_code']);
export type FactorKind = z.infer<typeof factorKindSchema>;
export type SecondFactorMethod = FactorKind | 'recovery_code';

/**
 * The second `200` answer of `POST /auth/login`, for an account with a factor. It is told
 * apart from `TokenResponse` by `second_factor_required`, which only this one carries.
 */
export const secondFactorChallengeSchema = z.object({
  second_factor_required: z.literal(true),
  methods: z.array(z.string()),
  phone_last_digits: z.string().nullable(),
  expires_in: z.number(),
  recovery_pending: z.boolean(),
});
export type SecondFactorChallenge = z.infer<typeof secondFactorChallengeSchema>;

export const loginResponseSchema = z.union([secondFactorChallengeSchema, tokenResponseSchema]);

export const signedInSchema = tokenResponseSchema.extend({
  recovery_codes_remaining: z.number().nullable().optional(),
  recovery_cancelled: z.boolean().optional(),
});
export type SignedIn = z.infer<typeof signedInSchema>;

export const factorSummarySchema = z.object({
  kind: factorKindSchema,
  proved_at: z.string(),
  last_used_at: z.string().nullable(),
  phone_last_digits: z.string().nullable(),
});
export type FactorSummary = z.infer<typeof factorSummarySchema>;

/** A pending delayed recovery: when it started, and when it takes effect (FR-034). */
export const recoveryStatusSchema = z.object({ started_at: z.string(), effective_at: z.string() });
export type RecoveryStatus = z.infer<typeof recoveryStatusSchema>;

/** A new set of recovery codes, returned once (`POST /me/recovery-codes`). */
export const recoveryCodesSchema = z.object({ codes: z.array(z.string()).length(10) });

export const secondFactorOverviewSchema = z.object({
  factors: z.array(factorSummarySchema),
  recovery_codes_remaining: z.number(),
  recovery: recoveryStatusSchema.nullable(),
  enrollable: z.array(factorKindSchema),
});
export type SecondFactorOverview = z.infer<typeof secondFactorOverviewSchema>;

/** A sent code committed for delivery (`CodeSent`). Nothing is said about delivery. */
export const codeSentSchema = z.object({
  expires_in: z.number(),
  sends_remaining: z.number(),
});
export type CodeSent = z.infer<typeof codeSentSchema>;

export const pendingEnrollmentSchema = z.object({
  kind: factorKindSchema,
  expires_in: z.number(),
  totp_secret: z.string().nullable().optional(),
  totp_qr_svg: z.string().nullable().optional(),
  code_sent: z.boolean(),
});
export type PendingEnrollment = z.infer<typeof pendingEnrollmentSchema>;

export const factorActivatedSchema = z.object({
  overview: secondFactorOverviewSchema,
  sessions_ended: z.number(),
  recovery_codes: z.array(z.string()).nullable(),
});
export type FactorActivated = z.infer<typeof factorActivatedSchema>;

/**
 * Composition policy (FR-002, clarified 2026-07-29): minimum 8 characters with at
 * least one uppercase letter, one lowercase letter, one digit, and one symbol. The
 * upper bound mirrors the server's DoS control — Argon2id cost scales with length.
 *
 * Each rule is a separate refinement so the user is told the *specific* requirement
 * they have not met. Collapsing these into one regex would produce a single "invalid
 * password" against four independent rules, which is how people end up guessing their
 * way to `Password1!`.
 *
 * This mirrors the server but does not replace it: the breach-corpus screen only
 * exists server-side, so a password can pass every check here and still be refused as
 * compromised. That is expected — see `password_policy.py`.
 */
const SYMBOL_PATTERN = /[^A-Za-z0-9]/;

export const passwordSchema = z
  .string()
  .min(8, 'Use at least 8 characters.')
  .max(128, 'Passwords are limited to 128 characters.')
  .refine((v) => /[A-Z]/.test(v), 'Include at least one uppercase letter.')
  .refine((v) => /[a-z]/.test(v), 'Include at least one lowercase letter.')
  .refine((v) => /[0-9]/.test(v), 'Include at least one digit.')
  .refine((v) => SYMBOL_PATTERN.test(v), 'Include at least one symbol, such as ! ? @ or #.');

export const registerSchema = z.object({
  email: z.string().email('Enter a valid email address.').max(254),
  password: passwordSchema,
  display_name: z.string().max(100).optional(),
  organization_name: z.string().max(100).optional(),
});

export const loginSchema = z.object({
  email: z.string().email('Enter a valid email address.').max(254),
  password: z.string().min(1, 'Enter your password.').max(128),
});

// ── Account ───────────────────────────────────────────────────────────────────

export const currentUserSchema = z.object({
  id: z.string().uuid(),
  email: z.string().email(),
  display_name: z.string().nullable().optional(),
  status: z.enum(['pending_confirmation', 'active', 'suspended']),
  timezone: z.string(),
  last_login_at: z.string().nullable().optional(),
  created_at: z.string(),
  organization: z.object({
    id: z.string().uuid(),
    name: z.string(),
    slug: z.string(),
    // Only `owner` exists in Spec 001; further roles arrive in Spec 011.
    role: z.literal('owner'),
  }),
});
export type CurrentUser = z.infer<typeof currentUserSchema>;

export const sessionSummarySchema = z.object({
  id: z.string().uuid(),
  is_current: z.boolean(),
  device_description: z.string().nullable().optional(),
  approximate_location: z.string().nullable().optional(),
  auth_factors: z.array(z.string()).optional(),
  issued_at: z.string(),
  last_active_at: z.string(),
  expires_at: z.string(),
});
export type SessionSummary = z.infer<typeof sessionSummarySchema>;

export const securityActivitySchema = z.object({
  id: z.string().uuid(),
  action: z.string(),
  outcome: z.enum(['success', 'failure']),
  approximate_location: z.string().nullable().optional(),
  device_description: z.string().nullable().optional(),
  occurred_at: z.string(),
});
export type SecurityActivityEntry = z.infer<typeof securityActivitySchema>;

// ── Projects ──────────────────────────────────────────────────────────────────

export const projectSchema = z.object({
  id: z.string().uuid(),
  name: z.string(),
  description: z.string().nullable().optional(),
  status: z.enum(['active', 'archived']),
  archived_at: z.string().nullable().optional(),
  created_by: z
    .object({ id: z.string().uuid(), display_name: z.string().nullable().optional() })
    .optional(),
  created_at: z.string(),
  updated_at: z.string(),
});
export type Project = z.infer<typeof projectSchema>;

export const projectListSchema = z.object({
  items: z.array(projectSchema),
  next_cursor: z.string().nullable(),
  total_count: z.number(),
});

export const projectFormSchema = z.object({
  name: z.string().trim().min(1, 'Give the project a name.').max(120),
  description: z.string().max(2000).optional(),
});

// ── Dashboard ─────────────────────────────────────────────────────────────────

/**
 * A panel whose data source does not exist yet.
 *
 * Note there is **no count field** — deliberately. FR-023: rendering `0` for
 * findings would read as "no vulnerabilities found", a claim the platform has not
 * earned and cannot support. Absent capability and empty result are different
 * things and must look different.
 */
export const unavailablePanelSchema = z.object({
  state: z.literal('unavailable'),
  reason: z.literal('not_yet_implemented'),
  available_in: z.string().optional(),
});
export type UnavailablePanel = z.infer<typeof unavailablePanelSchema>;

/**
 * Spec 001's summary. `scans` is the Spec 004 shape, and it is declared beside the scan
 * schema it reuses in `services/dashboard.ts`; importing `services/scans` here would make
 * this module depend on the API layer that depends on it.
 */
export const dashboardSummaryBaseSchema = z.object({
  projects: z.object({
    state: z.literal('available'),
    total: z.number(),
    active: z.number(),
    archived: z.number(),
    recent: z.array(projectSchema),
  }),
  recent_activity: z.array(securityActivitySchema),
  findings: unavailablePanelSchema,
});
