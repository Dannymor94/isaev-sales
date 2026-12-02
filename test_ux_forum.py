import sqlite3
import unittest
from bot import Bot

class ForumMenuTests(unittest.TestCase):
    def test_quiet_menu_and_real_message(self):
        db=sqlite3.connect(':memory:');calls=[]
        def api(method,**kw):
            calls.append((method,kw))
            return {'message_thread_id':101} if method=='createForumTopic' else {'message_id':len(calls)}
        bot=Bot(api,db,-1001234567890,{1},{2},forum=True)
        for n,text in enumerate(['Книги','Книги','Туры и ретриты','Здравствуйте'],1):
            bot.handle({'update_id':n,'message':{'chat':{'id':2,'type':'private'},'from':{'id':2,'first_name':'Test'},'message_id':n,'text':text}})
        notices=[k['text'] for m,k in calls if m=='sendMessage' and k['chat_id']==bot.admin_chat]
        self.assertEqual(len(notices),3)
        self.assertEqual(notices[1:],['Интерес: Книги','Интерес: Туры и ретриты'])
        self.assertEqual([k['message_id'] for m,k in calls if m=='copyMessage'],[4])
        self.assertEqual(db.execute('SELECT count(*) FROM deals').fetchone()[0],2)

    def test_disabled_crm_explains(self):
        calls=[]
        def api(method,**kw):
            calls.append((method,kw));return {'message_id':1}
        bot=Bot(api,sqlite3.connect(':memory:'),-100,{1},{2})
        bot.handle({'update_id':1,'message':{'chat':{'id':1,'type':'private'},'from':{'id':1},'message_id':1,'text':'/crm'}})
        self.assertEqual(calls[0][1]['text'],'CRM пока не включена.')
