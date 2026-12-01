# AI Recon Engine - Development Roadmap

## Overview

This document defines the long-term implementation roadmap for the AI Recon Engine project.

The project will be developed incrementally using **Spec-Driven Development (Spec Kit)**. Each specification represents a complete, independently deliverable feature that can be planned, implemented, tested, and reviewed before moving to the next phase.

---

# Phase 1 — Foundation

## Spec 001 - Project Foundation

### Objective

Build the core platform infrastructure required before implementing reconnaissance features.

### Features

- User Registration
- User Authentication
- User Profiles
- Project Management
- Dashboard
- Database Initialization
- Basic Settings
- Logging
- Health Check Endpoint

### Deliverable

Users can:

- Create an account
- Sign in
- Create projects
- Access their dashboard

---

# Phase 2 — UI Design Foundation

## Spec 002 - UI Design Foundation

### Objective

Define the product's calm, distinctive SaaS interface before target-management work expands the
number of screens.

### Features

- Light and dark appearance modes
- Mineral/cartographic visual language
- Reusable design system and component patterns
- Responsive layouts for current and future workflows
- Accessibility and data-density rules
- High-fidelity design handoff for the foundation, targets, scans, findings, and reports

### Deliverable

An approved design handoff that can be implemented consistently, without AI, chatbot,
neon-hacker, or terminal-emulator visual motifs. This is a design gate; Target Management
remains Spec 003.

---

# Phase 3 — Target Management & Authorization

## Spec 003 - Target Management

### Objective

Allow users to manage reconnaissance targets.

The exact scope and implementation details for this phase remain defined by
`specs/003-target-management/spec.md`; this roadmap update does not modify or replace that
specification.

### Features

- Add Domain
- Add IP Address
- Add CIDR Range (Optional)
- Edit Target
- Delete Target
- Target Validation
- Target Metadata

### Deliverable

Users can organize and manage all scan targets.

---

# Phase 4 — Recon Orchestration

## Spec 004 - Scan Engine

### Objective

Build the workflow and job-lifecycle foundation that coordinates authorized reconnaissance work.
This phase consumes the target eligibility decision from Spec 003; it does not redefine Spec 003.

### Features

- Create Scan
- Scan Queue
- Worker System
- Scan Lifecycle
- Status Tracking
- Retry Failed Jobs
- Cancel Running Scan
- Scan History
- Correlation IDs and audit context across asynchronous jobs

### Deliverable

Users can launch authorized reconnaissance jobs that execute asynchronously with observable
state transitions.

---

# Phase 5 — Multi-Factor Authentication

## Spec 005 - Multi-Factor Authentication

### Objective

Give accounts a second factor before the platform holds real customer data. Spec 001 left the
door open on purpose (FR-035, the `auth_factors` column on sessions); this specification owns
walking through it. It is scheduled ahead of the recon pipeline because the pipeline is what
starts producing customer data.

### Features

- Second-factor enrollment and removal
- Second-factor challenge at sign-in
- Recovery codes
- Recording the factors used on each session (`auth_factors`)
- Audit and security-notification coverage for factor changes

### Deliverable

Users can protect their account with a second factor, and every session records the factors
it was established with.

---

# Phase 6 — Scanner Execution & Recon Pipeline

## Spec 006 - HexStrike Execution Backend

### Objective

Execute reconnaissance and web-security tooling through **HexStrike AI** (MIT-licensed) as an
isolated execution backend, instead of through first-party per-tool adapters. The platform's
scan engine (Spec 004) keeps the job lifecycle; HexStrike provides the tool catalog and
intelligent tool selection. Every dispatch stays behind the Spec 003 authorization, denylist,
and eligibility rules, and HexStrike — which performs no authorization of its own — is reachable
only by the platform and never exposed to the internet.

> This supersedes the earlier adapter-based Spec 006 (subfinder/httpx/dnsx/naabu/katana/nuclei
> run as six first-party adapters). The decision to integrate HexStrike rather than build and
> maintain each adapter was made 2026-12-01.

### v1 Scope

HexStrike is deployed whole, and its **full named-tool catalog** is available — reconnaissance,
web, network, cloud, and binary/exploitation tooling — each dispatch gated by Spec 003. This
includes:

- Reconnaissance workflows (subdomain, host liveness, DNS, related discovery)
- Web-vulnerability workflows using HexStrike's intelligence tool-selection
- Burp Suite bridge (proxy integration) for authorized web scans
- Metasploit MSFVenom payload generation for authorized engagements
- Binary/exploitation tooling (angr, pwntools, ROP tooling, debuggers) as gated named tools
- Normalization of results into the platform's evidence/observation model

