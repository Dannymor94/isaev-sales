import hashlib
import hmac
import json
import sqlite3
import time
import unittest
from urllib.parse import urlencode

from bot import Bot
from crm import authenticate, dispatch
from topics import topic_client

TOKEN='synthetic-token-for-offline-tests'
def sign(actor,stamp=None):
    fields={'auth_date':str(int(time.time()) if stamp is None else stamp),'user':json.dumps({'id':actor}),'query_id':'synthetic'}
    secret=hmac.digest(b'WebAppData',TOKEN.encode(),'sha256')
    check='\n'.join(f'{k}={v}' for k,v in sorted(fields.items()))
    return urlencode(dict(fields,hash=hmac.new(secret,check.encode(),hashlib.sha256).hexdigest()))

class TopicCRMTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.calls=[]
        self.fail_topic=False
        self.bot=self.new_bot()

    def new_bot(self):
        return Bot(self.api,self.db,-1001234567890,{1,4,5},{2,3},forum=True,supervisors={1})

    def api(self,method,**kw):
        self.calls.append((method,kw))
        if method=='createForumTopic':
            if self.fail_topic: raise TimeoutError('Lost response')
            return {'message_thread_id':100+len(self.calls)}
        return {'message_id':len(self.calls)}

    def update(self,n,uid,text,thread=None,reply=None):
        chat=-1001234567890 if uid in {1,4,5} else uid
        m={'chat':{'id':chat,'type':'supergroup' if chat<0 else 'private'},'from':{'id':uid,'first_name':'Test <client>','username':'synthetic'},'message_id':n,'text':text}
        if thread is not None: m['message_thread_id']=thread
        if reply is not None:
            m['reply_to_message']={'message_id':reply}
            if thread is not None:m['reply_to_message']['message_thread_id']=thread
        self.bot.handle({'update_id':n,'message':m})

    def thread(self,uid):
        return self.db.execute('SELECT thread_id FROM client_topics WHERE client_id=?',(uid,)).fetchone()[0]

    def copied_route(self,uid):
        return self.db.execute('SELECT message_id FROM scoped_routes WHERE client_id=? ORDER BY message_id DESC',(uid,)).fetchone()[0]

    def crm(self,actor,op,**kwargs):
        return dispatch(self.bot,TOKEN,dict(init_data=sign(actor),op=op,**kwargs))

    def test_one_topic_and_card(self):
        self.update(1,2,'hi');self.update(2,2,'again')
        self.assertEqual(sum(m=='createForumTopic' for m,k in self.calls),1)
        self.assertEqual(sum(m=='sendMessage' for m,k in self.calls),1)
        self.assertEqual(self.db.execute('SELECT card_state FROM client_topics').fetchone()[0],'confirmed')
        self.assertEqual(self.db.execute('SELECT display_name,username FROM profiles').fetchone(),('Test <client>','synthetic'))
        self.assertEqual(self.db.execute('SELECT direction FROM deals').fetchall(),[('general',)])

    def test_two_topics_and_cross_reply_blocked(self):
        self.update(1,2,'hi');self.update(2,3,'hi')
        a,b=self.thread(2),self.thread(3)
        self.assertNotEqual(a,b)
        self.assertEqual(topic_client(self.db,self.bot.admin_chat,a),2)
        before=len(self.calls)
        self.update(3,4,'wrong',b,self.copied_route(2))
        self.update(4,4,'internal note',a)
        self.assertEqual(len(self.calls),before)
        self.update(5,4,'valid',a,self.copied_route(2))
        self.assertEqual([k['chat_id'] for m,k in self.calls if m=='copyMessage' and k['chat_id']>0],[2])

    def test_unknown_topic_blocks_recreation(self):
        self.fail_topic=True
        self.update(1,2,'hi')
        self.fail_topic=False
        self.bot=self.new_bot()
        self.update(2,2,'again')
        self.assertEqual(sum(m=='createForumTopic' for m,k in self.calls),1)
        self.assertEqual(self.db.execute('SELECT state FROM client_topics').fetchone()[0],'unknown')

    def test_claim_and_assignment(self):
        self.update(1,2,'Книги');t=self.thread(2);r=self.copied_route(2)
        self.update(2,4,'/claim',t)
        self.update(3,5,'reply',t,r)
        self.assertFalse(any(m=='copyMessage' and k['chat_id']>0 for m,k in self.calls))
        self.update(4,1,'/assign 5',t)
        self.update(5,5,'reply',t,r)
        self.assertEqual([k['chat_id'] for m,k in self.calls if m=='copyMessage' and k['chat_id']>0],[2])
        self.assertEqual(self.db.execute('SELECT owner_id FROM deals').fetchone()[0],5)

    def test_authentication(self):
        self.assertEqual(authenticate(sign(1),TOKEN,{1}),1)
        for data in (sign(2),sign(1,1),sign(1)+'&auth_date=1',sign(1).replace('synthetic','tampered')):
            with self.assertRaises(PermissionError):authenticate(data,TOKEN,{1})

    def test_visibility_and_stage_conflict(self):
        self.update(1,2,'Книги');self.update(2,3,'Туры и ретриты')
        self.update(3,4,'/claim',self.thread(2))
        visible=self.crm(4,'list')['deals']
        self.assertEqual(len(visible),1)
        self.assertEqual(visible[0]['client_id'],2)
        all_deals=self.crm(1,'list')['deals']
        self.assertEqual(len(all_deals),2)
        self.assertEqual(len(self.crm(1,'list',direction='books')['deals']),1)
        other=next(d for d in all_deals if d['client_id']==3)
        with self.assertRaises(PermissionError):
            self.crm(4,'stage',id=other['id'],version=other['version'],stage='working')
        d=visible[0]
        self.crm(4,'stage',id=d['id'],version=d['version'],stage='working')
        with self.assertRaises(ValueError):
            self.crm(4,'stage',id=d['id'],version=d['version'],stage='offered')

    def test_filter_counts_and_search(self):
        self.update(1,2,'Книги');self.update(2,3,'Туры и ретриты')
        d=self.crm(1,'list',direction='books')['deals'][0]
        self.crm(1,'stage',id=d['id'],version=d['version'],stage='working')
        filtered=self.crm(1,'list',stage='working',search='TEST <CLIENT>')
        self.assertEqual(filtered['total'],1)
        self.assertEqual(filtered['counts']['new'],1)
        self.assertEqual(filtered['counts']['working'],1)
        self.assertEqual(self.crm(5,'list')['counts']['new'],0)
        self.assertEqual(self.crm(1,'list',search='nonexistent')['total'],0)

    def test_closed_stage_and_stale_assignment(self):
        self.update(1,2,'Книги')
        d=self.crm(1,'list')['deals'][0]
        self.crm(1,'assign',id=d['id'],version=d['version'],profile_version=d['profile_version'],operator_id=4)
        with self.assertRaises(ValueError):
            self.crm(1,'assign',id=d['id'],version=d['version'],profile_version=d['profile_version'],operator_id=5)
        fresh=self.crm(1,'list')['deals'][0]
        self.crm(1,'stage',id=fresh['id'],version=fresh['version'],stage='won')
        closed=self.crm(1,'list')['deals'][0]
        with self.assertRaises(ValueError):
            self.crm(1,'assign',id=closed['id'],version=closed['version'],profile_version=closed['profile_version'],operator_id=5)
        with self.assertRaises(ValueError):
            self.crm(1,'stage',id=closed['id'],version=closed['version'],stage='new')

    def test_restart_reuses_topic(self):
        self.update(1,2,'hi')
        first=self.thread(2)
        self.bot=self.new_bot()
        self.update(2,2,'again')
        self.assertEqual(self.thread(2),first)
        self.assertEqual(sum(m=='createForumTopic' for m,k in self.calls),1)

    def test_removed_tester_hidden(self):
        self.update(1,2,'Книги')
        deal=self.crm(1,'list')['deals'][0]
        self.bot.testers.remove(2)
        self.assertEqual(self.crm(1,'list')['total'],0)
        with self.assertRaises(PermissionError):
            self.crm(1,'stage',id=deal['id'],version=deal['version'],stage='working')
