# AUD-02A review and AUD-02B offline onboarding

Baseline: V0.8 main 555384592cc586d1d1dac13b181bd10f3c3e82b9. Draft PR #11, Issue #10.

## Evidence and review
- Exact initial A head d4d2731b36ece7ff1173183e7a625e4a85603c4d: CI 47570949043 PASS. Logs: 150 unittest tests, three historical release drills, four browser widths (360/390/768/1440) and unauthorized UI PASS.
- AUD-R01 (major before runtime wiring): SQLite INSERT OR REPLACE can bypass DELETE triggers when recursive_triggers=OFF. Added conflict-aware BEFORE INSERT triggers on all provenance tables; legitimate idempotent API retries explicitly avoid duplicate writes. Regression covers all four tables with recursive triggers off.
- AUD-R02 (integration requirement): no nested commit between prospect, attribution, evidence and batch. Extracted legacy create_in_transaction; original create wrapper still owns its transaction, calls same checks. New onboarding holds one BEGIN IMMEDIATE and aborts whole batch on error.
- Foreign key enforcement checked at audience transaction boundary. No production authorization from offline results. Historical release drills are not an exact V0.8 -> AUD migration drill; latter remains required before runtime wiring.

## AUD-02B contract
- Strict UTF-8 bounded CSV: target_id,name,source_id,direction,evidence_ref. At most 100 unique IDs / 32768 bytes. Explicitly registered source required. Evidence reference is an opaque fixture identifier, NOT verification of travel, permission or real-world processing basis.
- Supervisor + tester allowlist + explicitly true in-memory offline flag. Preview is read-only, deterministic fingerprint binds actor, normalized payload and registered source. Apply rechecks in a single transaction; replay uses actor, payload and fingerprint; conflicting batch key fails.
- New-only operation rejects existing prospect/client/profile/invitation, current or historical refusal, unknown source, invalid input and out-of-scope identity. Existing identities go to separate attribution or manual reconciliation, never merge by name. New prospect permission remains unknown. No deals, invitations, outbox records or Telegram calls caused by onboarding.
- Existing legacy source remains preserved; source label of a new contact is written through canonical prospect creation. Multiple sources for existing prospects through AUD-02A.
- 12 new tests added for B (new-only, rollback, replay, scope, historic refusal, existing clients/invitations, same-name distinct IDs, invalid CSV, SQLite REPLACE and migration repeat). Fixture for resume uses client identity per existing rule. Final B CI must be checked on exact final HEAD, not the initial green A head.
- Still offline: no application migration invocation, endpoint, user interface, provider or real import. No changes to Railway flags, bot or production data.

## Open release gates
1. Exact V0.8 populated DB migration + offline backup/restore and old-release compatibility; check legacy records, FK integrity, source history, no transport.
2. Separately confirmed participation, explicit purpose-specific marketing permission and revocation enforcement at real send boundary. Evidence reference alone is insufficient; no new consent from import.
3. Data minimization, access, retention/deletion policy and ability to erase personal data: immutable pilot journals are not suitable for real data without an approved redaction/deletion approach; no real-data release.
4. Supervisor-only mobile catalog, source filters, bounded preview/apply and explicit offline/disabled feature gate; no UI wiring until integration audit.
5. Existing V08-QA live gates remain NOT RUN (see V08_QA_AUD02_HANDOFF.md).
6. Telegram Business adapter and real provider integration separate; no group scraping or unsolicited outreach. Real imports only after authorization and privacy/localization review.
