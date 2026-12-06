# AUD-02F/G — correction and scoped communication policy

Baseline V0.8 main 555384592cc586d1d1dac13b181bd10f3c3e82b9. Draft PR #11, Issue #10.

## Evidence
Prior exact candidate 3cc3e73e8fad09a9350e87c5349fa7ad80ebfc47: CI 47641256802 SUCCESS, 186 tests, existing release drills and browser smoke. Current package adds five unittest cases (191 total expected).

## Corrections
- Append-only participation retraction with required reviewed opaque evidence. Same retraction replay is read-only; conflicting evidence and re-confirmation rejected. Composite FK and immutable triggers (including REPLACE) preserved. Effective catalog and confirmed-tour filter exclude retracted rows; lifecycle inventory still counts both original and correction. Retraction does not change consent. Authenticated supervisor RPC and mobile correction control with explicit confirmation. No destructive erase or correction of other fields yet.
- Missing consent migration denies purpose consent rather than falling back to legacy permission.

## Communication boundary
- Offline flag only; production flag remains unavailable. All existing V0.8 behavior with flag off preserved. With flag on, audience_policy derives effective tour marketing permission from current legacy explicit grant, current purpose-specific grant, tester scope, no global/historical refusal, and no revocation. No consent inferred from import or participation.
- Existing forum /send is untyped; disabled while pilot active before provider delivery, even with marketing consent. No promotional sending route added. Existing scoped reply only permitted to exact current inbound reply queue item in pilot, preserving existing global stop, ownership, unresolved-delivery and route checks. After reply, old route cannot be reused. Reply semantics/content are not automatically classified; operators must not use a service reply as marketing.
- Existing manual invitation preparation, presentation and sent-recording require explicit tour-marketing consent in pilot. Other invitation purposes are disabled until modeled. Previously copied text/links cannot be recalled; a customer-initiated existing link redemption remains governed by legacy identity and stop controls. No external send performed.
- Scenario attach, snapshot/preview, approval (fresh fingerprint), status used by copy-time recheck use effective purpose permission. Revocation invalidates stale promotional preview and disables new draft; old approval replay returns historical receipt only. Purpose-specific revoke does not mutate global contact restrictions or service eligibility.
- Test actual Bot.handle with stub transport: untyped initiative denied, current scoped service reply allowed after marketing revocation, stale reply denied, legacy flag-off /send preserved; invitation grant/revoke; scenario stale preview. Additional API correction test.
- Intermediate CI 47642801385 FAIL: prior onboarding fixture attempted to prepare a legacy invitation after enabling new guard and before consent migration; changed fixture to prepare before activation, plus guard fail-closed when migration missing. Final CI must be checked on latest HEAD.

## Remaining blockers / decision record
- Actual retention/erasure and correction of name/source/other data remain unimplemented; lifecycle inventory is incomplete. Shared batch payload digests, immutable evidence, financial retention, unstructured text, external Telegram copies, and backup restore suppression require approved maintenance design. No ad hoc deletion of actual data. Proposed 90-day review not an approved legal or technical retention period.
- Legacy manual follow-up/template and invitation clipboard surfaces can expose previously read text. No external Telegram DM control, no ability to infer purpose from free text or revoke already copied data. Before real-data release, classify each promotional workflow, revalidate server-side at copy/delivery, and prohibit manual bypass by operator policy. Do not equate pilot safeguards with complete marketing compliance. No promotional provider operation enabled.
- Consolidated review, mobile UX regression for correction control, exact-head CI and actual V08-QA remain required. No runtime enable, Railway change, real data import, merge, or deploy.
