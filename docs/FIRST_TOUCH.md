# First-touch closed pilot

Same Telegram bot, same Railway service after approved upgrade. No bulk import, scraping, personal-account API, automated DMs or provider calls from the invitation module.

1. Supervisor opens /crm after token rotation and pilot activation.
2. Test an initial greeting in personal Telegram with a consenting tester. The displayed introductory text is a draft. Do not send marketing to strangers or treat public group membership as permission.
3. Enter the tester's numeric ID (must already be in TESTER_IDS), source and direction; confirm permission. Copy the invitation draft and manually send to the intended tester. Mark sent only after actual manual sending.
4. Tester opens the bound deep link and presses Start. This records a join, preserves prior first-source attribution and creates a general deal if no deal history exists. Direction on invitation is campaign metadata, not inferred interest. Wrong identity/unknown code/refusal do not redeem; regular closed-bot welcome still works.
5. The same tester cannot get multiple invitations; refusal is terminal in this pilot. Prepared links may be redeemed if the operator forgot to mark sent; joins and manually recorded sends are separate counts. Joining is not proof of a first-ever customer, nor marketing opt-in. No automatic follow-ups or broadcasts.
6. Existing testers can be used to verify reuse of identity, not acquisition conversion. A second fresh test account is necessary to validate the complete first-contact path. No real personal data in the public repository.

CRM registry supervisor-only. Link codes are random, target-bound, and contain no user ID. No expiry or repeat campaigns yet; pilot-only. Actual group/topic visibility restrictions unchanged. No live testing or deploy in this commit.
