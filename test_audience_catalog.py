import sqlite3
import unittest
from bot import Bot
from prospects import create
from audience import migrate_audience,register_source,preview,apply
from audience_evidence import migrate_evidence,register_tour,confirm_participation,record_consent,PURPOSE
from audience_catalog import catalog

class AudienceCatalogTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.bot=Bot(lambda *a,**k: self.fail('Provider call'),self.db,-1001234567890,{1,4},{2,3,5},supervisors={1})
        for i in (2,3,5):
            create(self.bot,1,dict(target_id=i,name='Same Name' if i!=5 else 'Hidden',source='Legacy',direction='tours'))
        migrate_audience(self.db);migrate_evidence(self.db)
        self.bot.audience_offline_enabled=True
        register_source(self.bot,1,'tour_a','Source A')
        register_source(self.bot,1,'tour_b','Source B')
        register_tour(self.bot,1,'tour_a','Tour A')
        raw='target_id,source_id\n2,tour_a\n2,tour_b\n3,tour_b\n'
        apply(self.bot,1,raw,'synthetic_batch_0001',preview(self.bot,1,raw)['fingerprint'])
        confirm_participation(self.bot,1,2,'tour_a','fixture_attendance',True)
        record_consent(self.bot,1,3,PURPOSE,'revoked',0,'fixture_revocation',True)
        self.bot.testers.remove(5)
    def test_scope_and_read_only(self):
        before=self.db.total_changes
        result=catalog(self.bot,1)
        self.assertEqual(result['total'],2)
        self.assertEqual({x['target_id'] for x in result['items']},{2,3})
        self.assertNotIn('fixture_',str(result))
        self.assertEqual(self.db.total_changes,before)
        self.assertTrue(all(not x['send_authorized'] for x in result['items']))
        with self.assertRaises(PermissionError):catalog(self.bot,4)
        self.bot.audience_offline_enabled=False
        with self.assertRaises(PermissionError):catalog(self.bot,1)
    def test_filters_and_search(self):
        self.assertEqual(catalog(self.bot,1,source='tour_a')['total'],1)
        self.assertEqual(catalog(self.bot,1,source='tour_b')['total'],2)
        self.assertEqual(catalog(self.bot,1,tour='tour_a')['total'],1)
        self.assertEqual(catalog(self.bot,1,consent='revoked')['total'],1)
        self.assertEqual(catalog(self.bot,1,search='same NAME')['total'],2)
        self.assertEqual(catalog(self.bot,1,search='hidden')['total'],0)
        self.assertEqual(catalog(self.bot,1,offset=2)['items'],[])
    def test_invalid_filters(self):
        for kw in (dict(source='missing'),dict(tour='missing'),dict(consent='all'),dict(offset=-1),dict(search=5)):
            with self.assertRaises(ValueError):catalog(self.bot,1,**kw)
    def test_bounded_scope(self):
        self.bot.testers.update(range(100,700))
        with self.assertRaises(ValueError):catalog(self.bot,1)
