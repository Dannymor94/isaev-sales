import sqlite3
import unittest
from datetime import datetime, timezone, timedelta
from bot import Bot
from crm import dispatch
from stable import staff_reminder_tick, business_now
from test_topics_crm import TOKEN, sign


class FollowupTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.calls=[]
        self.fail=False
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4},{2},supervisors={1})
        self.bot.handle({'update_id':1,'message':{'chat':{'id':2,'type':'private'},'from':{'id':2,'first_name':'Test'},'message_id':1,'text':'Книги'}})
        self.calls.clear()
    def api(self,method,**kw):
        self.calls.append((method,kw))
        if self.fail:raise TimeoutError()
        return {'message_id':len(self.calls)}
    def call(self,op,actor=1,**kw):
        return dispatch(self.bot,TOKEN,dict(init_data=sign(actor),op=op,**kw))
    def deal(self):
        return self.call('list')['deals'][0]
    def save(self):
        d=self.deal()
        return self.call('followup_save',id=d['id'],version=d['version'],text='Hello',due_at='2000-01-01T10:00')
    def test_draft_is_versioned_and_never_sends(self):
        d=self.deal();self.save()
        self.assertEqual(self.call('list',work='followup')['total'],1)
        self.assertEqual(self.deal()['followup_text'],'Hello')
        with self.assertRaises(ValueError):self.call('followup_save',id=d['id'],version=d['version'],text='stale',due_at='2000-01-01T10:00')
        with self.assertRaises(PermissionError):self.call('followup_finish',actor=4,id=d['id'],version=d['version']+1,kind='cancelled')
        self.call('followup_finish',id=d['id'],version=d['version']+1,kind='sent_recorded')
        self.assertEqual(self.deal()['followup_text'],'')
        self.assertEqual(self.calls,[])
    def test_closed_deal_excludes_draft(self):
        self.save();d=self.deal()
        self.call('stage',id=d['id'],version=d['version'],stage='lost')
        self.assertEqual(self.call('list',work='followup')['total'],0)
        d=self.deal()
        with self.assertRaises(ValueError):self.call('followup_finish',id=d['id'],version=d['version'],kind='sent_recorded')
        self.call('followup_finish',id=d['id'],version=d['version'],kind='cancelled')
    def test_private_preferences_and_opt_in_digest(self):
        self.call('preferences_save',signature='Assistant',reminders=True)
        self.assertEqual(self.call('preferences',actor=4)['signature'],'')
        stamp=datetime(2026,12,3,10,tzinfo=timezone(timedelta(hours=3)))
        self.assertFalse(staff_reminder_tick(self.bot,stamp))
        self.bot.reminders_enabled=True
        self.assertTrue(staff_reminder_tick(self.bot,stamp))
        self.assertFalse(staff_reminder_tick(self.bot,stamp))
        self.assertEqual([k['chat_id'] for m,k in self.calls],[1])
        self.assertEqual(self.db.execute('SELECT state FROM staff_reminders').fetchone()[0],'confirmed')
    def test_unknown_digest_not_replayed(self):
        self.call('preferences_save',signature='',reminders=True)
        self.bot.reminders_enabled=True;self.fail=True
        stamp=datetime(2026,12,3,10,tzinfo=timezone(timedelta(hours=3)))
        self.assertTrue(staff_reminder_tick(self.bot,stamp))
        self.fail=False
        self.assertFalse(staff_reminder_tick(self.bot,stamp))
        self.assertEqual(self.db.execute('SELECT state FROM staff_reminders').fetchone()[0],'unknown')
        self.assertEqual(len(self.calls),1)
