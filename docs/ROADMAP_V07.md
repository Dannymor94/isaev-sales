# Roadmap after V0.6 (2026-12-04)
Baseline main 036bc70, 83 tests, V0.6 UI and pre-release backup verified. Live end-to-end remains unverified.
## V0.6.1 reliability
- Candidate: global contact restriction, /stop and /resume, staff refusal, legacy decline migration; saved followups cancelled.
- Candidate: supervisor repair of uniquely confirmed topic creation crash window; ambiguous topic/card recovery remains blocked.
- Next: recoverable UI errors, preserve drafts, health readiness and operational visibility.
- Live two-client test: reply, internal messages, media, /send, pin, deep link, refusal, resume, wake and data preservation.
- Confirm backup cadence, encrypted off-volume copies, reminder availability, privacy and staff group access.
## V0.7 manager workspace
Prospects before bot join, explicit permission, source, manual touches; exact client profile with all deals, notes, chronological operational history, search/pagination; editable templates, controlled terminal-stage corrections, secure session extension, faster UI. Kizinka first-contact and followup scripts grounded in approved program/prices/availability; site and bot links; respectful opt-out.
## V0.8 deterministic graph
Versioned states, triggers, guards, draft actions, stop conditions, escalation; replay with synthetic inputs; no LLM required.
## V0.9 intent assistant
LLM only for intent classification and draft generation, validated deterministic transitions, low confidence goes to staff.
## V1.0
Metrics, website integration, MAX then Avito, controlled expansion.
Release gates: draft PR, CI, backup and verified deployment, live smoke. Production remains V0.6 until approval. No real customers or automatic outreach before explicit operational/privacy approval.

### V0.6.1 second candidate
- Evidence-only recovery of cards from exact confirmed topic creation + following confirmed card send. Ambiguous cases remain quarantined.
- Refusal ends old waiting items, invitations and drafts; resume does not revive them.
- Recoverable CRM error retains visible fields and in-memory followup text/date; all mutation controls lock until explicit refresh. Auth denial clears private data. No automatic replay. Other forms are not stored across refresh.
- Supervisor diagnostic counters and lightweight local DB readiness on /health. No provider calls; not a full external delivery check.

### V0.7 package 1
Manual pre-bot prospects, supervisor-only, allowlisted Telegram numeric ID, deduplicated record, explicit recorded consent, contact outcomes, last ten events, search/pagination. No network sends. Existing invitation workflow reused, identity-bound redemption; consent gate applies to existing invite_prepare. Refusal terminal for prospect outreach, shared contact restriction. Unknown numeric identities and real client import remain outside pilot. Exact client profile and full timeline next.
Client /stop and operator refusal also permanently close the pre-bot prospect permission, even if /resume later permits direct bot conversations. No implicit renewal of outreach consent.

### V0.7 package 2
Exact client directory independent of the capped deal registry, including profiles without deals. Search and pages. One client workspace shows accessible deals and total recorded payments, Telegram topic, owner, contact restriction, waiting status, supervisor-only pre-bot context, append-only notes and paged operational history. Profile ownership checked on every read/write; financial/deal history uses the same per-deal owner scope as CRM. No new message storage or sends. Historical rows without an inbox timestamp are not fabricated. Notes use profile version CAS. Next: templates, terminal corrections, session improvement and Kizinka content.

### V0.7 package 3
Editable shared response templates: supervisor-only create/edit/archive, version CAS, append-only change journal, seeded defaults once. Operators see active templates only. Explicit supervisor correction reopens terminal deal to working with required reason and audit; rejects duplicate active deal, preserves payment ledger, clears old tasks/drafts, uses current profile owner. Normal stage transition remains locked. No client sends. Session extension and Kizinka playbook next.

### V0.7 package 4
Fixed CSS hiding direct catalog detail summaries (browser failure in run 47374132049; existing assertion retained). CRM exchanges fresh signed Telegram initData (15-minute validation unchanged) for a random process-memory session, two-hour absolute lifetime, 30-minute idle expiry, role recheck each request, explicit logout; restart invalidates sessions. Hashes only on server, token only in JS memory, no localStorage/cookies, no silent fallback from invalid session; legacy API retains original signed-init-data contract. Four sessions/operator, 128 total. Manual Kizinka playbook: eight decision branches with editable drafts; no sends or invented live prices, dates or availability. Verify site and identity-bound invite links before use. Supervisor may save non-personal drafts as shared templates. Final audit and live pilot gates remain open.

### Consolidated audit candidate
103 tests and all four browser widths passed on 38164de. Audit fixes: refuse old and new contact tasks while blocked; conservatively quarantine legacy unknown client-target sends lacking update_context; reject recognizable identity-bound invitation codes in shared templates. Added exact V0.6 migration/backup/restore/rollback drill alongside V0.4 drill. No production data. Release gate requires new exact-HEAD CI, off-volume current backup, verified one instance and live two-account smoke. No merge or deploy authorized in this audit cycle.

### V0.7.1 live-pilot UX feedback
User screenshots confirm V0.7 Mini App loaded, client message delivered to existing topic, bot confirmed staff Reply. End-to-end recipient verification reported by user; reply to an older message correctly keeps newer enquiry waiting. Three local display-density presets (13/15/17 px), compact default, immediate switching via header Aa, local non-sensitive preference only, no database or provider changes. Separate hotfix PR; production unchanged until authorized merge. Real Telegram WebView zoom and second-client isolation still require live verification.
