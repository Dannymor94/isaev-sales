import sqlite3
import unittest
from bot import Bot
from crm import dispatch
from test_topics_crm import TOKEN, sign
from stable import contact_blocked

class ProspectTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.calls=[]
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4},{2,3},supervisors={1})
        self.bot.bot_username='SyntheticBot'
    def api(self,m,**kw):
        self.calls.append((m,kw));return {'message_id':len(self.calls)}
    def rpc(self,op,actor=1,**kw):
        return dispatch(self.bot,TOKEN,dict(init_data=sign(actor),op=op,**kw))
    def create(self,target=2,actor=1):
        return self.rpc('prospect_create',actor=actor,target_id=target,name='Test',source='Old tour',direction='tours')
    def item(self):
        return self.rpc('prospects')['items'][0]
    def event(self,kind,version):
        return self.rpc('prospect_event',target_id=2,version=version,kind=kind,note='Synthetic evidence')
    def test_prejoin_consent_and_invite(self):
        self.create();self.create()
        self.assertEqual(self.db.execute('SELECT count(*) FROM clients').fetchone()[0],0)
        self.assertEqual(self.item()['permission'],'unknown')
        with self.assertRaises(PermissionError):self.rpc('invite_prepare',target_id=2,source='test',direction='tours',permission=True)
        with self.assertRaises(PermissionError):self.event('contacted',0)
        self.event('permission_granted',0)
        self.event('contacted',1)
        self.rpc('prospect_invite',target_id=2,version=2)
        self.assertEqual(self.item()['invitation_state'],'prepared')
        self.assertEqual(self.calls,[])
        link=self.rpc('invitations')['invitations'][0]['url']
        self.bot.handle({'update_id':1,'message':{'chat':{'id':2,'type':'private'},'from':{'id':2,'first_name':'Test'},'message_id':1,'text':'/start '+link.split('=')[1]}})
        self.assertEqual(self.item()['invitation_state'],'joined')
        self.assertTrue(self.item()['profile_exists'])
    def test_refusal_and_stale(self):
        self.create()
        self.event('permission_granted',0)
        self.rpc('prospect_invite',target_id=2,version=1)
        self.event('declined',1)
        self.assertTrue(contact_blocked(self.db,2))
        self.assertEqual(self.item()['permission'],'declined')
        self.assertIsNone(self.rpc('invitations')['invitations'][0]['url'])
        with self.assertRaises(PermissionError):self.event('permission_granted',2)
        with self.assertRaises(ValueError):self.event('note',1)
        self.assertEqual(self.calls,[])
    def test_scope_and_search(self):
        with self.assertRaises(PermissionError):self.create(99)
        with self.assertRaises(PermissionError):self.create(actor=4)
        self.create()
        with self.assertRaises(PermissionError):self.rpc('prospects',actor=4)
        self.assertEqual(self.rpc('prospects',search='old TOUR')['total'],1)
        self.assertEqual(self.rpc('prospects',search='missing')['total'],0)
        self.bot.testers.remove(2)
        self.assertEqual(self.rpc('prospects')['total'],0)

    def test_client_stop_resume_does_not_restore_outreach_consent(self):
        self.create()
        self.event('permission_granted',0)
        for n,command in [(1,'/stop'),(2,'/resume')]:
            self.bot.handle({'update_id':n,'message':{'chat':{'id':2,'type':'private'},'from':{'id':2,'first_name':'Test'},'message_id':n,'text':command}})
        self.assertFalse(contact_blocked(self.db,2))
        self.assertEqual(self.item()['permission'],'declined')
        with self.assertRaises(PermissionError):self.rpc('prospect_invite',target_id=2,version=self.item()['version'])
        with self.assertRaises(PermissionError):self.rpc('invite_prepare',target_id=2,source='test',direction='tours',permission=True)
