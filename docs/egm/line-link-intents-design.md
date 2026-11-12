# Private LINE link requests

* **Author:** Codex, implementation agent
* **Status:** Proposed engineering design; not human-approved EGM draft
* **Date:** 2026-11-13

## Overview

A valid LINE signature proves the provider sent an event. It does not prove that an application member asked to link that account or group. This increment stores a private, short-lived request and an observed candidate. A later step must confirm it before activation.

The document structure follows the EGM reference template. The interactive draft workflow was left before approval gates because the user has requested continuous implementation. No gate, author architecture choice, or full Goldfish review is claimed as completed.

## The Problem

Members may read each other's screening settings. They must not see or change each other's LINE links. Replayed messages and stolen group codes must not replace a candidate or bind a different actor. A process restart must not erase code expiry or replay records.

## Goals

- Give an authenticated member a random code once; keep only its hash.
- Keep candidate state private, expire after fifteen minutes, and allow cancellation.
- Accept a group candidate only from the member's already verified LINE actor for this bot.
- Store each accepted event once and reject conflicting reuse without partial writes.

## Non-Goals

This increment does not activate identities or destinations, accept public HTTP callbacks, send messages, or implement password reauthentication. Model fixtures are not evidence of a real LINE link.

## Open Questions

The real channel and hosted callback are not configured. The user confirmed no channel exists and needs setup steps; this does not block local work. A later increment must define fresh reauthentication, bounded failures, explicit confirmation, revocation and delivery subscriptions.

## Critical User Journeys

**Given** an active member and bot configuration, **when** they request a code, **then** they receive a private ticket and only a hash is saved. Another member, including staff, cannot read or cancel it.

**Given** a group request and verified identity, **when** a signed event has the same actor and bot, **then** a pending candidate and receipt are saved. A wrong actor cannot consume the code. No identity is activated.

**Given** an accepted event, **when** it is delivered again, **then** its receipt is reused. Conflicting content for the same event ID rolls back the batch.

## Technical Plan

```mermaid
flowchart LR
 M[Authenticated member] --> I[Private hashed request]
 L[Raw LINE event] --> V[Signature and bot check]
 V --> C[Code, owner and actor checks]
 I --> C
 C --> P[Pending candidate and receipt]
 P -. later .-> A[Reauthenticate and confirm]
```

Use relational records for identity evidence, requests and receipts in the existing Django database. Identity evidence has a verification time and revocation time. This increment provides no service that sets a verification time. Group requests capture that identity record and check its owner, bot and active state again at claim time.

Codes use 24 random bytes encoded as 32 URL-safe characters. Requests expire on the server clock; provider timestamps are audit data rather than a substitute clock. Lock the member before the request, then recheck expiry and state at the conditional write. Save the receipt in the same transaction. Receipts store a hash of binding fields, not the raw code or entire message.

## Alternatives Considered

**Memory-only requests:** simple, but restarts lose expiry and replay protection. The implementation agent did not select it because the database already provides durable state.

**Self-contained signed tokens:** reduce one lookup but still need a durable consumed-token record for single use. They add another signing format and key lifecycle without removing this requirement.

**A generic JSON connection blob:** flexible but hides uniqueness and state constraints from the database. Three small records make owner and replay rules explicit. These are engineering choices, not options selected by the user through EGM gates.

## Non-Functional Requirements

Do not log raw codes, source messages, channel secrets or private identifiers. Public screening serializers remain unchanged. A database operator remains privileged; this design does not claim at-rest encryption or hosting controls that have not been configured. Rate-limit code creation to five per member per minute. Database contention returns a controlled retryable conflict, not a second claim.

## Detailed Implementation Plan

- Create `src/daily_stock_report/webapp/line_models.py` for the three records; import them from `models.py` so Django registers them. Generate migration `0003` for constraints and indexes.
- Create `line_services.py` for create/read/cancel and signed intake; return explicit frozen ticket/state/count objects.
- Extend `src/daily_stock_report/integrations/line.py` with a public configuration check, shared by signature verification and the service.
- Add disabled LINE defaults to `settings/base.py`, explicit environment reads to `settings/dev.py` and `settings/production.py`; keep tests isolated.
- Update `services.py` to classify extended SQLite busy/locked codes without message matching.
- Add `tests/test_line_link_intents.py`; cover ownership, hashes, expiry, replacement, actor evidence, replay, rollback, database constraints and retryable contention.
- Update `README.md`, `docs/development-status.md` and `specs/017-private-line-link-intents/` with actual checks and remaining activation work.

## Verification Plan

Run the new service cases, existing LINE signature cases and the full project check. Check migration drift, build both distributions and apply the additive migration to the private local development database. Only claim SQLite evidence, not a live PostgreSQL, LINE or cloud test. Review the stored fields and returned objects for accidental sharing.

## Additional Resources

[Confirmed notification choices](../decisions/2026-11-12-notification-destinations.md), [signature boundary](../../specs/016-line-webhook-verification/contracts/line-events.md), [service contract](../../specs/017-private-line-link-intents/contracts/line-intents.md).
