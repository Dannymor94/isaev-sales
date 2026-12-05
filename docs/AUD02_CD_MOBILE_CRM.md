# AUD-02C/D — mobile catalog and offline CRM integration

Baseline: main V0.8, PR #11 (draft), Issue #10. No production authorization.

## Implemented
- Existing Contacts screen contains a collapsible Audience panel for supervisors; no new bottom navigation item. Feature hidden by default. Search and source, confirmed tour and marketing consent filters; pagination; separate source, participation and legacy/purpose consent labels; existing CRM profile navigation. No sending control.
- Source registration and two CSV workflows: existing prospect attribution or new prospect registration. Explicit server preview, invalidation on input/mode change, confirmation dialog, random batch key and bound fingerprint; no write on preview or canceled confirmation. Server revalidates scope, state and fingerprint in a transaction. No automatic retry on lost response. CSV pasted into textarea, not uploaded as a local file; no persistent CSV storage in browser.
- CRM dispatch adapter uses existing signed Telegram/session authentication and checks supervisor + explicit in-memory offline flag for every operation. No environment flag, startup migration or production enable path. No new provider calls or automated sends.
- HTTP request cap remains 131072 bytes; only audience_preview and audience_apply join existing explicitly listed larger-request operations. Inner CSV cap 32768 UTF-8 bytes and 100 rows remains enforced; all other ordinary CRM operations retain 16384-byte envelope cap. Existing authorization/no-store response contract preserved.

## Tests and evidence
- Previous catalog candidate 0c3e976e631ea26d554e8dee56d468cc6dcc7da8: CI 47572914377 success.
- Candidate dc3609b4392e7705a68c1691c3bc6a0f7b6e9b6c: CI 47573537204 success. Six real dispatch tests: default deny, session/scope, preview/replay, stale payload/new contact, disable, no send operation. Existing browser checks extended on 360/390/768/1440: off by default, catalog and filters, changed CSV invalidation, cancel/confirm, profile navigation, flag disable and auth loss cleanup. Browser uses synthetic mocked RPC, not live Telegram. Actual backend tested separately.
- Transport follow-up candidate 452d4840d9eaae05ec50a8f72d5eb1a816d89ef5: added real loopback HTTP test for valid large escaped CSV, auth denial, bounded payload and ordinary request cap. CI 47573642515 / 47573638558 in progress when documented; do not infer pass from preceding head.
- Existing historical migration and exact V0.8→AUD-02 offline migration drill retained. Production data never read or modified.

## Release blockers / next work
1. Final exact-head CI and independent consolidated review; no merge or deploy authorized.
2. Policy and implementation of correction, deletion, retention, access/audit and backup expiration for real personal data. Current immutable synthetic evidence model is not a production-ready privacy solution.
3. No new consent recording UI or tour evidence review UI yet; existing evidence model is offline. No real data import until authorized processing and verified provenance.
4. Existing legacy promotional pathways are not yet bound to new purpose-specific consent. Add explicit purpose and check at actual promotional delivery boundary, including revocation/replay; preserve ordinary service replies. No automated marketing or external outreach.
5. Controlled runtime integration/migrations and allowlisted closed-pilot acceptance require separate approval and actual V08-QA gates. Existing V0.8 stable remains unchanged.
