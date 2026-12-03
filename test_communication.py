import sqlite3
import unittest
from bot import Bot
from crm import dispatch
from test_topics_crm import TOKEN, sign
from topics import refresh_card


class CommunicationTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.calls=[]
        self.fail=False
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4,5},{2,3},forum=True,supervisors={1})
        self.bot.crm_url='https://example.invalid/crm?v=06b'
        self.bot.bot_username='SyntheticBot'

    def api(self,method,**kw):
        self.calls.append((method,kw))
        if method=='pinChatMessage':return True
        if method=='createForumTopic':return {'message_thread_id':100+len(self.calls)}
        if self.fail and method=='sendMessage' and kw['chat_id']==2:raise TimeoutError()
        return {'message_id':len(self.calls)}

    def msg(self,n,uid,text,thread=None,reply=None):
        chat=self.bot.admin_chat if thread is not None else uid
        m={'chat':{'id':chat,'type':'supergroup' if chat<0 else 'private'},'from':{'id':uid,'first_name':'Test'},'message_id':n,'text':text}
        if thread is not None:m['message_thread_id']=thread
        if reply is not None:m['reply_to_message']={'message_id':reply,'message_thread_id':thread}
        self.bot.handle({'update_id':n,'message':m})

    def call(self,op,actor=1,**kw):
        return dispatch(self.bot,TOKEN,dict(init_data=sign(actor),op=op,**kw))

    def thread(self,uid):
        return self.db.execute('SELECT thread_id FROM client_topics WHERE client_id=?',(uid,)).fetchone()[0]

    def test_pins_and_links_exact_card(self):
        self.msg(1,2,'Hi')
        mid=self.db.execute('SELECT message_id FROM topic_cards WHERE client_id=2').fetchone()[0]
        self.assertEqual([k['message_id'] for m,k in self.calls if m=='pinChatMessage'],[mid])
        d=self.call('list')['deals'][0]
        card=next(k for m,k in self.calls if m=='sendMessage' and k.get('reply_markup',{}).get('inline_keyboard'))
        self.assertEqual(card['reply_markup']['inline_keyboard'][0][0]['url'],'https://t.me/SyntheticBot?start=crm_d_'+str(d['id']))
        refresh_card(self.bot,2)
        self.assertEqual(sum(m=='pinChatMessage' for m,k in self.calls),1)
        self.msg(2,1,'/start crm_d_'+str(d['id']))
        self.assertIn('deal='+str(d['id']),self.calls[-1][1]['reply_markup']['inline_keyboard'][0][0]['web_app']['url'])
        self.msg(3,4,'/start crm_d_'+str(d['id']))
        self.assertEqual(self.calls[-1][1]['text'],'Сделка недоступна.')
        self.msg(4,3,'/start crm_d_'+str(d['id']))
        self.assertIsNone(self.db.execute('SELECT id FROM clients WHERE id=3').fetchone())

    def test_initiative_scope_and_no_replay(self):
        self.msg(1,2,'Hi');self.msg(2,3,'Other')
        t=self.thread(2)
        self.calls.clear()
        self.msg(3,4,'internal note',t)
        self.assertEqual(self.calls,[])
        self.msg(4,4,'/send Follow up',t)
        self.assertEqual([k['text'] for m,k in self.calls if m=='sendMessage' and k['chat_id']==2],['Follow up'])
        self.assertEqual(self.call('reply_queue')['total'],2)
        self.msg(4,4,'/send Follow up',t)
        self.msg(5,5,'/send Wrong owner',t)
        self.assertEqual([k['text'] for m,k in self.calls if m=='sendMessage' and k['chat_id']==2],['Follow up'])
        self.fail=True;self.msg(6,4,'/send Uncertain',t)
        self.fail=False;self.msg(7,4,'/send Uncertain',t)
        self.assertEqual([k['text'] for m,k in self.calls if m=='sendMessage' and k['chat_id']==2],['Follow up','Uncertain'])
        self.assertEqual(self.call('incidents')['total'],1)
        self.call('incident_review',id=6,note='Verified')
        self.msg(8,4,'/send New message',t)
        self.assertEqual([k['text'] for m,k in self.calls if m=='sendMessage' and k['chat_id']==2][-1],'New message')

    def test_exact_deal_filter_permission(self):
        self.msg(1,2,'Hi');self.msg(2,3,'Other')
        d=next(x for x in self.call('list')['deals'] if x['client_id']==2)
        self.assertEqual([x['client_id'] for x in self.call('list',deal_id=d['id'])['deals']],[2])
        with self.assertRaises(PermissionError):self.call('list',actor=4,deal_id=d['id'])
        self.assertGreaterEqual(self.call('reply_queue')['clients'][0]['waiting_minutes'],0)
