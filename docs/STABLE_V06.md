# Stable V0.6 — candidate, closed pilot
Base: verified V0.5 17df37b. Main remains V0.4 until controlled release. No automated sales messages.
- New enquiries after all prior deals close create a general deal; historical deals remain immutable.
- Reply queue starts with new activity after migration, no inferred historical backlog. It tracks one latest actionable enquiry per client; repeat same direction is quiet. Only a confirmed reply to the latest routed message clears the queue. An older reply or reply to a card does not hide a newer enquiry. No automatic resend.
- Supervisor incident list shows unknown inbox/outbox updates, including old unknowns without client attribution. A manual review note hides the incident from unreviewed list without changing transport state. No claims of delivery; no retry.
- Workday prioritizes pending replies and tasks, finances collapsed. Today metric excludes overdue; the due view includes both today and overdue. Closed deals remain separate.
- /crm installs a private admin menu button best-effort; inline button remains fallback. Server access checks unchanged.
- Shared Telegram group does not isolate read access between members. Only trusted staff; role assignment restricts app actions.
- Before merge/deploy: verified fresh snapshot, separate external copy, recovery drill, confirm current allowlists and supervisor. After deploy: test two clients, replies to latest/old message, menu, stage, payment, invite, sleep/wake. No real customers yet. 
- Deferred: external backup destination, live restoration and wake checks, full customer view, persistent session improvement, explicit delivery reconciliation UI beyond review notes, actual mobile tests.