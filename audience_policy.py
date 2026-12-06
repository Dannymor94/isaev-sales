"""Closed-pilot policy. No promotional transport is exposed by this module.

Untyped initiative messages are denied while the audience pilot is active.
A scoped reply to the current inbound enquiry remains service correspondence.
Manual external copy/paste is outside the technical delivery boundary.
"""
from prospects import effective_permission
from audience_evidence import latest

def enabled(bot):
    # A migrated pilot database is restricted even after restart or UI disable.
    return getattr(bot,'audience_offline_enabled',False) is True or bool(bot.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='audience_consent_events'").fetchone())

def permission(bot,target):
    """Effective tour promotion permission; no implicit grant from legacy records."""
    legacy=effective_permission(bot.db,target) or 'unknown'
    if not enabled(bot):return legacy
    if legacy=='declined':return 'declined'
    if target not in bot.testers:return 'unknown'
    if bot.db.execute('SELECT 1 FROM contact_restriction_events WHERE client_id=? AND blocked=1',(target,)).fetchone():
        return 'declined'
    if not bot.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='audience_consent_events'").fetchone():return 'unknown'
    _,decision=latest(bot.db,target)
    if decision=='revoked':return 'declined'
    return 'granted' if legacy=='granted' and decision=='granted' else 'unknown'

def invitation_allowed(bot,target,direction):
    # Existing V0.8 behavior when flag off. In pilot, only explicit tour purpose is modeled.
    return not enabled(bot) or (direction=='tours' and permission(bot,target)=='granted')

def initiative_allowed(bot):
    # No general outbound marketing method is added. Untyped /send cannot be classified safely.
    return not enabled(bot)

def service_reply_allowed(bot,target,chat,thread,ref):
    if not enabled(bot):return True
    return bool(bot.db.execute('SELECT 1 FROM reply_queue WHERE client_id=? AND chat_id=? AND thread_id=? AND message_id=?',
                               (target,chat,thread,ref)).fetchone())
