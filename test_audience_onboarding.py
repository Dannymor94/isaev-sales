import sqlite3
import unittest
from bot import Bot
from prospects import create, update
from stable import set_contact
from audience import migrate_audience, register_source, preview as link_preview, apply as link_apply
from audience_onboarding import migrate_onboarding, preview, apply, parse

HEADER='target_id,name,source_id,direction,evidence_ref\n'
ROW='2,Synthetic Name,tour_a,tours,fixture_01\n'
OTHER='3,Synthetic Name,tour_b,tours,fixture_02\n'
BATCH='synthetic_onboard_01'

class OnboardingTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.calls=[]
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4},{2,3,5},supervisors={1})
        migrate_audience(self.db)
        migrate_onboarding(self.db)
        self.bot.audience_offline_enabled=True
        register_source(self.bot,1,'tour_a','Synthetic A')
        register_source(self.bot,1,'tour_b','Synthetic B')
    def api(self,m,**kw):
        self.calls.append((m,kw))
        return {'message_id':len(self.calls)}
    def count(self,t):
        return self.db.execute('SELECT count(*) FROM '+t).fetchone()[0]
    def run_batch(self,raw=HEADER+ROW,key=BATCH):
        return apply(self.bot,1,raw,key,preview(self.bot,1,raw)['fingerprint'])
    def test_preview_and_atomic_creation(self):
        raw=HEADER+ROW+OTHER
        p=preview(self.bot,1,raw)
        self.assertEqual(self.count('prospects'),0)
        self.assertEqual(apply(self.bot,1,raw,BATCH,p['fingerprint'])['added'],2)
        self.assertEqual(self.db.execute('SELECT target_id,name,source,permission,version FROM prospects ORDER BY target_id').fetchall(),
                         [(2,'Synthetic Name','Synthetic A','unknown',0),(3,'Synthetic Name','Synthetic B','unknown',0)])
        self.assertEqual(self.count('prospect_events'),2)
        self.assertEqual(self.count('audience_attribution'),2)
        self.assertEqual(self.count('audience_onboarding_evidence'),2)
        for t in ('clients','deals','invitations','outbox'):
            self.assertEqual(self.count(t),0)
        self.assertEqual(self.calls,[])
        self.assertEqual(self.db.execute('PRAGMA foreign_key_check').fetchall(),[])
    def test_retry_conflict_and_refusal(self):
        raw=HEADER+ROW;p=preview(self.bot,1,raw)
        apply(self.bot,1,raw,BATCH,p['fingerprint'])
        self.assertTrue(apply(self.bot,1,raw,BATCH,p['fingerprint'])['replayed'])
        with self.assertRaises(ValueError):apply(self.bot,1,HEADER+OTHER,BATCH,p['fingerprint'])
        update(self.bot,1,dict(target_id=2,version=0,kind='declined',note='Synthetic refusal'))
        with self.assertRaises(PermissionError):apply(self.bot,1,raw,BATCH,p['fingerprint'])
        self.assertEqual(self.count('prospects'),1)
        self.assertEqual(self.count('audience_batches'),1)
    def test_existing_prospect_and_stale_preview(self):
        raw=HEADER+ROW;p=preview(self.bot,1,raw)
        create(self.bot,1,dict(target_id=2,name='Other',source='Legacy',direction='tours'))
        with self.assertRaises(ValueError):apply(self.bot,1,raw,BATCH,p['fingerprint'])
        with self.assertRaises(ValueError):preview(self.bot,1,raw)
        self.assertEqual(self.count('audience_batches'),0)
        self.assertEqual(self.db.execute('SELECT name,source FROM prospects').fetchone(),('Other','Legacy'))
    def test_existing_client(self):
        self.bot.handle({'update_id':1,'message':{'chat':{'id':2,'type':'private'},'from':{'id':2,'first_name':'Synthetic'},'message_id':1,'text':'Туры и ретриты'}})
        with self.assertRaises(ValueError):preview(self.bot,1,HEADER+ROW)
        self.assertEqual(self.count('prospects'),0)
    def test_existing_invitation(self):
        from first_touch import prepare
        self.bot.audience_offline_enabled=False
        with self.db:prepare(self.bot,1,2,'Synthetic','tours',True)
        self.bot.audience_offline_enabled=True
        with self.assertRaises(ValueError):preview(self.bot,1,HEADER+ROW)
        self.assertEqual(self.count('prospects'),0)
    def test_historical_refusal(self):
        with self.db:
            set_contact(self.db,2,1,True,'synthetic')
            set_contact(self.db,2,2,False,'synthetic')
        with self.assertRaises(PermissionError):preview(self.bot,1,HEADER+ROW)
        self.assertEqual(self.count('prospects'),0)
    def test_mid_batch_failure(self):
        self.db.execute("""CREATE TRIGGER reject_second BEFORE INSERT ON audience_onboarding_evidence
            WHEN NEW.target_id=3 BEGIN SELECT RAISE(ABORT,'Synthetic failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):self.run_batch(HEADER+ROW+OTHER)
        for t in ('prospects','prospect_events','audience_batches','audience_attribution','audience_onboarding_evidence'):
            self.assertEqual(self.count(t),0)
        self.assertEqual(self.calls,[])
    def test_roles_scope_flag(self):
        raw=HEADER+ROW
        with self.assertRaises(PermissionError):preview(self.bot,4,raw)
        p=preview(self.bot,1,raw)
        self.bot.testers.remove(2)
        with self.assertRaises(PermissionError):apply(self.bot,1,raw,BATCH,p['fingerprint'])
        self.bot.testers.add(2)
        self.bot.audience_offline_enabled=False
        with self.assertRaises(PermissionError):preview(self.bot,1,raw)
    def test_invalid_csv(self):
        for raw in (HEADER,HEADER+ROW+ROW,HEADER+ROW.replace('tour_a','INVALID'),HEADER+ROW.replace('fixture_01',''),
                    HEADER+ROW.replace('fixture_01','https://invalid.test'),HEADER+ROW.replace('tours','invalid'),HEADER+ROW.replace('2,','02,'),
                    HEADER+ROW.replace('Synthetic Name','"Synthetic\\nName"')):
            if '\\nName' in raw:raw=raw.replace('\\nName','\nName')
            with self.assertRaises(ValueError):parse(raw)
    def test_unknown_source(self):
        with self.assertRaises(ValueError):preview(self.bot,1,HEADER+ROW.replace('tour_a','unknown'))
    def test_replace_cannot_mutate_journal(self):
        self.run_batch()
        self.db.execute('PRAGMA recursive_triggers=OFF')
        for sql in (
            "INSERT OR REPLACE INTO audience_sources(source_id,label,actor_id) VALUES ('tour_a','Changed',1)",
            "INSERT OR REPLACE INTO audience_batches(batch_id,actor_id,payload_digest,added) VALUES ('synthetic_onboard_01',1,'changed',0)",
            "INSERT OR REPLACE INTO audience_attribution(target_id,source_id,batch_id,actor_id) VALUES (2,'tour_a','synthetic_onboard_01',4)",
            "INSERT OR REPLACE INTO audience_onboarding_evidence(target_id,source_id,batch_id,evidence_ref,actor_id) VALUES (2,'tour_a','synthetic_onboard_01','changed',4)",
        ):
            with self.assertRaises(sqlite3.IntegrityError):
                with self.db:self.db.execute(sql)
        self.assertEqual(self.db.execute('SELECT evidence_ref FROM audience_onboarding_evidence').fetchone(),('fixture_01',))
    def test_existing_attribution_works_after_onboarding(self):
        self.run_batch()
        raw='target_id,source_id\n2,tour_b\n'
        p=link_preview(self.bot,1,raw)
        self.assertEqual(link_apply(self.bot,1,raw,'synthetic_link_0001',p['fingerprint'])['added'],1)
        self.assertEqual(self.count('audience_attribution'),2)
        self.assertEqual(self.count('prospects'),1)
        migrate_audience(self.db);migrate_onboarding(self.db)
        self.assertEqual(self.count('audience_onboarding_evidence'),1)
