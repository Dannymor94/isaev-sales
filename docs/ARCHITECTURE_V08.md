# V0.8 architecture spike — deterministic scenario assistant

Baseline: main V0.7.1 (03fa774). This branch is offline only; not imported by the bot, not packaged into Docker, no production changes.

## Decision
Reuse existing Python/SQLite/CRM, consent restrictions, profiles, deal ownership, outbox evidence, templates and Kizinka playbook. Separate conversation state from commercial deal stage. Explicit typed event selection by staff initially; classifier later. No LLM required for V0.8 foundation.

OSS review (2026-12-04): pytransitions (MIT, https://github.com/pytransitions/transitions) provides lightweight FSMs and nested states; python-statemachine (MIT, https://github.com/fgmacedo/python-statemachine) provides guards/statecharts; bpmn-js (https://bpmn.io/toolkit/bpmn-js/) is a visual BPMN renderer/modeler under bpmn.io license, not a workflow execution engine. None supplies our authoritative consent, ownership, approval, durable idempotency, or delivery semantics. For this bounded flat offline spike, use standard library pure functions; reassess pytransitions/python-statemachine if hierarchy/parallel states become necessary. Visual editor first uses a small form/table representation; reassess visual library and license before adopting. No dependencies installed or benchmarked.

## Contract
Versioned JSON graph schema, stable graph ID, immutable version/hash, initial/terminal states, typed events, unique (source,event) edge, fixed template key. No executable expressions, arbitrary actions or external URLs from graph definitions. Pure propose() yields draft/review/stop; never mutates CRM or sends. Refusal and terminal state are hard stops, unknown outbound and closed deal require review, absent consent requires review, unknown event classification -> unclear. Graph validation rejects unknown references, duplicates, unreachable states and forbidden terminal transitions. Synthetic simulate() advances as if manager confirmed; it is not production approval.

## Next implementation packages
1. Persistence: immutable published graph versions with draft/edit/publish lifecycle; instance per exact client+deal, pinned hash, version CAS, append-only transition journal. DB transaction: exact actor/profile/deal ownership, authoritative consent/contact block, unknown outbox, current source event, expected version; recheck all on approve. No cross-deal sharing or silent migration. Explicit stop event writes existing contact restriction only after authorized human confirmation. Replay keyed by event/idempotency token; conflicting reuse rejected. No raw message storage introduced.
2. Manager workspace: recommendation tied to exact deal and source event; display reasoning, graph version, editable draft using existing verified playbook; draft approval distinct from delivery; stale approval fails closed. Link to exact Telegram topic. No sending from engine; manual Reply or /send only. Existing queue semantics remain.
3. Constructor: supervisor-only draft editor (nodes/edges/guards/template refs); validation and simulation before publish; no custom code; version pinning, rollback by new version, existing sessions unchanged. Use current CRM HTML/JS first.
4. Deterministic intent rules: conservative multi-intent/negation; no state changes based on raw classifier guess; uncertain cases routed to staff. LLM deferred to separately reviewed opt-in, minimized text, validated intent enum only, no access to transport or credentials.
5. Analytics: aggregate event counts, no extra private message retention; no misleading claims about sent/converted from drafts.

## Risks/gates
- Refusal wins over convenience. /resume never revives stopped pre-bot consent. A fresh explicit authorized workflow is needed.
- Graph recommendation cannot claim room availability, current price, booking, or payment; manager verifies actual conditions.
- One active instance per exact deal, current ownership and restriction checked every request; enforce CAS and deduplication under SQLite transaction.
- No automatic outreach, reminders, provider calls, real data or deployment in spike.
- Before any future transport automation: live two-account smoke, fault injection, external backup, privacy/retention, explicit release approval.
- Test command: python -m unittest -v test_scenario_spike; offline replay: python scenario_spike.py.

## Package 2 — persistence candidate
Added offline scenario_store.py and seven synthetic SQLite tests. Immutable published graph definitions, draft revision CAS and latest-version attach, graph hash pinned per tours deal, exact deal/profile scope, prospect permission required, refusal epoch, unknown-send guard, optional current inbound source ID, stale preview fingerprint includes actor/instance/deal/profile versions and latest inbound plus current guards. BEGIN IMMEDIATE wraps approval, journal and explicit refusal; request key replay never sends or reapplies, source ID may be reconsidered after review but advances at most once per deal. Review is recorded without advancing state (version still increments). History cursor pagination. No raw messages or personal draft text stored. First prototype supports only Kizinka and existing granted prospect consent; no auto-attach, no workflow restart, no production route or migration yet. Manual events without inbound IDs are human assertions, not proof of sending. Next integrate guarded APIs and UI behind disabled-by-default feature flag, and add release drill from V0.7.1. No deployment until audit and authorization.
