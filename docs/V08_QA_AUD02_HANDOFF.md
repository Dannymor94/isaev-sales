# V0.8 / AUD-02 — project handoff and closed pilot acceptance
Date: 2026-12-06. Baseline main: 555384592cc586d1d1dac13b181bd10f3c3e82b9.

## Evidence ledger
- PR #9 merged, exact main verified through GitHub. Post-merge CI 47564357488 succeeded (unittest, release drill, node syntax, Chromium smoke). Recorded counts: 138 unit tests, 4 viewport checks, 3 release drills.
- Owner reported one Railway replica, encrypted external backup, quiet test identities, V0.8 deployment and 6/6 basic CRM smoke: version, density, existing deals, contacts, conversation, absent assistant/constructor. See PR #9 comment 7445468371. Exact running SHA and current database contents not independently verified.
- Stable closed pilot only. No real customers, no automatic reminders or expanded tester allowlist. No credentials, real IDs, personal data or database dumps in GitHub evidence.
- Architecture: one CRM/SQLite master; Telegram forum topics and scoped replies; deterministic scenario graph with explicit approval, conservative rule-based intent, immutable graph versions, no autonomous sends or required LLM. Human communication uses respectful care, no pressure. Mobile first.
- Future roadmap: V0.8 acceptance; AUD-02 offline source attribution/import; V0.9 follow-up automation; V0.10 MAX; V0.11 Avito; V1.0 VPS, localization/operational review. Roadmap not deployment permission.

## V08-QA — ordered gates (NOT RUN unless evidence above)
Preflight (owner): verify Railway deployed SHA matches baseline, one replica, /health 200 after wake, fresh verified encrypted off-host snapshot, quiet approved testers A/B, supervisor and existing restricted operator if available, unrelated non-admin C. Verify SCENARIOS_ENABLED absent/0, STAFF_REMINDERS_ENABLED absent/0; do not broaden allowlists or change credentials. If missing roles/accounts, mark corresponding tests BLOCKED, never use actual customers. Record deal/payment/note/template counts and compare unchanged baseline where applicable.

Before enable:
- Q01 A and B send distinct harmless synthetic messages; distinct existing/new topics and deals, each message appears only in its correct thread.
- Q02 Explicit Reply to A's test message reaches A only; same for B. Cross-topic Reply to A's route from B's topic (only when UI permits safely) must not deliver. An ordinary internal note must not send. Never test with real accounts.
- Q03 C /crm must not yield authorized CRM; direct Mini App without valid initData rejected. Existing restricted operator sees only assigned deal/profile and cannot access or mutate other deal via API; supervisor may see both by design. Shared forum membership is NOT confidentiality.
- Q04 Compare previous deals/payments/notes/templates and repeat wake/login. Record PASS/FAIL/BLOCKED with anonymized evidence. No approval inferred from previous 6/6.

After Q01–Q04 and explicit owner enable approval: Railway Variables SCENARIOS_ENABLED=1; keep STAFF_REMINDERS_ENABLED=0. Apply one deployment, check health and exact SHA. Q05–Q12 only on synthetic pilot deals:
- Q05 Supervisor opens More → Конструктор сценариев → Создать базовый граф (or existing graph). Repeated seed does not duplicate/overwrite. Restricted operator cannot seed/edit/analytics.
- Q06 Open A's tours deal → Помощник · Кизинка. Unknown permission: attachment denied. Explicit consent with synthetic evidence via existing prospect registry; then attach latest version. B remains unaffected. No permission inferred from source.
- Q07 Preview begin; draft appears; preview does not change scenario or send. Confirm via Зафиксировать решение; one recorded transition, no message sent. Copy only if fresh and permitted; do not paste/send promotional drafts. Double approval/replay must not duplicate; use existing automated replay test evidence if UI does not expose replay and distinguish it from live.
- Q08 Classify synthetic phrases: «Пришлите программу» → program_requested; «Сколько стоит?» → question; «Я подумаю» → later; «Хочу поехать» → ready; «Возможно, хочу поехать» → unclear; «Больше не пишите» → declined. Classification alone must not change state or send.
- Q09 Open preview, then receive new inbound from same test client; old approval denied as stale. Unknown delivery and closed deal guards tested offline; do not induce production delivery fault. Record evidence separately.
- Q10 In constructor, create a draft next version, simulate allowed path and refusal/blocked path, publish only after validation on approved synthetic pilot; existing A instance remains pinned to prior graph, newly attached B uses latest. Published version immutable. Do not edit actual playbook for this test.
- Q11 Analytics supervisor only; aggregate counts reflect test transitions and graph version; no identities or message text. Approval count != delivery count.
- Q12 On test client A only, preview explicit decline (no side effects), confirm refusal (global stop). New draft/attach/invite blocked; no automatic messages; B unaffected. Do not reset refusal to continue testing.
- Q13 Disable SCENARIOS_ENABLED=0; verify assistant/constructor absent, API denied and baseline CRM works; reminders still off. Keep pilot disabled until explicit final decision. Preserve all pilot journals; no database reset.
- Q14 Record acceptance with exact runtime SHA, timestamps, role matrix, each PASS/FAIL/BLOCKED, failure details without personal data, observed delivery counts; fix and retest any failures. Use screenshots only redacted.
Rollback: disable scenario flag first on any safety regression. Do not restore over active SQLite. Preserve current snapshot, reconcile activity before restore, stop writers; no replay of unresolved delivery. No merge/deploy for AUD-02.

## AUD-02 scope
Issue #10 is source of requirements. First increment: additive source registry + immutable attribution of existing pilot prospects only, explicit offline gate, bounded CSV preview/apply, optimistic snapshot and idempotent batch. Not yet new-contact onboarding, CRM UI/API, tour participation proof, marketing send guard or Business integration. No runtime wiring until integration audit. Sources never convey consent; leave legacy permission, source, versions and invitations intact. Next increments: create prospects atomically with legacy guards, evidence and explicit permission handling; separately confirmed participation; API/UI behind off flag; verify migration/restore; future purpose-bound send guard; Business adapter synthetic fixtures; real imports only with explicit authorization and localization/privacy review.
