# AI Recon Engine

An AI-powered reconnaissance and attack-surface management platform, built incrementally with
[Spec Kit](https://github.com/github/spec-kit).

> ⚠️ **Authorized use only.** This platform executes active reconnaissance against third-party
> infrastructure. Scanning a target you are not authorized to test is unlawful in most
> jurisdictions. Target authorization is enforced in code, not policy — see Principle II of the
> [project constitution](.specify/memory/constitution.md).

## Getting started

**[`specs/001-project-foundation/quickstart.md`](specs/001-project-foundation/quickstart.md) is
the authoritative setup path.** It takes you from an empty machine to a signed-in dashboard and
includes nine validation scenarios that prove the foundation works.

The short version:

```bash
cp .env.example .env
make up        # PostgreSQL, Redis, and a local mail inbox on :8025
make migrate   # deliberately separate from `dev` — never runs at startup
make dev       # API on :8000
make dev-frontend  # UI on :5173
```

## Where things live

| Path | What |
|---|---|
| `plan.md` | The 13-phase development roadmap, including a UI design gate |
| `.specify/memory/constitution.md` | Governance — supersedes all other practice |
| `specs/001-project-foundation/` | Current specification, plan, design, and tasks |
| `backend/` | FastAPI service, migrations, tests |
| `frontend/` | React + TypeScript dashboard |
| `docs/operations.md` | Operational runbook |

## Current status

**Spec 001 — Project Foundation.** Accounts, authentication, organizations as the tenant
boundary, projects, dashboard, and the operational spine. The next step is the UI Design
Foundation gate; no scanning capability exists yet. Targets still arrive in Spec 003 and scan
execution in Spec 004.

## Development

Every change goes through the Spec Kit workflow — `/speckit-specify` → `/speckit-plan` →
`/speckit-tasks` → `/speckit-implement` — and must pass the constitution gates before merge.
Tests are mandatory and risk-tiered: test-first for authentication, authorization, and tenant
scoping; ≥80% coverage on both `backend/src` and `frontend/src`.

```bash
make test           # everything
make test-security  # cross-tenant isolation — must report zero failures
make lint typecheck
```
