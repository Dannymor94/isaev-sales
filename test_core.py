import sqlite3
import tempfile
import unittest
from pathlib import Path
from bot import Bot
from core import open_deal, change_stage, remember_route, lookup_route
from backup import snapshot


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.calls=[]
        self.fail=False
        self.bot=Bot(self.api,self.db,-100,{1},{1,2,3})
    def api(self,method,**kw):
        self.calls.append((method,kw))
        if self.fail and method=='copyMessage':
            raise TimeoutError('simulated response lost')
        return {'message_id':len(self.calls)}
    def update(self,n,uid,cid,text,reply=None,thread=0):
        m={'chat':{'id':cid,'type':'private' if cid>0 else 'supergroup'},
           'from':{'id':uid},'message_id':n,'text':text}
        if thread: m['message_thread_id']=thread
        if reply is not None: m['reply_to_message']={'message_id':reply}
        self.bot.handle({'update_id':n,'message':m})
    def test_scoped_group(self):
        self.update(1,2,2,'hi')
        self.bot=Bot(self.api,self.db,-200,{1},{1,2,3})
        self.update(2,1,-200,'reply',2)
        self.assertEqual(len(self.calls),2)
    def test_scoped_thread(self):
        self.update(1,2,2,'hi')
        self.update(2,1,-100,'reply',2,thread=99)
        self.assertEqual(len(self.calls),2)
    def test_two_clients(self):
        self.update(1,2,2,'hi')
        self.update(2,3,3,'hi')
        self.update(3,1,-100,'reply',2)
        self.update(4,1,-100,'reply',4)
        self.assertEqual([x[1]['chat_id'] for x in self.calls if x[0]=='copyMessage'],[-100,-100,2,3])
    def test_legacy_routes_ignored(self):
        self.db.execute('INSERT INTO clients(id) VALUES (2)')
        self.db.execute('INSERT INTO routes VALUES (90,2)')
        self.db.commit()
        self.update(1,1,-100,'reply',90)
        self.assertEqual(self.calls,[])
    def test_deals_independent(self):
        self.update(1,2,2,'Туры и ретриты')
        self.update(2,2,2,'Книги')
        self.update(3,2,2,'Туры и ретриты')
        self.assertEqual(self.db.execute('SELECT direction FROM deals ORDER BY id').fetchall(),[('tours',),('books',)])
        self.assertEqual(self.db.execute('SELECT count(*) FROM deal_events').fetchone()[0],2)
    def test_conflict_and_permissions(self):
        self.update(1,2,2,'Книги')
        deal=self.db.execute('SELECT id FROM deals').fetchone()[0]
        self.db.execute('UPDATE deals SET owner_id=1 WHERE id=?',(deal,))
        with self.assertRaises(PermissionError): change_stage(self.db,deal,0,'working',9,{1,9})
        with self.db: self.assertEqual(change_stage(self.db,deal,0,'working',1,{1}),1)
        with self.assertRaises(ValueError): change_stage(self.db,deal,0,'won',1,{1})
        self.assertEqual(self.db.execute('SELECT new_stage FROM deal_events ORDER BY id').fetchall(),[('new',),('working',)])
    def test_unknown_not_replayed(self):
        self.fail=True
        self.update(1,2,2,'hi')
        count=len(self.calls)
        self.fail=False
        self.bot=Bot(self.api,self.db,-100,{1},{1,2,3})
        self.update(1,2,2,'hi')
        self.assertEqual(len(self.calls),count)
        self.assertEqual(self.db.execute('SELECT state FROM inbox').fetchone()[0],'unknown')
        self.assertEqual(self.db.execute('SELECT state FROM outbox ORDER BY seq').fetchall(),[('confirmed',),('unknown',)])
    def test_recover_crash_window(self):
        self.db.execute("INSERT INTO inbox(update_id,state) VALUES (1,'processing')")
        self.db.execute("INSERT INTO outbox VALUES (1,1,'copyMessage',2,'sending',NULL)")
        self.db.commit()
        self.bot=Bot(self.api,self.db,-100,{1},{1,2,3})
        self.update(1,2,2,'hi')
        self.assertEqual(self.calls,[])
        self.assertEqual(self.db.execute('SELECT state FROM outbox').fetchone()[0],'unknown')
    def test_route_collision(self):
        self.update(1,2,2,'hi')
        self.db.execute('INSERT INTO clients(id) VALUES (3)')
        with self.assertRaises(RuntimeError): remember_route(self.db,-100,0,2,3)
        self.assertEqual(lookup_route(self.db,-100,0,2),2)
    def test_backup_restore(self):
        self.update(1,2,2,'Книги')
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'source.db'
            with sqlite3.connect(src) as f: self.db.backup(f)
            dest=Path(d)/'snapshot.db'
            snapshot(src,dest)
            restored=Path(d)/'restored.db'
            snapshot(dest,restored)
            with sqlite3.connect(restored) as f:
                self.assertEqual(f.execute('SELECT direction FROM deals').fetchall(),[('books',)])
            with self.assertRaises(FileExistsError): snapshot(src,dest)
    def test_private_identity(self):
        self.update(1,2,3,'hi')
        self.assertEqual(self.calls,[])
    def test_no_forward_internal_reply(self):
        self.update(1,2,2,'hi')
        self.update(2,1,-100,'reply',2)
        count=len(self.calls)
        self.update(3,1,-100,'internal',2+0,thread=1)
        self.assertEqual(len(self.calls),count)
