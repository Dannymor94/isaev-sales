"""Closed pilot tests through the real delivery boundary; synthetic API only."""
import sqlite3
import unittest
from bot import Bot
from prospects import create,update
from audience import migrate_audience
from audience_onboarding import migrate_onboarding
from audience_evidence import migrate_evidence,record_consent,PURPOSE
from audience_policy import permission
from first_touch import prepare,mark,registry,copy_draft
from scenario_store import seed_default,attach,status,preview,approve

class AudiencePolicyTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.calls=[]
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4},{2,3},forum=True,supervisors={1})
        self.bot.bot_username='SyntheticBot'
        migrate_audience(self.db);migrate_onboarding(self.db);migrate_evidence(self.db)
        self.bot.audience_offline_enabled=True
        for target in (2,3):
            create(self.bot,1,dict(target_id=target,name='Synthetic',source='Fixture',direction='tours'))
            update(self.bot,1,dict(target_id=target,version=0,kind='permission_granted',note='Synthetic evidence'))
    def api(self,m,**kw):
        self.calls.append((m,kw))
        return {'message_thread_id':100+len(self.calls)} if m=='createForumTopic' else {'message_id':len(self.calls)}
    def message(self,n,uid,txt,thread=None,ref=None):
        chat=self.bot.admin_chat if uid in self.bot.admins else uid
        m={'chat':{'id':chat,'type':'supergroup' if chat<0 else 'private'},'from':{'id':uid,'first_name':'Synthetic'},'message_id':n,'text':txt}
        if thread is not None:m['message_thread_id']=thread
        if ref is not None:m['reply_to_message']={'message_id':ref,'message_thread_id':thread}
        self.bot.handle({'update_id':n,'message':m})
    def grant(self,target=2):
        return record_consent(self.bot,1,target,PURPOSE,'granted',0,'fixture_grant',True)
    def revoke(self,target=2):
        return record_consent(self.bot,1,target,PURPOSE,'revoked',1,'fixture_revoke',True)
    def deliveries(self):
        return [(m,k) for m,k in self.calls if m in ('sendMessage','copyMessage') and k.get('chat_id') in (2,3)]
    def test_initiative_denied_even_with_consent_and_current_service_reply_preserved(self):
        self.grant();self.revoke()
        self.message(1,2,'Туры и ретриты')
        thread,ref=self.db.execute('SELECT thread_id,message_id FROM reply_queue WHERE client_id=2').fetchone()
        self.calls.clear()
        self.message(2,1,'/send Synthetic initiative',thread)
        self.assertEqual(self.deliveries(),[])
        self.message(3,1,'Synthetic service reply',thread,ref)
        self.assertEqual([m for m,k in self.deliveries()],['copyMessage'])
        self.message(4,1,'Repeated old reply',thread,ref)
        self.assertEqual(len(self.deliveries()),1)
        self.assertEqual(permission(self.bot,2),'declined')
        self.assertEqual(permission(self.bot,3),'unknown')
    def test_legacy_off_unchanged(self):
        self.bot=Bot(self.api,sqlite3.connect(':memory:'),-1001234567890,{1,4},{2,3},forum=True,supervisors={1})
        self.addCleanup(self.bot.db.close)
        self.db=self.bot.db
        self.bot.audience_offline_enabled=False
        self.message(1,2,'Туры и ретриты')
        thread=self.db.execute('SELECT thread_id FROM client_topics WHERE client_id=2').fetchone()[0]
        self.calls.clear()
        self.message(2,1,'/send Synthetic service',thread)
        self.assertEqual([m for m,k in self.deliveries()],['sendMessage'])
    def test_invitation_grant_and_revocation(self):
        with self.assertRaises(PermissionError):
            with self.db:prepare(self.bot,1,2,'Fixture','tours',True)
        self.grant()
        with self.db:iid=prepare(self.bot,1,2,'Fixture','tours',True)
        row=registry(self.bot,1)['invitations'][0]
        self.assertTrue(row['copy_available'])
        self.assertIsNone(row['draft']);self.assertIsNone(row['url'])
        self.assertTrue(copy_draft(self.bot,1,iid,0)['draft'])
        with self.assertRaises(PermissionError):copy_draft(self.bot,4,iid,0)
        with self.assertRaises(ValueError):copy_draft(self.bot,1,iid,1)
        self.revoke()
        self.assertFalse(registry(self.bot,1)['invitations'][0]['copy_available'])
        self.assertIsNone(registry(self.bot,1)['invitations'][0]['draft'])
        with self.assertRaises(PermissionError):copy_draft(self.bot,1,iid,0)
        with self.assertRaises(PermissionError):
            with self.db:mark(self.bot,1,iid,0,'sent')
        with self.assertRaises(PermissionError):
            with self.db:prepare(self.bot,1,2,'Fixture','tours',True)
        self.assertEqual(self.calls,[])
    def test_scenario_revoke_invalidates_preview(self):
        self.message(1,2,'Туры и ретриты')
        deal=self.db.execute('SELECT id FROM deals WHERE client_id=2').fetchone()[0]
        seed_default(self.bot,1)
        s=status(self.bot,1,deal)
        self.assertFalse(s['can_attach'])
        self.grant();s=status(self.bot,1,deal)
        attach(self.bot,1,deal,s['deal_version'],s['latest']['digest'])
        p=preview(self.bot,1,deal,'begin',1)
        self.assertEqual(p['proposal']['action'],'draft')
        self.revoke()
        with self.assertRaises(ValueError):approve(self.bot,1,deal,'begin',1,'fixture_request_0001',p['fingerprint'])
        self.assertEqual(status(self.bot,1,deal)['permission'],'declined')
        self.assertNotEqual(preview(self.bot,1,deal,'begin',1)['proposal']['action'],'draft')
        self.assertEqual(self.db.execute('SELECT count(*) FROM scenario_transitions').fetchone()[0],0)

    def test_disable_and_restart_do_not_reopen_revoked_work(self):
        self.grant();self.revoke()
        self.bot.audience_offline_enabled=False
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4},{2,3},forum=True,supervisors={1})
        self.bot.bot_username='SyntheticBot'
        self.assertEqual(permission(self.bot,2),'declined')
        with self.assertRaises(PermissionError):
            with self.db:prepare(self.bot,1,2,'Fixture','tours',True)
        self.message(1,2,'Туры и ретриты')
        thread=self.db.execute('SELECT thread_id FROM client_topics WHERE client_id=2').fetchone()[0]
        self.calls.clear()
        self.message(2,1,'/send Synthetic initiative',thread)
        self.assertEqual(self.deliveries(),[])
    def test_legacy_followup_hidden_and_only_cancellation_allowed(self):
        from stable import save_followup,finish_followup
        from crm import registry
        self.message(1,2,'Туры и ретриты')
        deal,version=self.db.execute('SELECT id,version FROM deals WHERE client_id=2').fetchone()
        with self.db:self.db.execute('INSERT INTO followup_drafts(deal_id,text,due_at,actor_id) VALUES (?,?,?,?)',(deal,'Synthetic old draft','2026-01-01T10:00',1))
        row=registry(self.bot,1)['deals'][0]
        self.assertEqual(row['followup_text'],'')
        self.assertFalse(row['followup_ready'])
        with self.assertRaises(PermissionError):save_followup(self.bot,1,deal,version,'Synthetic','2026-12-10T12:00')
        with self.assertRaises(PermissionError):finish_followup(self.bot,1,deal,version,'sent_recorded')
        self.assertEqual(finish_followup(self.bot,1,deal,version,'cancelled'),version+1)
        self.assertEqual(self.db.execute('SELECT count(*) FROM followup_drafts').fetchone()[0],0)
