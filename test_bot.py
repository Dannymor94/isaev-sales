import sqlite3, unittest
from bot import Bot
class Tests(unittest.TestCase):
    def setUp(self):
        self.calls=[]; self.db=sqlite3.connect(':memory:'); self.bot=Bot(self.api,self.db,-100,{1},{1,2})
    def api(self,method,**kw):
        self.calls.append((method,kw)); return {'message_id':len(self.calls)}
    def update(self,n,uid,cid,txt,ref=None):
        m={'chat':{'id':cid,'type':'private' if cid>0 else 'supergroup'},'from':{'id':uid},'message_id':n,'text':txt}
        if ref is not None:m['reply_to_message']={'message_id':ref}
        self.bot.handle({'update_id':n,'message':m})
    def test_start_source(self):
        self.update(1,2,2,'/start old_tour'); self.update(2,2,2,'/start other')
        self.assertEqual(self.db.execute('SELECT source FROM clients').fetchone()[0],'old_tour')
    def test_relay_and_duplicate(self):
        self.update(1,2,2,'hello'); self.assertEqual(self.calls[1][0],'copyMessage')
        self.update(2,1,-100,'reply',2); self.assertEqual(self.calls[2][1]['chat_id'],2)
        count=len(self.calls); self.update(2,1,-100,'reply',2); self.assertEqual(len(self.calls),count)
    def test_unauthorized(self):
        self.update(1,9,9,'hello'); self.assertEqual(self.calls[0][1]['chat_id'],9)
        self.update(2,2,-100,'fake',1); self.assertEqual(len(self.calls),1)
    def test_unrelated_admin(self):
        self.update(1,1,-100,'internal'); self.assertEqual(self.calls,[])
    def test_menu(self):
        self.update(1,2,2,'Книги'); self.assertEqual(self.db.execute('SELECT interest FROM clients').fetchone()[0],'Книги')
if __name__=='__main__':unittest.main()