### Explicitly Deferred (one capability only)

- The free-form **arbitrary-command** endpoint (`/api/command`) and any fully-unattended
  autonomous mode built on it. A free-form command exposes no structured target, so the dispatch
  layer cannot enforce the constitution's denylist on it (Principle II). Deferred to a later phase
  that adds command inspection and target extraction.

### Pipeline

```text
Eligible Target  (Spec 003 basis + denylist + rate limits)
    ↓
Recon Orchestrator  (Spec 004 job lifecycle)
    ↓
HexStrike Execution Backend  (isolated host, full tool catalog minus the free-form command path)
    ↓
Normalize Results
    ↓
Store Evidence and Observations
```

### Deliverable

An end-to-end, retryable reconnaissance and web-assessment pipeline that executes on an isolated
HexStrike backend behind the platform's authorization gate, with Burp and MSFVenom bridges, and
the dangerous surface area of the backend left unexposed.

---

# Phase 7 — Results & Findings

## Spec 007 - Results Engine

### Objective

Collect, normalize, store, search, and visualize reconnaissance results and security findings.

### Features

- Assets
- Findings
- Technologies
- Open Ports
- Vulnerabilities
- HTTP Information
- Screenshots and evidence references
- Search, filtering, and sorting
- Result provenance and scan history

### Deliverable

A professional results workspace that makes collected reconnaissance data understandable and
traceable to the scan that produced it.

---

# Phase 8 — AI Orchestrator

## Spec 008 - AI Analysis

### Objective

Add a model-agnostic AI orchestration layer that analyzes results while keeping human approval
for critical decisions.

### Features

- Model router
- Recon Lead
- Asset Analyst
- Scanner Manager
- Finding Validator
- Executive Summary
- Risk Prioritization
- Duplicate Detection
- Recommended Next Steps

### Deliverable

An AI-assisted analysis workflow that explains findings and recommendations without coupling the
platform to one model provider.

---

# Phase 9 — Knowledge Graph

### Objective

Represent relationships, history, and memory across targets, assets, scans, observations, and
findings.

### Deliverable

A traceable relationship layer that enriches search, analysis, and historical attack-surface
understanding.

---

# Phase 10 — Native Recon Engines

### Objective

Introduce first-party reconnaissance engines for capabilities that require tighter control,
performance, or deeper platform coupling than external tools provide.

### Deliverable

Native engines that use the same orchestration, authorization, isolation, and result contracts
as external scanners.

---

# Phase 11 — Reporting

## Spec 009 - Reporting

### Objective

Generate professional security reports from verified results, findings, evidence, and AI analysis.

### Features

- Markdown Reports
- HTML Reports
- PDF Reports
- Executive Summary
- Technical Details
- Export Options

### Deliverable

Professional reports suitable for client engagements and internal security operations.

---

# Phase 12 — Continuous Monitoring & Automation

## Spec 010 - Continuous Monitoring

### Objective

Continuously monitor authorized targets for changes and trigger controlled follow-up workflows.

### Features

- Scheduled Scans
- New Subdomain Detection
- Technology Changes
- New Open Ports
- DNS Changes
- Asset Monitoring
- Alert Notifications
- Automation run history and failure handling

### Deliverable

Continuous attack-surface monitoring with auditable, repeatable automation.

---

# Development Flow

```text
001 Foundation
        ↓
002 UI Design Foundation
        ↓
003 Target Management & Authorization
        ↓
004 Recon Orchestration
        ↓
005 Multi-Factor Authentication
        ↓
006 Scanner Execution & Recon Pipeline
        ↓
007 Results & Findings
        ↓
008 AI Orchestrator
        ↓
009 Knowledge Graph
        ↓
010 Native Recon Engines
        ↓
011 Reporting
        ↓
012 Continuous Monitoring & Automation
```

---

# Development Principles

- Build incrementally.
- Complete one specification before starting the next.
- Every specification must be independently testable.
- Every phase should produce a working, deployable increment.
- Avoid implementing future features before the current specification is complete.
- Maintain backward compatibility whenever possible.
- Prioritize maintainability, scalability, security, and observability throughout development.

---

# Long-Term Vision

The AI Recon Engine aims to evolve from a reconnaissance automation platform into a comprehensive
AI-powered Attack Surface Management (ASM) solution for individual researchers and penetration
testing workflows, while preserving the modular architecture needed for future growth.
