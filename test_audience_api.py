"""Actual CRM authorization and offline audience RPC contract."""
import hashlib
import hmac
import json
import sqlite3
import time
import unittest
from urllib.parse import urlencode

from bot import Bot
from crm import dispatch
from prospects import create
from audience import migrate_audience
from audience_onboarding import migrate_onboarding
from audience_evidence import migrate_evidence

TOKEN='synthetic-local-token'

def signed(actor):
    values={'auth_date':str(int(time.time())),'user':json.dumps({'id':actor})}
    check='\n'.join(f'{k}={v}' for k,v in sorted(values.items()))
    key=hmac.digest(b'WebAppData',TOKEN.encode(),'sha256')
    values['hash']=hmac.new(key,check.encode(),hashlib.sha256).hexdigest()
    return urlencode(values)

class AudienceApiTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.bot=Bot(lambda *a,**k:self.fail('Provider call'),self.db,-1001234567890,{1,4},{2,3},supervisors={1})
        create(self.bot,1,dict(target_id=2,name='Synthetic',source='Legacy',direction='tours'))
        migrate_audience(self.db);migrate_onboarding(self.db);migrate_evidence(self.db)
        self.owner=dispatch(self.bot,TOKEN,{'op':'session_start','init_data':signed(1)})['session']
        self.operator=dispatch(self.bot,TOKEN,{'op':'session_start','init_data':signed(4)})['session']
    def call(self,op,session=None,**kw):
        return dispatch(self.bot,TOKEN,dict(op=op,session=session or self.owner,**kw))
    def enable(self):
        self.bot.audience_offline_enabled=True
        self.call('audience_source_register',source_id='fixture',label='Test source')
    def test_default_off_and_request_cannot_enable(self):
        self.assertFalse(self.call('list')['audience_enabled'])
        with self.assertRaises(PermissionError):
            self.call('audience_catalog',audience_offline_enabled=True)
        self.assertFalse(getattr(self.bot,'audience_offline_enabled',False))
    def test_scope_and_sessions(self):
        self.enable()
        self.assertTrue(self.call('list')['audience_enabled'])
        self.assertFalse(self.call('list',self.operator)['audience_enabled'])
        for op in ('audience_catalog','audience_source_register','audience_preview','audience_apply','audience_tour_register','audience_participation_confirm','audience_consent_record','audience_lifecycle_inventory','audience_participation_retract'):
            with self.assertRaises(PermissionError):self.call(op,self.operator)
            with self.assertRaises(PermissionError):self.call(op,'invalid')
        self.call('session_end')
        with self.assertRaises(PermissionError):self.call('audience_catalog')
    def test_existing_preview_apply_and_replay(self):
        self.enable()
        raw='target_id,source_id\n2,fixture\n'
        p=self.call('audience_preview',mode='existing',csv=raw)
        self.assertEqual(p['new'],1)
        self.assertEqual(self.db.execute('SELECT count(*) FROM audience_attribution').fetchone()[0],0)
        kw=dict(mode='existing',csv=raw,batch_id='fixture_batch_00001',fingerprint=p['fingerprint'])
        self.assertEqual(self.call('audience_apply',**kw)['added'],1)
        self.assertTrue(self.call('audience_apply',**kw)['replayed'])
        row=self.call('audience_catalog',source='fixture')['items'][0]
        self.assertFalse(row['send_authorized'])
        self.assertEqual(row['target_id'],2)
    def test_new_contact_stale_and_atomic(self):
        self.enable()
        raw='target_id,name,source_id,direction,evidence_ref\n3,Test person,fixture,tours,fixture_01\n'
        p=self.call('audience_preview',mode='new',csv=raw)
        self.assertEqual(p['rows'],1)
        with self.assertRaises(ValueError):
            self.call('audience_apply',mode='new',csv=raw.replace('Test person','Changed'),batch_id='fixture_batch_00002',fingerprint=p['fingerprint'])
        self.assertEqual(self.db.execute('SELECT count(*) FROM prospects WHERE target_id=3').fetchone()[0],0)
        kw=dict(mode='new',csv=raw,batch_id='fixture_batch_00002',fingerprint=p['fingerprint'])
        self.assertEqual(self.call('audience_apply',**kw)['added'],1)
        self.assertTrue(self.call('audience_apply',**kw)['replayed'])
        row=self.call('audience_catalog',search='Test person')['items'][0]
        self.assertEqual(row['legacy_permission'],'unknown')
        self.assertFalse(row['send_authorized'])
    def test_disable_revokes_all_audience_access(self):
        self.enable()
        self.bot.audience_offline_enabled=False
        self.assertFalse(self.call('list')['audience_enabled'])
        with self.assertRaises(PermissionError):self.call('audience_catalog')
        with self.assertRaises(PermissionError):self.call('audience_preview',mode='existing',csv='test')
    def test_no_send_operation_or_unrecognized_mode(self):
        self.enable()
        for op,kw in [('audience_send',{}),('audience_preview',{'mode':'other'}),('audience_apply',{'mode':None})]:
            with self.assertRaises(ValueError):self.call(op,**kw)

    def test_participation_and_consent_via_authenticated_api(self):
        self.enable()
        self.call('audience_tour_register',tour_id='tour_a',label='Test tour')
        self.call('audience_participation_confirm',target_id=2,tour_id='tour_a',evidence_ref='fixture_01',verified=True)
        row=self.call('audience_catalog')['items'][0]
        self.assertEqual(row['tours'],[{'id':'tour_a','label':'Test tour'}])
        self.assertEqual((row['consent_decision'],row['consent_version']),('unknown',0))
        kw=dict(target_id=2,purpose='tour_marketing',decision='granted',version=0,evidence_ref='fixture_02',verified=True)
        self.call('audience_consent_record',**kw)
        with self.assertRaises(ValueError):self.call('audience_consent_record',**kw)
        row=self.call('audience_catalog')['items'][0]
        self.assertEqual((row['consent_decision'],row['consent_version']),('granted',1))
        self.assertFalse(row['eligible_for_review'])
        self.assertFalse(row['send_authorized'])
        self.call('audience_consent_record',**dict(kw,decision='revoked',version=1))
        row=self.call('audience_catalog')['items'][0]
        self.assertEqual((row['consent_decision'],row['consent_version']),('revoked',2))
        self.assertEqual(row['legacy_permission'],'unknown')
        with self.assertRaises(PermissionError):self.call('audience_consent_record',**dict(kw,version=2))
    def test_evidence_review_required_and_blocked_contact_can_revoke(self):
        from prospects import update
        self.enable()
        self.call('audience_tour_register',tour_id='tour_a',label='Test tour')
        kw=dict(target_id=2,purpose='tour_marketing',decision='granted',version=0,evidence_ref='fixture_01',verified=False)
        with self.assertRaises(PermissionError):self.call('audience_consent_record',**kw)
        with self.assertRaises(PermissionError):self.call('audience_participation_confirm',target_id=2,tour_id='tour_a',evidence_ref='fixture_01',verified=False)
        update(self.bot,1,dict(target_id=2,version=0,kind='declined',note='Synthetic refusal'))
        with self.assertRaises(PermissionError):self.call('audience_consent_record',**dict(kw,verified=True))
        self.call('audience_consent_record',**dict(kw,decision='revoked',verified=True))
        row=self.call('audience_catalog')['items'][0]
        self.assertEqual((row['consent'],row['consent_decision'],row['consent_version']),('blocked','revoked',1))

    def test_lifecycle_inventory_read_only_scoped_and_incomplete(self):
        self.enable()
        raw='target_id,source_id\n2,fixture\n'
        p=self.call('audience_preview',mode='existing',csv=raw)
        self.call('audience_apply',mode='existing',csv=raw,batch_id='fixture_batch_00001',fingerprint=p['fingerprint'])
        before=self.db.total_changes
        report=self.call('audience_lifecycle_inventory',target_id=2)
        self.assertEqual(report['counts']['prospects'],1)
        self.assertEqual(report['counts']['audience_attribution'],1)
        self.assertEqual(report['counts']['shared_batches'],1)
        self.assertEqual(report['counts']['deals'],0)
        self.assertFalse(report['complete'])
        self.assertFalse(report['deletion_authorized'])
        self.assertTrue(report['external_review_required'])
        self.assertEqual(before,self.db.total_changes)
        with self.assertRaises(PermissionError):self.call('audience_lifecycle_inventory',target_id=99)
        with self.assertRaises(ValueError):self.call('audience_lifecycle_inventory',target_id=3)

    def test_participation_retraction_is_terminal_and_excluded_from_filter(self):
        self.enable()
        self.call('audience_tour_register',tour_id='tour_a',label='Test tour')
        self.call('audience_participation_confirm',target_id=2,tour_id='tour_a',evidence_ref='fixture_01',verified=True)
        kw=dict(target_id=2,tour_id='tour_a',evidence_ref='fixture_retract',verified=True)
        with self.assertRaises(PermissionError):self.call('audience_participation_retract',**dict(kw,verified=False))
        self.assertFalse(self.call('audience_participation_retract',**kw)['replayed'])
        self.assertTrue(self.call('audience_participation_retract',**kw)['replayed'])
        with self.assertRaises(ValueError):self.call('audience_participation_retract',**dict(kw,evidence_ref='other'))
        with self.assertRaises(ValueError):self.call('audience_participation_confirm',target_id=2,tour_id='tour_a',evidence_ref='fixture_01',verified=True)
        self.assertEqual(self.call('audience_catalog',tour='tour_a')['total'],0)
        row=self.call('audience_catalog')['items'][0]
        self.assertEqual(row['tours'],[])
        self.assertEqual(row['retracted_tour_ids'],['tour_a'])
        self.assertEqual(row['consent_decision'],'unknown')
        report=self.call('audience_lifecycle_inventory',target_id=2)
        self.assertEqual(report['counts']['audience_participation'],1)
        self.assertEqual(report['counts']['audience_participation_retractions'],1)
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db:self.db.execute('DELETE FROM audience_participation_retractions')
