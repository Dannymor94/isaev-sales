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
V06='036bc70af056f63a08181422458f371a951add43'
V06_MODULES=MODULES+('stable.py',)
V06_TABLES=TABLES+('topic_cards','topic_card_pins','ownership_events','reply_queue','reply_reviews',
    'update_context','incident_reviews','followup_drafts','followup_events','operator_preferences','staff_reminders',
    'catalog_products','catalog_events','deal_classification_events','core_meta')
V06_SEED=SEED.replace("db.close()", """
from stable import save_followup, save_preferences
deal,version=db.execute("SELECT id,version FROM deals WHERE client_id=3").fetchone()
save_followup(b,1,deal,version,'Existing V06 draft','2027-01-02T10:00')
save_preferences(b,1,'Synthetic manager',False)
assert db.execute('SELECT count(*) FROM reply_queue').fetchone()[0]==2
db.close()
""")


def v06_records(db):
    return {t:db.execute(f'SELECT * FROM {t} ORDER BY rowid').fetchall() for t in V06_TABLES}


def drill_v06():
    from workspace import note_add,detail
    from prospects import create
    from commerce import save_template,templates
    from stable import outbound_unresolved
    with tempfile.TemporaryDirectory() as d:
        path=pathlib.Path(d)
        old=path/'old';old.mkdir()
        for module in V06_MODULES:
            (old/module).write_bytes(subprocess.check_output(['git','show',V06+':'+module],cwd=ROOT))
        src=path/'v06.sqlite3'
        subprocess.run([sys.executable,'-c',V06_SEED,str(src)],cwd=old,check=True)
        with sqlite3.connect(src) as db:
            before=v06_records(db);checks(db)
        pre=path/'pre.sqlite3';snapshot(src,pre)
        digest=hashlib.sha256(pre.read_bytes()).hexdigest()
        upgraded=path/'v07.sqlite3';snapshot(pre,upgraded)
        db=sqlite3.connect(upgraded)
        bot=Bot(blocked_api,db,-1001234567890,{1},{2,3,4,5},forum=True,supervisors={1})
        # New template seed adds one marker to core_meta; all previous rows survive.
        after=v06_records(db)
        assert all(after[t]==before[t] for t in V06_TABLES if t!='core_meta')
        assert set(before['core_meta']).issubset(after['core_meta'])
        assert outbound_unresolved(bot,2), 'Legacy unknown send not quarantined'
        assert detail(bot,1,3)['paid_total_rub']==5000
        assert db.execute('SELECT text FROM followup_drafts').fetchone()[0]=='Existing V06 draft'
        note_add(bot,1,3,detail(bot,1,3)['profile_version'],'New V07 note')
        create(bot,1,dict(target_id=5,name='Synthetic',source='Test retreat',direction='tours'))
        save_template(bot,1,dict(name='Synthetic template',text='Draft only',active=True))
        checks(db);db.close()
        post=path/'post.sqlite3';snapshot(upgraded,post)
        restored=path/'restored.sqlite3';snapshot(post,restored)
        with sqlite3.connect(restored) as db:
            bot=Bot(blocked_api,db,-1001234567890,{1},{2,3,4,5},forum=True,supervisors={1})
            assert detail(bot,1,3)['paid_total_rub']==5000
            assert db.execute('SELECT text FROM followup_drafts').fetchone()[0]=='Existing V06 draft'
            assert db.execute('SELECT note FROM client_notes').fetchone()[0]=='New V07 note'
            assert db.execute('SELECT permission FROM prospects WHERE target_id=5').fetchone()[0]=='unknown'
            assert any(t['name']=='Synthetic template' for t in templates(bot,1))
            assert outbound_unresolved(bot,2)
            checks(db)
        assert hashlib.sha256(pre.read_bytes()).hexdigest()==digest
        rollback=path/'rollback.sqlite3';snapshot(pre,rollback)
        subprocess.run([sys.executable,'-c',"import sqlite3,sys; from bot import Bot; db=sqlite3.connect(sys.argv[1]); Bot(lambda *a,**k: (_ for _ in ()).throw(AssertionError('network')),db,-1001234567890,{1},{2,3,4},forum=True,supervisors={1}); assert db.execute('SELECT SUM(amount_rub) FROM payment_entries').fetchone()[0]==5000; assert db.execute('SELECT text FROM followup_drafts').fetchone()[0]=='Existing V06 draft'; assert db.execute('PRAGMA integrity_check').fetchone()==('ok',); db.close()",str(rollback)],cwd=old,check=True)
        print('RELEASE DRILL PASS: exact V0.6 -> V0.7 -> restart/restore; V0.6 pre-upgrade rollback')


