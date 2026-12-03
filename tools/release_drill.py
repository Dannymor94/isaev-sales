"""Offline release drill using exact V0.4 modules, never production data."""
import hashlib
import pathlib
import sqlite3
import subprocess
import sys
import tempfile

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backup import snapshot
from bot import Bot
from crm import registry
from stable import save_followup

BASE='5e73ccdd38db9b66c1971aacfd93d999d9ccca25'
MODULES=('bot.py','core.py','topics.py','crm.py','first_touch.py','commerce.py','sales.py')
TABLES=('clients','profiles','client_topics','scoped_routes','deals','deal_events',
        'deal_next_actions','next_action_events','deal_terms','deal_term_events',
        'payment_entries','invitations','invitation_events','inbox','outbox','events','updates')
SEED=r"""
import sqlite3,sys
from bot import Bot
from commerce import quote,add_payment
from sales import set_next_action
from first_touch import prepare
db=sqlite3.connect(sys.argv[1])
calls=[]
def api(method,**kw):
    calls.append((method,kw))
    if method=='createForumTopic':return {'message_thread_id':100+len(calls)}
    return {'message_id':len(calls)}
b=Bot(api,db,-1001234567890,{1},{2,3,4},forum=True,supervisors={1})
b.bot_username='SyntheticBot'
def incoming(n,uid,text):
    b.handle({'update_id':n,'message':{'chat':{'id':uid,'type':'private'},'from':{'id':uid,'first_name':'Test'},'message_id':n,'text':text}})
incoming(1,2,'Книги')
incoming(2,3,'Туры и ретриты')
with db:
    deal,version=db.execute("SELECT id,version FROM deals WHERE client_id=3").fetchone()
    version=quote(db,deal,version,1,None,38000)
    version=add_payment(b,deal,version,1,5000,'Synthetic advance')
    set_next_action(db,deal,version,1,'Send program','2027-01-01')
    prepare(b,1,4,'test','tours',True)
    db.execute("INSERT INTO inbox(update_id,state) VALUES (99,'unknown')")
    db.execute("INSERT INTO outbox VALUES (99,1,'copyMessage',2,'unknown',NULL)")
assert db.execute("SELECT count(*) FROM client_topics WHERE card_state='confirmed'").fetchone()[0]==2
db.close()
"""
def records(db):
    return {t:db.execute(f'SELECT * FROM {t} ORDER BY rowid').fetchall() for t in TABLES}

def checks(db):
    assert db.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
    assert not db.execute('PRAGMA foreign_key_check').fetchone()

def blocked_api(*args,**kwargs):
    raise AssertionError('Migration must not call Telegram')

def main():
    with tempfile.TemporaryDirectory() as d:
        path=pathlib.Path(d)
        old=path/'old';old.mkdir()
        for module in MODULES:
            (old/module).write_bytes(subprocess.check_output(['git','show',BASE+':'+module],cwd=ROOT))
        src=path/'v04.sqlite3'
        subprocess.run([sys.executable,'-c',SEED,str(src)],cwd=old,check=True)
        with sqlite3.connect(src) as db:
            before=records(db);checks(db)
        pre=path/'before.sqlite3';snapshot(src,pre)
        digest=hashlib.sha256(pre.read_bytes()).hexdigest()
        upgraded=path/'upgraded.sqlite3';snapshot(pre,upgraded)
        db=sqlite3.connect(upgraded)
        bot=Bot(blocked_api,db,-1001234567890,{1},{2,3,4},forum=True,supervisors={1})
        assert records(db)==before, 'Legacy rows changed'
        assert db.execute('SELECT count(*) FROM topic_cards').fetchone()[0]==2
        assert registry(bot,1)['paid_total_rub']==5000
        assert db.execute('SELECT count(*) FROM reply_queue').fetchone()[0]==0
        bot=Bot(blocked_api,db,-1001234567890,{1},{2,3,4},forum=True,supervisors={1})
        assert records(db)==before, 'Restart changed legacy rows'
        deal=next(d for d in registry(bot,1)['deals'] if d['client_id']==3)
        save_followup(bot,1,deal['id'],deal['version'],'Synthetic followup','2027-01-01T10:00')
        checks(db);db.close()
        post=path/'after.sqlite3';snapshot(upgraded,post)
        restored=path/'restored.sqlite3';snapshot(post,restored)
        with sqlite3.connect(restored) as db:
            bot=Bot(blocked_api,db,-1001234567890,{1},{2,3,4},forum=True,supervisors={1})
            assert registry(bot,1)['paid_total_rub']==5000
            assert db.execute('SELECT text FROM followup_drafts').fetchone()[0]=='Synthetic followup'
            assert db.execute('SELECT state FROM inbox WHERE update_id=99').fetchone()[0]=='unknown'
            checks(db)
        assert hashlib.sha256(pre.read_bytes()).hexdigest()==digest
        # Offline rollback from exact pre-upgrade snapshot, not against post-release traffic.
        rollback=path/'rollback.sqlite3';snapshot(pre,rollback)
        subprocess.run([sys.executable,'-c',"import sqlite3,sys; from bot import Bot; db=sqlite3.connect(sys.argv[1]); Bot(lambda *a,**k: (_ for _ in ()).throw(AssertionError('network')),db,-1001234567890,{1},{2,3,4},forum=True,supervisors={1}); assert db.execute('SELECT SUM(amount_rub) FROM payment_entries').fetchone()[0]==5000; assert db.execute('PRAGMA integrity_check').fetchone()==('ok',); db.close()",str(rollback)],cwd=old,check=True)
        print('RELEASE DRILL PASS: exact V0.4 -> Stable -> restart -> restored Stable; pre-release V0.4 rollback')
if __name__=='__main__':main()
