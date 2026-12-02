"""Exercise an actual SQLite file with the pre-CRM schema."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from backup import snapshot
from bot import Bot


class LegacyMigrationTests(unittest.TestCase):
    def test_snapshot_migration_restart(self):
        with tempfile.TemporaryDirectory() as d:
            old=Path(d)/'legacy.db';candidate=Path(d)/'candidate.db'
            db=sqlite3.connect(old)
            db.executescript("""
            CREATE TABLE clients(id INTEGER PRIMARY KEY, source TEXT NOT NULL DEFAULT '', interest TEXT NOT NULL DEFAULT '');
            CREATE TABLE routes(message_id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL);
            CREATE TABLE updates(id INTEGER PRIMARY KEY);
            CREATE TABLE events(update_id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL, direction TEXT NOT NULL, operator_id INTEGER, kind TEXT NOT NULL);
            INSERT INTO clients VALUES(2,'synthetic','Книги');
            INSERT INTO routes VALUES(19,2);
            INSERT INTO updates VALUES(8);
            INSERT INTO events VALUES(8,2,'in',NULL,'message');
            """)
            db.close();snapshot(old,candidate)
            calls=[]
            def api(method,**kw):
                calls.append((method,kw));return {'message_id':100+len(calls)}
            for _ in range(2):
                db=sqlite3.connect(candidate)
                bot=Bot(api,db,-100,{1},{2})
                self.assertEqual(db.execute('SELECT direction FROM deals').fetchall(),[('books',)])
                self.assertEqual(db.execute('SELECT count(*) FROM deal_events').fetchone()[0],1)
                self.assertEqual(db.execute('SELECT count(*) FROM scoped_routes').fetchone()[0],0)
                self.assertEqual(db.execute('SELECT count(*) FROM events').fetchone()[0],1)
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchall(),[('ok',)])
                self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
                bot.handle({'update_id':8,'message':{'chat':{'id':2,'type':'private'},'from':{'id':2},'message_id':8,'text':'old'}})
                db.close()
            self.assertEqual(calls,[])
            db=sqlite3.connect(old)
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='deals'").fetchone())
            db.close()
