import sqlite3
import unittest
from unittest.mock import patch
from bot import Bot
from crm import dispatch, CRMAuthError
from test_topics_crm import TOKEN, sign


class SessionPlaybookTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.calls=[]
        self.bot=self.new_bot()

    def new_bot(self):
        return Bot(lambda m,**kw:self.calls.append((m,kw)),self.db,-1001234567890,{1,4},{2},supervisors={1})

    def start(self,actor=1):
        return dispatch(self.bot,TOKEN,{'op':'session_start','init_data':sign(actor)})['session']

    def request(self,s,op='catalog',**extra):
        return dispatch(self.bot,TOKEN,dict(op=op,session=s,**extra))

    def test_idle_absolute_and_role_removal(self):
        with patch('crm.time.monotonic',return_value=100) as clock:
            s=self.start()
            for t in (1000,1900,2800,3700,4600,5500,6400,7300-1):
                clock.return_value=t
                self.assertTrue(self.request(s)['templates'])
            clock.return_value=7300
            with self.assertRaises(CRMAuthError):self.request(s)
            clock.return_value=8000
            s=self.start()
            clock.return_value=9800
            with self.assertRaises(CRMAuthError):self.request(s)
            s=self.start(4)
            self.bot.admins.remove(4)
            with self.assertRaises(CRMAuthError):self.request(s)

    def test_no_fallback_logout_restart_and_invalid_init(self):
        s=self.start()
        self.assertTrue(self.request(s)['templates'])
        with self.assertRaises(CRMAuthError):self.request('invalid',init_data=sign(1))
        with self.assertRaises(CRMAuthError):dispatch(self.bot,TOKEN,{'op':'session_start','init_data':sign(1,1)})
        with self.assertRaises(CRMAuthError):self.start(2)
        self.request(s,'session_end')
        with self.assertRaises(CRMAuthError):self.request(s)
        s=self.start()
        self.bot=self.new_bot()
        with self.assertRaises(CRMAuthError):self.request(s)

    def test_session_keeps_scope_and_playbook_never_sends(self):
        s=self.start(4)
        with self.assertRaises(PermissionError):self.request(s,'templates_admin')
        self.assertEqual(len(self.request(s,'kizinka_playbook')['items']),8)
        with self.assertRaises(PermissionError):self.request(s,'template_save',name='x',text='x',active=True)
        self.assertEqual(self.calls,[])