V071='03fa7745a9153fc15f0d06669700a5109fc0ac35'
V071_MODULES=V06_MODULES+('prospects.py','workspace.py')
V071_SEED=V06_SEED.replace("db.close()", """
from workspace import note_add,detail
from prospects import create,update
from commerce import save_template
note_add(b,1,3,detail(b,1,3)['profile_version'],'Existing V071 note')
create(b,1,dict(target_id=3,name='Synthetic',source='Test retreat',direction='tours'))
update(b,1,dict(target_id=3,version=0,kind='permission_granted',note='Synthetic evidence'))
save_template(b,1,dict(name='V071 template',text='Draft only',active=True))
db.close()
""")


def all_records(db,names=None):
    if names is None:
        names=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    return {t:db.execute('SELECT * FROM "'+t.replace('"','""')+'" ORDER BY rowid').fetchall() for t in names}


def drill_v071():
    from scenario_store import seed_default,status,attach,preview,approve,history
    from scenario_analytics import report
    with tempfile.TemporaryDirectory() as d:
        path=pathlib.Path(d)
        old=path/'old';old.mkdir()
        for module in V071_MODULES:
            (old/module).write_bytes(subprocess.check_output(['git','show',V071+':'+module],cwd=ROOT))
        src=path/'v071.sqlite3'
        subprocess.run([sys.executable,'-c',V071_SEED,str(src)],cwd=old,check=True)
        with sqlite3.connect(src) as db:
            before=all_records(db);checks(db)
        pre=path/'pre.sqlite3';snapshot(src,pre)
        digest=hashlib.sha256(pre.read_bytes()).hexdigest()
        upgraded=path/'v08.sqlite3';snapshot(pre,upgraded)
        db=sqlite3.connect(upgraded)
        bot=Bot(blocked_api,db,-1001234567890,{1},{2,3,4},forum=True,supervisors={1})
        assert all_records(db,before)==before,'V0.7.1 records changed'
        assert not bot.scenarios_enabled
        assert db.execute('SELECT count(*) FROM scenario_instances').fetchone()[0]==0
        seed_default(bot,1)
        deal=db.execute('SELECT id FROM deals WHERE client_id=3').fetchone()[0]
        s=status(bot,1,deal)
        attach(bot,1,deal,s['deal_version'],s['latest']['digest'])
        p=preview(bot,1,deal,'begin',2)
        r=approve(bot,1,deal,'begin',2,'migration_request_001',p['fingerprint'])
        assert r['state']=='introduced'
        assert all_records(db,before)==before,'Scenario modified unrelated CRM records'
        checks(db);db.close()
        post=path/'post.sqlite3';snapshot(upgraded,post)
        restored=path/'restored.sqlite3';snapshot(post,restored)
        with sqlite3.connect(restored) as db:
            bot=Bot(blocked_api,db,-1001234567890,{1},{2,3,4},forum=True,supervisors={1})
            assert not bot.scenarios_enabled
            assert all_records(db,before)==before
            assert status(bot,1,deal)['instance']['state']=='introduced'
            assert len(history(bot,1,deal)['items'])==1
            assert approve(bot,1,deal,'begin',2,'migration_request_001',p['fingerprint'])['replayed']
            assert report(bot,1)['draft']==1
            assert report(bot,1)['paid_rub']==5000
            checks(db)
        assert hashlib.sha256(pre.read_bytes()).hexdigest()==digest
        rollback=path/'rollback.sqlite3';snapshot(pre,rollback)
        subprocess.run([sys.executable,'-c',"import sqlite3,sys; from bot import Bot; db=sqlite3.connect(sys.argv[1]); Bot(lambda *a,**k: (_ for _ in ()).throw(AssertionError('network')),db,-1001234567890,{1},{2,3,4},forum=True,supervisors={1}); assert db.execute('SELECT SUM(amount_rub) FROM payment_entries').fetchone()[0]==5000; assert db.execute('PRAGMA integrity_check').fetchone()==('ok',); db.close()",str(rollback)],cwd=old,check=True)
        with sqlite3.connect(rollback) as db:assert all_records(db)==before
        print('RELEASE DRILL PASS: exact V0.7.1 -> V0.8 -> restart/restore; V0.7.1 pre-upgrade rollback')


V08='555384592cc586d1d1dac13b181bd10f3c3e82b9'
V08_MODULES=V071_MODULES+('scenario_store.py','scenario_spike.py','scenario_intent.py',
                         'scenario_analytics.py','scenarios/kizinka_v1.json')
V08_SEED=V071_SEED.replace("db.close()", """
from scenario_store import seed_default,status,attach,preview,approve
seed_default(b,1)
deal=db.execute('SELECT id FROM deals WHERE client_id=3').fetchone()[0]
s=status(b,1,deal)
attach(b,1,deal,s['deal_version'],s['latest']['digest'])
p=preview(b,1,deal,'begin',2)
assert approve(b,1,deal,'begin',2,'migration_request_001',p['fingerprint'])['state']=='introduced'
db.close()
""")


