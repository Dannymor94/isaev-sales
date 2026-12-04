import sqlite3
import unittest
from bot import Bot
from crm import dispatch
from test_topics_crm import TOKEN, sign
from core import open_deal

class ManagerControlsTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.calls=[]
        self.bot=self.new_bot()
        self.bot.handle({'update_id':1,'message':{'chat':{'id':2,'type':'private'},'from':{'id':2,'first_name':'Test'},'message_id':1,'text':'Книги'}})
        self.calls.clear()
    def new_bot(self):return Bot(self.api,self.db,-1001234567890,{1,4},{2},supervisors={1})
    def api(self,m,**kw):
        self.calls.append((m,kw));return {'message_id':len(self.calls)}
    def rpc(self,op,actor=1,**kw):return dispatch(self.bot,TOKEN,dict(init_data=sign(actor),op=op,**kw))
    def deal(self):return self.rpc('list')['deals'][0]
    def test_templates_permissions_version_archive_and_restart(self):
        initial=self.rpc('catalog')['templates']
        self.assertEqual(len(initial),5)
        with self.assertRaises(PermissionError):self.rpc('templates_admin',actor=4)
        with self.assertRaises(PermissionError):self.rpc('template_save',actor=4,name='x',text='x',active=True)
        a=self.rpc('template_save',name='Extra',text='Draft',active=True)
        self.rpc('template_save',id=a['id'],version=a['version'],name='Extra',text='Updated',active=False)
        with self.assertRaises(ValueError):self.rpc('template_save',id=a['id'],version=a['version'],name='Extra',text='stale',active=True)
        self.bot=self.new_bot()
        self.assertEqual(len(self.rpc('catalog')['templates']),5)
        self.assertEqual(len(self.rpc('templates_admin')['items']),6)
        self.assertEqual(self.db.execute('SELECT count(*) FROM template_events').fetchone()[0],2)
        self.assertEqual(self.calls,[])
    def test_reopen_preserves_payments_and_clears_old_actions(self):
        d=self.deal();i=d['id'];v=d['version']
        v=self.rpc('quote',id=i,version=v,product_id=None,price_rub=1000)['version']
        v=self.rpc('payment',id=i,version=v,amount_rub=500,note='Synthetic')['version']
        v=self.rpc('next_action',id=i,version=v,action='Old task',due_date='2026-12-01')['version']
        v=self.rpc('followup_save',id=i,version=v,text='Old draft',due_at='2026-12-01T10:00')['version']
        v=self.rpc('stage',id=i,version=v,stage='won')['version']
        with self.assertRaises(PermissionError):self.rpc('deal_reopen',actor=4,id=i,version=v,reason='test')
        with self.assertRaises(ValueError):self.rpc('stage',id=i,version=v,stage='working')
        self.rpc('deal_reopen',id=i,version=v,reason='Mistaken close')
        d=self.deal();self.assertEqual(d['stage'],'working')
        self.assertEqual(d['paid_rub'],500)
        self.assertEqual(d['next_action'],'')
        self.assertEqual(d['followup_text'],'')
        self.assertTrue(any(x['kind']=='correction' for x in self.rpc('client_detail',client_id=2)['history']['items']))
        with self.assertRaises(ValueError):self.rpc('deal_reopen',id=i,version=v,reason='stale')
        self.assertEqual(self.calls,[])
    def test_reopen_conflict(self):
        d=self.deal();v=self.rpc('stage',id=d['id'],version=d['version'],stage='lost')['version']
        with self.db:open_deal(self.db,2,d['direction'],d['product'])
        with self.assertRaises(ValueError):self.rpc('deal_reopen',id=d['id'],version=v,reason='Conflict')
        self.assertEqual(self.db.execute('SELECT stage FROM deals WHERE id=?',(d['id'],)).fetchone()[0],'lost')

    def test_shared_template_rejects_personal_invitation(self):
        code='i_'+'A'*24
        for name,body in [('Test','https://t.me/SyntheticBot?start='+code),(code,'Test'),('Test','https://t.me/SyntheticBot?start=%69%5F'+'A'*24)]:
            with self.assertRaises(ValueError):self.rpc('template_save',name=name,text=body,active=True)
        self.assertEqual(len(self.rpc('catalog')['templates']),5)
