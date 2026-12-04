# V0.7 release gates — consolidated audit (2026-12-04)
Baseline main V0.6 036bc70. Candidate branch feature/manager-v07 includes feature/stable-v061. Do not separately deploy V0.6.1 and V0.7. Exact candidate CI required after audit fixes; merge a single PR targeting main after authorization. Confirm ancestry and exact tested head. Do not assume a stacked PR targets main.
## Before merge
- Existing V0.6 live check remains incomplete. Quiet test users and manager, one Railway replica, existing volume, STAFF_REMINDERS_ENABLED off. No real client onboarding.
- Make fresh SQLite snapshot using /app/backup.py; verify server/local SHA256 and integrity, encrypted off-volume copy using railway service files download (verified transfer method on prior release). Compare current database with snapshot before merge. Old Dec 3 snapshot is not the release backup.
- Offline migration drill: exact V0.6 and V0.4; restore new V0.7 records and separately test pre-upgrade rollback. CI does not prove live recovery.
## After merge/deploy
Verify main CI, deployment commit, /health, V0.7 UI, existing deal/payment totals, both directions of two-client test, scoped replies, media, internal notes, /send, queue, pin/deep links, unknown incidents, refusal and resume, prospects and consent, invitation redemption, profile notes, templates and correction on synthetic deal, session logout/expiry, cold wake. Record evidence without personal data.
## Remaining constraints
Single HTTP thread; sleep means reminders are not guaranteed. Shared staff forum is not read-isolated. Manual external communication cannot be technically prevented. Recognizable invitation code guard is not a full data-loss prevention system. No bulk import, real-client data or automated client sends. External encrypted backups, retention/privacy and staff access policy must be agreed before broad rollout.
Rollback: follow RELEASE_STABLE.md; never overwrite active DB or discard post-upgrade activity.
