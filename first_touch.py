"""Manual first-touch workflow for allowlisted test accounts only.

No scraping, no external DMs, no automatic outreach. A prepared link is
bound to one Telegram identity, and a refusal is terminal in this pilot.
"""
import re
import secrets
from core import DIRECTIONS, open_deal
from topics import sync_deal_owner
from stable import contact_blocked, set_contact
from prospects import invite_allowed

PREFIX='i_'
INTRO='Здравствуйте! Я помогаю Александру Исаеву с организацией его мероприятий. Подскажите, было бы вам интересно узнать о ближайших турах и практиках? Если нет — больше не буду беспокоить.'
INVITE='Спасибо за интерес! В нашем боте собраны направления работы Александра Исаева. Там можно задать вопросы и продолжить общение со мной.'


def migrate_invites(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS invitations(
      id INTEGER PRIMARY KEY,
      target_id INTEGER NOT NULL UNIQUE,
      code TEXT NOT NULL UNIQUE,
      source TEXT NOT NULL,
      direction TEXT NOT NULL,
      actor_id INTEGER NOT NULL,
      state TEXT NOT NULL DEFAULT 'prepared' CHECK(state IN ('prepared','sent','joined','declined')),
      version INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      sent_at TEXT,
      joined_at TEXT);
    CREATE TABLE IF NOT EXISTS invitation_events(
      id INTEGER PRIMARY KEY, invitation_id INTEGER NOT NULL REFERENCES invitations(id),
      state TEXT NOT NULL, actor_id INTEGER NOT NULL,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    """)


def require_supervisor(bot, actor):
    if actor not in bot.admins or actor not in bot.supervisors:
        raise PermissionError('Invitation access denied')


def event(db, iid, state, actor):
    db.execute('INSERT INTO invitation_events(invitation_id,state,actor_id) VALUES (?,?,?)',(iid,state,actor))


def pilot_invitation_allowed(bot,target,direction):
    from audience_policy import invitation_allowed
    return invitation_allowed(bot,target,direction)


def prepare(bot, actor, target, source, direction, permission):
    require_supervisor(bot,actor)
    if type(target) is not int or target not in bot.testers or permission is not True or not invite_allowed(bot.db,target):
        raise PermissionError('Only consenting pilot testers')
    if not isinstance(source,str) or not source.strip() or len(source)>100 or direction not in (*DIRECTIONS.values(),'general'):
        raise ValueError('Invalid source or direction')
    if not pilot_invitation_allowed(bot,target,direction):raise PermissionError('Purpose-specific invitation consent required')
    source=source.strip()
    row=bot.db.execute('SELECT id,state,direction FROM invitations WHERE target_id=?',(target,)).fetchone()
    if row:
        if row[1]=='declined' or not pilot_invitation_allowed(bot,target,row[2]): raise PermissionError('Contact or invitation purpose unavailable')
        return row[0]
    code=PREFIX+secrets.token_urlsafe(18)
    cur=bot.db.execute('INSERT INTO invitations(target_id,code,source,direction,actor_id) VALUES (?,?,?,?,?)',(target,code,source,direction,actor))
    event(bot.db,cur.lastrowid,'prepared',actor)
    return cur.lastrowid


def mark(bot, actor, iid, version, action):
    require_supervisor(bot,actor)
    if type(iid) is not int or type(version) is not int or action not in ('sent','declined'):
        raise ValueError('Invalid invitation operation')
    row=bot.db.execute('SELECT target_id,state,version,direction FROM invitations WHERE id=?',(iid,)).fetchone()
    if not row or row[0] not in bot.testers: raise PermissionError('Invitation not accessible')
    if row[2]!=version: raise ValueError('Stale invitation')
    if action=='sent' and not pilot_invitation_allowed(bot,row[0],row[3]):raise PermissionError('Invitation consent unavailable')
    if row[1]==action: return version
    if row[1] not in ('prepared','sent') or (action=='sent' and row[1]!='prepared'):
        raise ValueError('Invalid invitation transition')
    cur=bot.db.execute("""UPDATE invitations SET state=?,version=version+1,
      sent_at=CASE WHEN ?='sent' THEN CURRENT_TIMESTAMP ELSE sent_at END
      WHERE id=? AND version=?""",(action,action,iid,version))
    if cur.rowcount!=1: raise ValueError('Stale invitation')
    event(bot.db,iid,action,actor)
    if action=='declined':set_contact(bot.db,row[0],actor,True,'invitation_declined')
    return version+1


def redeem(bot, uid, code):
    if uid not in bot.testers or not invite_allowed(bot.db,uid) or not re.fullmatch(r'i_[A-Za-z0-9_-]{24}',code):
        return False
    row=bot.db.execute('SELECT id,target_id,state,source FROM invitations WHERE code=?',(code,)).fetchone()
    if not row or row[1]!=uid or row[2]=='declined': return False
    if row[2]=='joined': return True
    iid,_,_,source=row
    cur=bot.db.execute("""UPDATE invitations SET state='joined',joined_at=CURRENT_TIMESTAMP,version=version+1
        WHERE id=? AND target_id=? AND state IN ('prepared','sent')""",(iid,uid))
    if cur.rowcount!=1: return False
    event(bot.db,iid,'joined',uid)
    # First source remains immutable; invitation attribution is separate.
    bot.db.execute("UPDATE clients SET source=? WHERE id=? AND source=''",(source,uid))
    if not bot.db.execute('SELECT 1 FROM deals WHERE client_id=? LIMIT 1',(uid,)).fetchone():
        deal=open_deal(bot.db,uid,'general',origin='invitation')
        sync_deal_owner(bot.db,deal,uid)
    return True


def copy_draft(bot,actor,iid,version):
    require_supervisor(bot,actor)
    if type(iid) is not int or type(version) is not int:raise ValueError('Invalid invitation version')
    row=bot.db.execute('SELECT target_id,code,direction,state,version FROM invitations WHERE id=?',(iid,)).fetchone()
    if not row or row[0] not in bot.testers:raise PermissionError('Invitation not accessible')
    target,code,direction,state,current=row
    if current!=version or state not in ('prepared','sent'):raise ValueError('Stale invitation')
    if not invite_allowed(bot.db,target) or not pilot_invitation_allowed(bot,target,direction):
        raise PermissionError('Invitation consent unavailable')
    username=getattr(bot,'bot_username','')
    if not re.fullmatch(r'[A-Za-z0-9_]{5,32}',username):raise ValueError('Bot username is unavailable')
    return {'draft':INVITE+'\\n'+f'https://t.me/{username}?start={code}','version':current}


def registry(bot, actor):
    require_supervisor(bot,actor)
    username=getattr(bot,'bot_username','')
    if not re.fullmatch(r'[A-Za-z0-9_]{5,32}',username):
        raise ValueError('Bot username is unavailable')
    from audience_policy import enabled
    restricted=enabled(bot)
    rows=bot.db.execute("""SELECT id,target_id,code,source,direction,state,version,sent_at,joined_at
      FROM invitations ORDER BY id DESC""")
    counts={'prepared':0,'sent':0,'joined':0,'declined':0,'sent_recorded':0}
    records=[]
    for iid,target,code,source,direction,state,version,sent,joined in rows:
        if target not in bot.testers: continue
        counts[state]+=1
        counts['sent_recorded']+=int(sent is not None)
        if len(records)>=500: continue
        link=f'https://t.me/{username}?start={code}' if state in ('prepared','sent') and invite_allowed(bot.db,target) and pilot_invitation_allowed(bot,target,direction) else None
        records.append(dict(id=iid,target_id=target,source=source,direction=direction,state=state,version=version,
          sent_at=sent,joined_at=joined,url=None if restricted else link,draft=(INVITE+'\n'+link) if link and not restricted else None,copy_available=bool(link)))
    return {'invitations':records,'counts':counts,'intro':'' if restricted else INTRO,'restricted':restricted,'limit':500}
