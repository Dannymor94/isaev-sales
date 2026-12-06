import sqlite3
import unittest
from bot import Bot
from prospects import create, update
from audience import migrate_audience, register_source, preview, apply, parse_csv

HEADER = 'target_id,source_id\n'
BATCH = 'synthetic_batch_0001'

class AudienceFoundationTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.calls = []
        self.bot = Bot(self.api,self.db,-1001234567890,{1,4},{2,3,5},supervisors={1})
        for target in (2,3):
            create(self.bot,1,dict(target_id=target,name='Same Name',source='Legacy',direction='tours'))
        migrate_audience(self.db)
        self.bot.audience_offline_enabled = True
        register_source(self.bot,1,'tour_a','Synthetic A')
        register_source(self.bot,1,'tour_b','Synthetic B')
    def api(self,m,**kw):
        self.calls.append((m,kw))
        return {'message_id':len(self.calls)}
    def count(self,table):
        return self.db.execute('SELECT count(*) FROM '+table).fetchone()[0]
    def run_batch(self,raw,key=BATCH):
        return apply(self.bot,1,raw,key,preview(self.bot,1,raw)['fingerprint'])
    def test_migration_repeat_preserves_legacy(self):
        old = self.db.execute('SELECT * FROM prospects ORDER BY target_id').fetchall()
        migrate_audience(self.db)
        self.assertEqual(self.db.execute('SELECT * FROM prospects ORDER BY target_id').fetchall(),old)
        self.assertEqual(self.count('audience_sources'),2)
    def test_preview_read_only_and_multiple_sources(self):
        raw=HEADER+'2,tour_a\n2,tour_b\n3,tour_a\n'
        p=preview(self.bot,1,raw)
        self.assertEqual(p['new'],3)
        self.assertEqual(self.count('audience_attribution'),0)
        self.assertEqual(apply(self.bot,1,raw,BATCH,p['fingerprint'])['added'],3)
        self.assertEqual(self.count('prospects'),2)
        self.assertEqual(self.count('clients'),0)
        self.assertEqual(self.db.execute('SELECT DISTINCT permission,source,version FROM prospects').fetchall(),[('unknown','Legacy',0)])
        self.assertEqual(self.calls,[])
    def test_replay_and_conflicting_reuse(self):
        raw=HEADER+'2,tour_a\n'
        p=preview(self.bot,1,raw)
        apply(self.bot,1,raw,BATCH,p['fingerprint'])
        self.assertTrue(apply(self.bot,1,raw,BATCH,p['fingerprint'])['replayed'])
        other=HEADER+'2,tour_b\n'
        with self.assertRaises(ValueError):self.run_batch(other)
        self.assertEqual(self.count('audience_attribution'),1)
        self.assertEqual(self.count('audience_batches'),1)
    def test_duplicate_association_new_batch(self):
        raw=HEADER+'2,tour_a\n'
        self.run_batch(raw)
        self.assertEqual(self.run_batch(raw,'synthetic_batch_0002')['added'],0)
        self.assertEqual(self.count('audience_attribution'),1)
    def test_unknown_source_and_unknown_prospect(self):
        for raw in (HEADER+'2,tour_a\n3,unknown\n',HEADER+'2,tour_a\n5,tour_b\n'):
            with self.assertRaises(ValueError):preview(self.bot,1,raw)
        self.assertEqual(self.count('audience_attribution'),0)
    def test_stale_preview_and_refusal(self):
        raw=HEADER+'2,tour_a\n3,tour_b\n'
        p=preview(self.bot,1,raw)
        update(self.bot,1,dict(target_id=3,version=0,kind='note',note='Synthetic'))
        with self.assertRaises(ValueError):apply(self.bot,1,raw,BATCH,p['fingerprint'])
        p=preview(self.bot,1,raw)
        update(self.bot,1,dict(target_id=3,version=1,kind='declined',note='Synthetic refusal'))
        with self.assertRaises(PermissionError):apply(self.bot,1,raw,BATCH,p['fingerprint'])
        self.assertEqual(self.count('audience_batches'),0)
        self.assertEqual(self.count('audience_attribution'),0)
    def test_transaction_rolls_back_after_insert_failure(self):
        raw=HEADER+'2,tour_a\n3,tour_b\n'
        p=preview(self.bot,1,raw)
        self.db.execute("""CREATE TRIGGER fail_second BEFORE INSERT ON audience_attribution
            WHEN NEW.target_id=3 BEGIN SELECT RAISE(ABORT,'Synthetic failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):apply(self.bot,1,raw,BATCH,p['fingerprint'])
        self.assertEqual(self.count('audience_batches'),0)
        self.assertEqual(self.count('audience_attribution'),0)
    def test_scope_and_disabled(self):
        raw=HEADER+'2,tour_a\n'
        with self.assertRaises(PermissionError):preview(self.bot,4,raw)
        p=preview(self.bot,1,raw)
        self.bot.testers.remove(2)
        with self.assertRaises(PermissionError):apply(self.bot,1,raw,BATCH,p['fingerprint'])
        self.bot.audience_offline_enabled=False
        with self.assertRaises(PermissionError):register_source(self.bot,1,'new','New')
        with self.assertRaises(PermissionError):preview(self.bot,1,raw)
    def test_csv_strict(self):
        for raw in ('',HEADER,HEADER+'2,tour_a\n2,tour_a\n',HEADER+'02,tour_a\n',
                    HEADER+'2,=formula\n',HEADER+'2,tour_a,extra\n',HEADER+'2,"tour_a\n',
                    HEADER+'2,tour_a\n'*101,'x'*32769):
            with self.assertRaises(ValueError):parse_csv(raw)
    def test_immutable_provenance(self):
        self.run_batch(HEADER+'2,tour_a\n')
        for sql in ("UPDATE audience_sources SET label='other'","DELETE FROM audience_attribution",
                    "UPDATE audience_batches SET added=8"):
            with self.assertRaises(sqlite3.IntegrityError):
                with self.db:self.db.execute(sql)
        self.assertEqual(self.count('audience_attribution'),1)
    def test_source_registration_idempotent(self):
        register_source(self.bot,1,'tour_a','Synthetic A')
        with self.assertRaises(ValueError):register_source(self.bot,1,'tour_a','Different')
        self.assertEqual(self.count('audience_sources'),2)
    def test_refusal_prevents_replay_and_keeps_history(self):
        raw=HEADER+'2,tour_a\n'
        p=preview(self.bot,1,raw)
        apply(self.bot,1,raw,BATCH,p['fingerprint'])
        update(self.bot,1,dict(target_id=2,version=0,kind='declined',note='Synthetic refusal'))
        with self.assertRaises(PermissionError):apply(self.bot,1,raw,BATCH,p['fingerprint'])
        self.assertEqual(self.count('audience_attribution'),1)
        self.assertEqual(self.calls,[])
