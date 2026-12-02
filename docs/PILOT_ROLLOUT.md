# Closed pilot rollout gate

Current production/test Railway service remains on main. Never use real customers in this foreign test environment.

1. Rotate previously exposed BotFather token; put replacement directly into Railway secret variables, do not send to GitHub or chat. Do not enable CRM until rotation. Keep webhook secret private.
2. Keep the sole existing bot instance; take a verified pre-upgrade snapshot using backup.py in a restricted environment, export encrypted off-host copy and verify restore on a separate file. Do not upload databases or logs with identities to the public repository.
3. Review CI on exact candidate HEAD and confirm legacy migration on a copy. Switch only after owner authorizes rollout; pause traffic for restore/cutover. Keep FORUM_MODE=0, CRM_ENABLED=0 initially. Old unscoped Reply routes deliberately fail closed; ask test users for fresh messages.
4. Verify /start, private reply relay, restart/persistence with the existing test allowlist; add a second controlled test identity. Inspect unknown deliveries without blindly replaying.
5. For forum pilot, prefer a separate private test group; grant the bot manage-topics rights, verify actual Bot API chat ID and getChat.is_forum. Set ADMIN_CHAT_ID and FORUM_MODE=1 only after backup. Confirm one topic per tester, one card, blocked cross-topic replies, explicit Reply and /claim. Telegram group membership is shared visibility, not row isolation.
6. Enable CRM_ENABLED=1 only after rotation; /crm from authorized operator private chat opens Mini App. Validate device view on Android/iOS, search, direction/stage filters, Today, stage/next-action edits, chat links, expired authorization and non-admin rejection. Remove second tester after pilot if no longer needed.
7. Rollback: disable flags first where applicable; stop new process before restoring verified pre-upgrade snapshot and old version. Preserve post-upgrade snapshot for reconciliation. Never run two consumers on one token, or delete pending Telegram updates indiscriminately.
8. Remaining: real Railway restore/restart, mobile Telegram UI, Frappe integration, off-host automated backups, topic repair and unknown-delivery UI, full worker, localization review. No production authorization from offline tests.

9. First-touch pilot: follow docs/FIRST_TOUCH.md with a second consenting test account. Check manual sent marker, bound link, join count, independent deal and refusal; no real outreach.

10. Commerce pilot: create synthetic catalog item, open deal, quote, record partial/full payment and supervisor refund, verify stale edits fail; copy a response draft, no external payment calls. See docs/COMMERCE.md.