def drill_aud02():
    from audience import migrate_audience,register_source,preview as link_preview,apply as link_apply
    from audience_onboarding import migrate_onboarding,preview,apply
    from audience_evidence import migrate_evidence,register_tour,confirm_participation,record_consent,marketing_status,PURPOSE
    from scenario_store import status,history
    def open_bot(db):
        b=Bot(blocked_api,db,-1001234567890,{1},{2,3,4,5},forum=True,supervisors={1})
        assert not b.scenarios_enabled
        assert not getattr(b,'audience_offline_enabled',False)
        return b
    def migrate(db):
        migrate_audience(db);migrate_onboarding(db);migrate_evidence(db)
    with tempfile.TemporaryDirectory() as d:
        path=pathlib.Path(d)
        old=path/'old';old.mkdir()
        for module in V08_MODULES:
            dest=old/module;dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(subprocess.check_output(['git','show',V08+':'+module],cwd=ROOT))
        src=path/'v08.sqlite3'
        subprocess.run([sys.executable,'-c',V08_SEED,str(src)],cwd=old,check=True)
        with sqlite3.connect(src) as db:
            before=all_records(db);checks(db)
        pre=path/'pre.sqlite3';snapshot(src,pre)
        digest=hashlib.sha256(pre.read_bytes()).hexdigest()
        upgraded=path/'aud02.sqlite3';snapshot(pre,upgraded)
        db=sqlite3.connect(upgraded)
        bot=open_bot(db)
        migrate(db);migrate(db)
        assert all_records(db,before)==before,'V0.8 records changed during migration'
        deal=db.execute('SELECT id FROM deals WHERE client_id=3').fetchone()[0]
        assert status(bot,1,deal)['instance']['state']=='introduced'
        assert len(history(bot,1,deal)['items'])==1
        bot.audience_offline_enabled=True
        register_source(bot,1,'tour_a','Synthetic source')
        raw='target_id,source_id\n3,tour_a\n'
        p=link_preview(bot,1,raw)
        assert link_apply(bot,1,raw,'migration_link_001',p['fingerprint'])['added']==1
        raw='target_id,name,source_id,direction,evidence_ref\n5,Synthetic,tour_a,tours,fixture_01\n'
        p=preview(bot,1,raw)
        assert apply(bot,1,raw,'migration_new_0001',p['fingerprint'])['added']==1
        register_tour(bot,1,'tour_a','Synthetic tour')
        confirm_participation(bot,1,3,'tour_a','fixture_attendance',True)
        record_consent(bot,1,3,PURPOSE,'granted',0,'fixture_consent',True)
        assert marketing_status(bot,1,3)['eligible_for_review']
        record_consent(bot,1,3,PURPOSE,'revoked',1,'fixture_revoke',True)
        assert not marketing_status(bot,1,3)['eligible_for_review']
        after=all_records(db)
        for t in before:
            if t not in ('prospects','prospect_events'):
                assert after[t]==before[t],f'Unexpected V0.8 data mutation: {t}'
            else:
                assert all(row in after[t] for row in before[t]),f'Legacy rows lost: {t}'
        checks(db);db.close()
        post=path/'post.sqlite3';snapshot(upgraded,post)
        restored=path/'restored.sqlite3';snapshot(post,restored)
        with sqlite3.connect(restored) as db:
            bot=open_bot(db);migrate(db)
            assert all_records(db)==after,'Restore/restart changed records'
            from audience_policy import permission,initiative_allowed
            assert permission(bot,3)=='declined' and not initiative_allowed(bot)
            bot.audience_offline_enabled=True
            assert apply(bot,1,raw,'migration_new_0001',p['fingerprint'])['replayed']
            assert marketing_status(bot,1,3)['decision']=='revoked'
            restored_status=status(bot,1,deal)
            assert restored_status['instance']['state']=='stopped'
            assert restored_status['instance']['stored_state']=='introduced'
            assert restored_status['permission']=='declined'
            assert len(history(bot,1,deal)['items'])==1
            checks(db)
        assert hashlib.sha256(pre.read_bytes()).hexdigest()==digest
        rollback=path/'rollback.sqlite3';snapshot(pre,rollback)
        subprocess.run([sys.executable,'-c',"import sqlite3,sys; from bot import Bot; db=sqlite3.connect(sys.argv[1]); Bot(lambda *a,**k: (_ for _ in ()).throw(AssertionError('network')),db,-1001234567890,{1},{2,3,4},forum=True,supervisors={1}); assert db.execute('SELECT SUM(amount_rub) FROM payment_entries').fetchone()[0]==5000; assert db.execute('PRAGMA integrity_check').fetchone()==('ok',); db.close()",str(rollback)],cwd=old,check=True)
        with sqlite3.connect(rollback) as db:
            assert all_records(db)==before
        print('RELEASE DRILL PASS: exact V0.8 -> AUD-02 offline migration -> restart/restore; V0.8 pre-upgrade rollback')


if __name__=='__main__':
    main()
    drill_v06()
    drill_v071()
    drill_aud02()
