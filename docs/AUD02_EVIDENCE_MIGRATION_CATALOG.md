# AUD-02 — evidence, exact V0.8 migration and catalog projection

Baseline main: 555384592cc586d1d1dac13b181bd10f3c3e82b9. Draft PR #11, Issue #10.
Prior AB head e0f79b5502d3ab73c6e8dccc39740c13e2e153fc: CI 47571624627 completed SUCCESS, 162 unittest tests expected from suite, historical release drills and browser smoke passed.

## Added
- audience_evidence.py: separate registered tours, explicitly reviewed participation references, and append-only purpose-specific marketing consent events with optimistic version. Source attribution never infers travel or consent. Opaque fixture evidence references are not real-world verification.
- Marketing eligibility is advisory and requires both existing explicit prospect permission and explicit purpose-specific grant, no current/historical refusal, current pilot scope. Revocation is terminal in this pilot. Service correspondence remains governed by existing CRM rules. No send capability: send_authorized always false. Legacy send routes have NOT been wired to this new check; do not activate for real promotional sending.
- 10 evidence tests: separation, replay, independent gates, revocation/CAS, global refusal/resume, role/flag/scope, validation and immutable evidence.
- tools/release_drill.py: exact baseline code extracted by Git SHA; populated V0.8 fixture (deals, payments, notes, templates, invitation, existing scenario and journal). Compare all original tables after additive migration; write synthetic attribution/onboarding/participation/consent/revocation; backup and restore, repeat migration and replay, FK/integrity checks, rollback only from untouched pre-upgrade snapshot. Prior release drill suite preserved. No production DB/Telegram.
- audience_catalog.py: supervisor-only offline read projection for mobile catalog; bounded pilot scope (500), pagination 30, search/name/ID/source, filters for sources, confirmed tours and consent; distinguish blocked vs revoked vs unknown; linked CRM profile indication; no evidence refs returned and never grants send permission.
- 4 catalog tests for access/read-only, filters, invalid input and bounded scope.

## Current gates
The exact migration/evidence candidate dccbba07ca2345a1f4de6d832808f520775a15ee passed unittest and release-drill steps of CI 47572771441 when checked. Catalog adds new code after that head; final combined CI must be checked separately. No production endpoint, automatic migration or UI wired. Mobile read-model is ready for integration review, not a finished mobile interface.

## Remaining
- Verify final exact head CI; review model and catalog query limits before runtime integration.
- Mobile catalog layout with search, source/tour/consent filters, status details and preview/apply; test 360/390px and authorization, no direct send control. Connect via explicit disabled-by-default API only after privacy/retention and migration review.
- Purpose-specific consent guard at actual promotional send boundary and explicit send authorization; manual service replies remain separate. No real-data authorization.
- Real-world evidence validation, correction/erasure/retention and localization policy: immutable synthetic journals are not production privacy design. Need controlled correction and deletion, not blind overwrite; no real contact import before gate.
- V08-QA live verification remains unexecuted; no Railway, Telegram settings, production data, merge or deploy.
