# CRM-BRIDGE-01 — architecture spike (synthetic only)
Status: prototype, no operational approval. No production deployment or migration.

## Evidence from main
- prospects.py: pre-bot prospects are keyed by integer target_id; target_ok requires bot.testers; supervisor-only; explicit permission gates invitations. Reuse these rules rather than bypassing them.
- core.py: deals.client_id references clients(id); one active deal per client/direction/product; change_stage uses role and expected version. Directions: tours, consultations, books, yoga, general.
- crm.py: signed Telegram initData or expiring CRM session; prospect operations already exist. A third-party bridge must not forge Telegram initData or inherit supervisor privileges by passing an actor ID in the body.
- webhook.py: CRM POST /crm/api. Keep existing route and Telegram authorization unchanged in this spike.
- docs/RELEASE_V08.md: closed pilot, real data and privacy/retention gates not resolved.
- Existing CI discovers root unittest tests. Actual live deployment and account capabilities not verified by this spike.

## ADR: canonical identity separate from Telegram routing
Choose a stable CRM person_id, workspace-scoped aliases with type and verification status; a verified Telegram numeric ID is a link to existing clients, not a required key and never fabricated. Telegram username is mutable and unverified, so exact normalized username is only a candidate, not proof of identity. Name-only and changed/recycled usernames require human resolution; never auto-merge by display name. Phone, if needed, canonical E.164 and unverified unless independently confirmed. Allow multiple interests per contact. Preserve existing client IDs, routes, consent/refusal and payments. No second production CRM; prototype tables are throwaway and must never be deployed as a shadow registry.

Two production options:
A. Migrate canonical person IDs into existing deal domain, with explicit verified mappings from clients/prospects and backward compatibility.
B. Transitional pre-bot leads referencing persons, shown in same CRM; reconcile with deals only after verified identity, atomically and without duplicates.
Prefer B as incremental route until migration rehearsal demonstrates A is safe; decide after audit of UI, payment/route invariants and historical DB. Never send or generate Telegram targets from unverified identity.

## Portable application boundary
MCP/other adapters -> authenticated, scoped service -> domain functions -> single authoritative CRM DB.
Proposed tools: find_contact, get_contact, record_interaction, list_followups. record_interaction is an atomic command (create/update contact + deal + observed outcome + manual next action), not a chain of independent HTTP writes. Future operations separated where needed. Readback by stable ID and receipt. API /bridge/v1 is a proposed route, not implemented. Do not expose SQL, arbitrary queries, raw Telegram tokens, delete/payment/send endpoints. Source adapter should be replaceable; avoid provider dependencies in the domain.

Input: opaque request_id, workspace-bound authenticated principal outside payload, exact identifier, display name, direction/product key, explicit expected versions (null only for create), outcome, followup date, minimally necessary note in later production version. Production must distinguish omitted fields from explicit clears. Server validates enumerations, date, limits and authorization. Receipt contains IDs, versions, interaction ID and resulting stage/due/permission; replay same request is stable; changed payload with same key conflicts. Use same key on timeout; new key is a new intent. Before update, read record, verify identity and versions. No silent overwrite on stale state. Historical interaction append and audit in same transaction. Production retention, redaction and deletion workflow need separate policy; do not log full transcripts or personal data in GitHub/CI.

Permission is separate from sales outcome: decline of a particular tour is not a global opt-out. Only explicit refusal of further contact triggers contact-wide suppression. An inferred sentiment must never grant consent. Unknown permission can support internal review only; manual followup is not authorization to contact. Prototype outcome 'declined' means explicit global opt-out ONLY; product refusal represented by deferred/note in the probe. Production must add separate explicit consent evidence and reason codes. Block sends, cancel future contact tasks on opt-out across all directions; preserve historical records. No outreach functionality in probe.

## Threats and release gates
1. Auth: short-lived, revocable dedicated credential/OAuth, audience and scope checks, workspace/owner binding server-side; initially supervisor-only. No secrets in prompts, source code, GitHub or browser storage. TLS; rate limit, request size, no payload logging, structured error codes.
2. Identity: manual ambiguity review, verified linking, uniqueness per workspace, transaction and CAS; no guessed IDs.
3. Atomicity: use one database transaction, idempotency receipts scoped to principal and operation, retention/replay semantics; test concurrent connections, lost response and crash recovery separately. Probe uses one in-memory connection and does NOT prove multi-process durability.
4. Privacy: approve legal basis, storage jurisdiction and retention before real data; minimize extracted info. Do not send full raw conversations if structured notes suffice.
5. Existing paths: no changes in this branch to webhook, bot, existing schema, UI or deployment. Migration/UI integration and restore rehearsals required later. Current CRM remains source of truth.
6. Plugin: Plugin Creator connected in chat; Sites MCP backend/tool not available in that context. No hosted plugin or actual transport tested. Do not claim end-to-end availability. Validate account capability with a harmless synthetic echo tool before exposing CRM.
7. Alternative transport: existing Gateway with restricted service identity may be evaluated; do not place real CRM data in GitHub issues/commits. A Google Sheet is not a recommended permanent second source of truth.

## Probe and verification
tools/crm_bridge_spike.py: SQLite :memory: only, synthetic allow-patterns, no network/production dependencies. Demonstrates atomic registration, idempotency, version checks, scoped reads, cross-workspace isolation, refusal and task cancellation. No real API authentication: principal is injected by tests. Username normalization is intentionally only a demonstration, not production identity resolution. Single-connection transactions, not load testing. No free-text messages, phone, linking, payments, terminal sales states, production migrations or UI; no date/time zone scheduling beyond ISO calendar date.
Run python -m unittest -v test_crm_bridge_spike and normal CI; do not label tests PASS unless executed and observed on exact commit.

## Next decision
After prototype review: CRM-BRIDGE-02 identity model + migration/design including consent and CRM display; CRM-BRIDGE-03 authenticated service and actual durable transaction tests; CRM-BRIDGE-04 adapter transport test on synthetic data. Only then consider controlled rollout after backup, restore, privacy and approval gates. No merge/deploy in CRM-BRIDGE-01.
