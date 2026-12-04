# V0.6 Stable: controlled closed-pilot release

## Gate A — before merge
- Successful CI for exact candidate HEAD, including offline migration drill from main V0.4 5e73ccdd38db9b66c1971aacfd93d999d9ccca25.
- Railway production: one instance, correct mounted /app/data, existing admin/test allowlists, no parallel polling. Keep STAFF_REMINDERS_ENABLED off.
- Pause manager activity and ask test participants not to send messages during release window. This is not a technical inbound fence; compare activity after snapshot and never silently roll back later data.
- In Railway Console run:
  `python /app/backup.py /app/data/bot.sqlite3 /app/data/pre-stable-$(date -u +%Y%m%d-%H%M%S).sqlite3`
- Note exact filename. In same console calculate SHA256 with `sha256sum /app/data/pre-stable-<stamp>.sqlite3`.
- From a private Mac directory with permissions 700 and umask 077, authenticated Railway CLI linked to the exact production service and volume:
  `railway service files download /app/data/pre-stable-<stamp>.sqlite3 ./pre-stable-<stamp>.sqlite3`
  Verify `shasum -a 256 ./pre-stable-<stamp>.sqlite3` matches server. Verify locally with sqlite3 `PRAGMA integrity_check; PRAGMA foreign_key_check;` (ok and no foreign-key rows). If CLI unavailable or fails, stop; use authorized Railway SSH/SFTP alternative. Keep off-volume copy encrypted at rest (e.g. FileVault-protected Mac). Never put database in GitHub, Telegram or chat. Report only status, byte count and hash.
- Official CLI: https://docs.railway.com/cli/volume . No new public database endpoint or storage service.
- Local snapshot and separate verified off-volume copy must exist before merge because Railway may auto-deploy main.

## Gate B — controlled update
- Merge exact tested candidate, check resulting main CI, confirm deployment commit. If not automatically deployed, Deploy Latest Commit. Existing /app/data and environment unchanged.
- Verify /health and CRM version, existing deals/payment totals, previously created topics and card links. Test with two authorized test accounts, inbound text and media, Reply, internal note, /send, queue clear, old-message reply, draft save, task and manual payment on synthetic deal, first-touch invite.
- Test denied access for non-operator and cross-topic routing; verify pin permission and real Telegram deep links.
- Check cold wake after natural sleep (if enabled) with test message, then CRM, then reply. Do not send periodic keepalive requests. Record evidence without personal content. Never report reliable exact-time reminders on sleeping service.

## Gate C — rollback and recovery
- If only UI defect and data safe, prefer forward fix. Stop sends and manager actions on serious incidents.
- Preserve a fresh verified snapshot of the current database before recovery. Never overwrite active SQLite file or discard post-snapshot customer activity. Stop the application and verify single-instance inactivity before any DB swap; restore to a new file, reconcile newer confirmed/unknown operations with Telegram and ledger, then explicitly switch DB_PATH and restart. Old code does not enforce Stable's newer outbound quarantine; do not resume customer sends under older code until reconciled.
- Offline drill uses exact pre-release V0.4 snapshot for rollback and separately verifies restoring Stable after new data. It does not prove live Railway recovery or availability.
- Pilot release only, no broad client onboarding. External encrypted copy, real mobile checks and live recovery/wake evidence remain mandatory before widening access.
