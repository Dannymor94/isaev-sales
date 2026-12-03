import sqlite3
import unittest
from bot import Bot
from crm import dispatch
from test_topics_crm import TOKEN, sign
from topics import migrate_topics, refresh_card


class CardSyncTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.calls=[]
        self.fail_edit=False
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4},{2,3},forum=True,supervisors={1})

    def api(self,method,**kw):
        self.calls.append((method,kw))
        if method=='createForumTopic':return {'message_thread_id':100+len(self.calls)}
        if method=='editMessageText' and self.fail_edit:raise TimeoutError()
        return {'message_id':len(self.calls)}

    def incoming(self,n,uid,text):
        self.bot.handle({'update_id':n,'message':{'chat':{'id':uid,'type':'private'},'from':{'id':uid,'first_name':'Test'},'message_id':n,'text':text}})

    def call(self,op,actor=1,**kw):
        return dispatch(self.bot,TOKEN,dict(init_data=sign(actor),op=op,**kw))

    def deal(self):
        return self.call('list')['deals'][0]

    def card(self,uid):
        return self.db.execute('SELECT message_id FROM topic_cards WHERE client_id=?',(uid,)).fetchone()[0]

    def test_edit_exact_card_not_new_message(self):
        self.incoming(1,2,'Книги');a=self.card(2)
        self.incoming(2,3,'Туры и ретриты');b=self.card(3)
        self.assertNotEqual(a,b)
        d=next(x for x in self.call('list')['deals'] if x['client_id']==2)
        self.calls.clear()
        self.call('stage',id=d['id'],version=d['version'],stage='working')
        self.assertEqual(len(self.calls),1)
        m,k=self.calls[0]
        self.assertEqual((m,k['message_id']),('editMessageText',a))
        self.assertIn('Книги — В работе',k['text'])
        self.assertNotIn('Туры',k['text'])
        self.assertTrue(refresh_card(self.bot,2))
        self.assertEqual(len(self.calls),1)

    def test_failed_edit_preserves_deal(self):
        self.incoming(1,2,'Книги');self.fail_edit=True;d=self.deal()
        self.call('stage',id=d['id'],version=d['version'],stage='working')
        self.assertEqual(self.deal()['stage'],'working')
        self.fail_edit=False;self.calls.clear()
        self.assertTrue(refresh_card(self.bot,2))
        self.assertEqual(self.calls[0][0],'editMessageText')

    def test_legacy_evidence_and_unmapped_card(self):
        self.incoming(1,2,'Книги');mid=self.card(2)
        self.db.execute('DELETE FROM topic_cards');self.db.commit();migrate_topics(self.db)
        self.assertEqual(self.card(2),mid)
        self.db.execute('DELETE FROM topic_cards')
        self.db.execute("DELETE FROM outbox WHERE method='createForumTopic'")
        self.db.commit();migrate_topics(self.db);self.calls.clear()
        self.assertFalse(refresh_card(self.bot,2))
        self.assertEqual(self.calls,[])

    def test_owner_permission_and_sync(self):
        self.incoming(1,2,'Книги');d=self.deal();self.calls.clear()
        with self.assertRaises(PermissionError):
            self.call('assign',actor=4,id=d['id'],version=d['version'],profile_version=d['profile_version'],operator_id=4)
        self.assertEqual(self.calls,[])
        self.call('assign',id=d['id'],version=d['version'],profile_version=d['profile_version'],operator_id=1)
        self.assertEqual(self.deal()['owner_id'],1)
        self.assertIn('Ответственный: назначен',self.calls[0][1]['text'])
