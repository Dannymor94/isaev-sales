# AUD-QA — consolidated review of AUD-02 candidate

Baseline main V0.8 555384592cc586d1d1dac13b181bd10f3c3e82b9. Draft PR #11, Issue #10. Review is by implementing agent, not independent QA. Synthetic/offline only.

## Findings and remediation
| ID | Severity | Finding | Resolution |
|---|---|---|---|
| QA-01 | P1 | Release drill asserted pre-revocation effective state after restore | Assert stopped effective state, preserved introduced stored state and immutable history; also check restored revocation before UI activation |
| QA-02 | P0 for pilot | UI flag off / restart reverted to permissive V0.8 communication rules despite migrated consent records | Restrictive policy now persists when audience_consent_events table exists, or explicit in-memory flag is true. Applies to bot delivery, invitation, scenario and follow-up paths; unmigrated baseline unchanged |
| QA-03 | P1 | Untyped follow-up drafts could remain copyable, saved or marked sent | Redact draft text in deal/profile projection, disable due count, block save/sent-record, permit cancellation. Existing drafts retained until explicit cancel |
| QA-04 | P1 | Invitation registry preloaded personalized link and text; stale copy could bypass current consent | Restricted registry only exposes copy_available, not text or URL; invite_copy rechecks authenticated supervisor, target, version, state, stored purpose, current consent and global refusal. No automatic sends. Existing invitation direction checked on re-prepare |
| QA-05 | P1 | Historical refusal checked in new onboarding but not existing-source attribution | Reject attribution for current or historical refusal |
| QA-06 | P2 | Participation correction had no browser test | Four-width synthetic test covers retraction, removal from effective view and prevention of accidental re-confirmation |
| QA-07 | P1/open | Unstructured text, generic template administration, previously read/copied content and personal Telegram DMs cannot be fully controlled by CRM | Restricted quick templates and generic Kizinka playbook omitted from normal use. Admin template authoring remains; no claims of external enforcement. Operator policy and separate review required |
| QA-08 | P0/open | Complete real-data lifecycle/erasure and backup restore suppression not implemented | Inventory and participation correction are present, destructive deletion deliberately not built before approved retention/hold and external-copy design |
| QA-09 | P0/open | Production activation/migration, V08-QA and real-data authorization not proven | Keep draft and offline. No runtime switch or startup migration. Need explicitly approved test environment and independent acceptance |

## Important architecture decision
The consent schema itself marks a restricted pilot database. Migrating a V0.8 database is therefore a behavior change even with the catalog hidden; do not run migration on the working bot. Disable UI to stop catalog access, not to reopen communications. Never restore an old unpatched binary against a migrated database with live transport; quarantine and reconcile first. Unmigrated V0.8 database retains previous behavior. This is a conservative developer decision, not an approved production rollout.

## Verification
- Prior 6a8fa82: 191 unit tests passed, CI 47642934010 failed release drill (QA-01).
- a919f4852dd8bde8e29322e0b5304db8a2d062dd: CI 47643783190 SUCCESS; 193 tests, all four historical/exact baseline release drills, 360/390/768/1440 browser checks and unauthenticated UI. Includes restart policy, frozen draft tests and retraction browser coverage.
- Later commits introduce fresh invitation copy RPC, restricted template projection and browser visibility checks. New exact-head CI required; previous green result does not certify these later changes. Tests use synthetic provider stubs; no real Telegram or Railway.
- Remaining risk: service reply classification uses current inbound scope, not semantic interpretation; never substitute promotional text in service reply. No new marketing transport. Manual copy may still outlive consent. Scope of this review is implementation inspection and targeted regressions, not formal security certification.

## Verdict
Offline development GO; release / merge / deploy NO-GO. Need final CI, independent review, approved retention and erasure plan, scoped test acceptance, and rollback/restore gates. Do not import real contact records. Working V0.8 untouched.
