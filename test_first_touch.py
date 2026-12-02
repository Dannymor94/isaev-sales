import sqlite3
import unittest
from bot import Bot
from crm import dispatch
from test_topics_crm import TOKEN, sign


class FirstTouchTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.calls=[]
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4},{2,3},supervisors={1})
        self.bot.bot_username='SyntheticSalesBot'

    def api(self,method,**kwargs):
        self.calls.append((method,kwargs))
        return {'message_id':len(self.calls)}

    def rpc(self,op,actor=1,**kwargs):
        return dispatch(self.bot,TOKEN,dict(init_data=sign(actor),op=op,**kwargs))

    def prepare(self,target=2,actor=1,permission=True):
        return self.rpc('invite_prepare',actor=actor,target_id=target,source='TEST old tour',direction='tours',permission=permission)['id']

    def invite(self):
        return self.rpc('invitations')['invitations'][0]

    def start(self,n,uid,code):
        self.bot.handle({'update_id':n,'message':{'chat':{'id':uid,'type':'private'},'from':{'id':uid,'first_name':'Synthetic'},'message_id':n,'text':'/start '+code}})

    def test_prepare_no_network_and_duplicate(self):
        iid=self.prepare()
        self.assertEqual(self.prepare(),iid)
        d=self.invite()
        self.assertEqual(d['state'],'prepared')
        self.assertRegex(d['url'],r'^https://t\.me/SyntheticSalesBot\?start=i_[A-Za-z0-9_-]{24}$')
        self.assertEqual(self.calls,[])
        self.assertEqual(self.db.execute('SELECT count(*) FROM invitation_events').fetchone()[0],1)

    def test_full_path(self):
        iid=self.prepare();d=self.invite();code=d['url'].split('=')[1]
        self.rpc('invite_mark',id=iid,version=d['version'],state='sent')
        self.start(1,2,code);self.start(2,2,code)
        r=self.rpc('invitations')
        self.assertEqual(r['counts']['joined'],1)
        self.assertEqual(r['counts']['sent_recorded'],1)
        self.assertEqual(self.db.execute('SELECT source FROM clients WHERE id=2').fetchone()[0],'TEST old tour')
        self.assertEqual(self.db.execute('SELECT direction FROM deals').fetchall(),[('general',)])
        self.assertEqual(self.db.execute("SELECT count(*) FROM invitation_events WHERE state='joined'").fetchone()[0],1)

    def test_wrong_recipient(self):
        self.prepare();code=self.invite()['url'].split('=')[1]
        self.start(1,3,code)
        self.assertEqual(self.invite()['state'],'prepared')
        self.assertEqual(self.db.execute('SELECT source FROM clients WHERE id=3').fetchone()[0],'')

    def test_declined_is_terminal(self):
        iid=self.prepare();d=self.invite();code=d['url'].split('=')[1]
        self.rpc('invite_mark',id=iid,version=d['version'],state='declined')
        with self.assertRaises(PermissionError):self.prepare()
        self.start(1,2,code)
        self.assertEqual(self.invite()['state'],'declined')
        self.assertIsNone(self.invite()['url'])
        self.assertEqual(self.db.execute('SELECT count(*) FROM deals').fetchone()[0],0)

    def test_permission_and_allowlist(self):
        for target,actor,permission in [(2,4,True),(99,1,True),(2,1,False)]:
            with self.assertRaises(PermissionError):self.prepare(target,actor,permission)
        with self.assertRaises(PermissionError):self.rpc('invitations',actor=4)
        self.assertEqual(self.calls,[])

    def test_existing_source_preserved(self):
        self.start(1,2,'existing_source')
        self.prepare();self.start(2,2,self.invite()['url'].split('=')[1])
        self.assertEqual(self.db.execute('SELECT source FROM clients WHERE id=2').fetchone()[0],'existing_source')
        self.assertEqual(self.rpc('invitations')['counts']['sent_recorded'],0)
        self.assertEqual(self.invite()['state'],'joined')

    def test_stale_mark_rejected(self):
        iid=self.prepare();d=self.invite()
        self.rpc('invite_mark',id=iid,version=d['version'],state='sent')
        with self.assertRaises(ValueError):self.rpc('invite_mark',id=iid,version=d['version'],state='declined')
