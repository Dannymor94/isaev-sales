import sqlite3
import unittest
from bot import Bot
from prospects import create,update
from stable import set_contact
from audience import migrate_audience,register_source,preview,apply
from audience_evidence import (migrate_evidence,register_tour,confirm_participation,
                               record_consent,marketing_status,PURPOSE)

class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.calls=[]
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4},{2,3},supervisors={1})
        create(self.bot,1,dict(target_id=2,name='Synthetic',source='Legacy',direction='tours'))
        migrate_audience(self.db);migrate_evidence(self.db)
        self.bot.audience_offline_enabled=True
        register_source(self.bot,1,'tour_a','Source')
        register_tour(self.bot,1,'tour_a','Synthetic tour')
    def api(self,m,**kw):
        self.calls.append((m,kw))
        return {'message_id':len(self.calls)}
    def consent(self,decision='granted',version=0,**kw):
        return record_consent(self.bot,kw.get('actor',1),kw.get('target',2),
                              kw.get('purpose',PURPOSE),decision,version,
                              kw.get('evidence','fixture_consent'),kw.get('verified',True))
    def status(self):
        return marketing_status(self.bot,1,2)
    def grant_legacy(self):
        update(self.bot,1,dict(target_id=2,version=0,kind='permission_granted',note='Synthetic evidence'))
    def test_source_not_participation_or_consent(self):
        raw='target_id,source_id\n2,tour_a\n'
        apply(self.bot,1,raw,'synthetic_batch_0001',preview(self.bot,1,raw)['fingerprint'])
        self.assertEqual(self.db.execute('SELECT count(*) FROM audience_participation').fetchone()[0],0)
        self.assertEqual(self.status()['decision'],'unknown')
    def test_participation_separate_and_idempotent(self):
        self.assertFalse(confirm_participation(self.bot,1,2,'tour_a','fixture_attendance',True)['replayed'])
        self.assertTrue(confirm_participation(self.bot,1,2,'tour_a','fixture_attendance',True)['replayed'])
        self.assertEqual(self.status()['decision'],'unknown')
        with self.assertRaises(ValueError):confirm_participation(self.bot,1,2,'tour_a','other',True)
        self.assertEqual(self.calls,[])
    def test_two_independent_gates(self):
        self.consent()
        self.assertFalse(self.status()['eligible_for_review'])
        self.grant_legacy()
        self.assertTrue(self.status()['eligible_for_review'])
        self.assertFalse(self.status()['send_authorized'])
        self.assertEqual(self.calls,[])
    def test_legacy_permission_alone_insufficient(self):
        self.grant_legacy()
        self.assertFalse(self.status()['eligible_for_review'])
    def test_revocation_terminal_and_cas(self):
        self.grant_legacy();self.consent()
        with self.assertRaises(ValueError):self.consent('revoked',0)
        self.consent('revoked',1)
        self.assertFalse(self.status()['eligible_for_review'])
        with self.assertRaises(PermissionError):self.consent('granted',2)
        self.assertEqual(self.status()['legacy_permission'],'granted')
    def test_global_refusal_overrides_and_resume(self):
        self.grant_legacy();self.consent()
        with self.db:
            set_contact(self.db,2,1,True,'synthetic')
            set_contact(self.db,2,2,False,'synthetic')
        self.assertFalse(self.status()['eligible_for_review'])
        self.assertFalse(self.status()['send_authorized'])
    def test_revocation_before_grant(self):
        self.consent('revoked')
        with self.assertRaises(PermissionError):self.consent('granted',1)
    def test_scope_and_explicit_review(self):
        for kw in (dict(actor=4),dict(target=99),dict(verified=False)):
            with self.assertRaises(PermissionError):self.consent(**kw)
        with self.assertRaises(ValueError):self.consent(target=3)
        with self.assertRaises(PermissionError):confirm_participation(self.bot,1,2,'tour_a','fixture',False)
        self.bot.audience_offline_enabled=False
        with self.assertRaises(PermissionError):self.status()
    def test_invalid_purpose_evidence_version(self):
        for kw in (dict(purpose='service'),dict(evidence='https://invalid.test'),dict(version=True)):
            with self.assertRaises(ValueError):self.consent(**kw)
    def test_immutable_and_repeat_migration(self):
        self.consent()
        migrate_evidence(self.db)
        for sql in ("UPDATE audience_consent_events SET decision='revoked'",
                    "DELETE FROM audience_consent_events",
                    "INSERT OR REPLACE INTO audience_consent_events(target_id,purpose,version,decision,evidence_ref,actor_id) VALUES (2,'tour_marketing',1,'revoked','fake',1)"):
            with self.assertRaises(sqlite3.IntegrityError):
                with self.db:self.db.execute(sql)
        self.assertEqual(self.status()['decision'],'granted')
