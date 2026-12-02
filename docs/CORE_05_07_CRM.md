# CORE-05–07 / CRM-01–02
Experimental feature flags: FORUM_MODE=1 and CRM_ENABLED=1 (both off by default).
- Convert the operator group only after backup, verify new chat ID and bot topic rights. Set ADMIN_CHAT_ID to actual Bot API ID. Never reuse old-group routes. No automatic migration or fallback to general chat.
- One mapped topic per client and group, with explicit Reply to a routed card or copied message. Unknown topic creation blocks that client; no automatic retry. Unknown card delivery may leave a topic without a card; fresh incoming messages can still be routed. Resolve manually in a future admin operation.
- /claim inside mapped topic assigns self; /assign TELEGRAM_ID requires supervisor for another assignee. First valid reply claims unassigned client. All group members see all topics; ownership is a send restriction, not Telegram visibility isolation.
- SUPERVISOR_IDS comma-separated subset of ADMIN_IDS; default sole admin is supervisor; with multiple admins no implicit supervisor. CRM supervisor sees all test-client deals, ordinary operators only their own. Telegram signed initData verified with token, 15-minute validity. /crm in authorized operator's private chat opens Mini App. Read-only static assets contain no client data. API only via POST /crm/api with init_data, op=list|stage|assign; stage and assign require current deal version. Owner assignment is client-wide for active deals. Closed test allowlist remains.
- Mobile registry is a thin prototype, not a decision to replace Frappe. No payment ledger, notes, scheduled tasks, full Kanban or external CRM adapter. One-process HTTP server, maximum 500 visible deals, no pagination. No browser/device test or live Telegram test yet. Feature flags remain disabled until pilot verification.
- Rotate exposed token before deployment; test migration, unknown handling and restore with synthetic accounts. Do not send real customer data to foreign pilot.

## Registry usability and ownership safeguards
- First unclassified enquiry creates a general deal if the client has no deal history; later free-text replies do not create a new lead automatically. The general deal must be closed or classified by a future explicit workflow; it is not automatically merged with a later directional deal.
- Direction/stage filtering, case-insensitive search, authorized stage counts and explicit total; max 500 returned records, no pagination. Counts are current state distribution, not historical conversion.
- Closed deals immutable for stage edits and cannot be used to assign a client. New sales use new deals. Assignment requires deal version and profile version. No assignment UI yet; use forum commands.
- Do not enable CRM until bot token rotation (token disclosure allows forged initData). No production data. Real forum behavior, device UX and external CRM integration remain unverified.

## SALES-01: worklist and classification
- Next action is a manual task with date (Moscow UTC+3), not a scheduled message. Today includes overdue active deals. Closed deals excluded. Completion clears action, preserves audit history. All mutations require current version and actor permission.
- General lead can be classified explicitly; duplicates rejected rather than merged. No auto-classification or automatic outreach.
- No additional infrastructure; same feature flag CRM_ENABLED. Mobile browser/device validation pending.
