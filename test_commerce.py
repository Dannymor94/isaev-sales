import sqlite3
import unittest
from bot import Bot
from crm import dispatch
from test_topics_crm import TOKEN, sign


class CommerceTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.calls=[]
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4,5},{2},supervisors={1})
        self.bot.handle({'update_id':1,'message':{'chat':{'id':2,'type':'private'},'from':{'id':2,'first_name':'Test'},'message_id':1,'text':'Книги'}})
        self.calls.clear()
    def api(self,method,**kw):
        self.calls.append((method,kw));return {'message_id':len(self.calls)}
    def rpc(self,op,actor=1,**kw):
        return dispatch(self.bot,TOKEN,dict(init_data=sign(actor),op=op,**kw))
    def product(self,actor=1,**kw):
        return self.rpc('product_save',actor,**dict(dict(direction='books',name='Test book',price_rub=1000,active=True),**kw))['id']
    def deal(self):
        return self.rpc('list')['deals'][0]
    def quote(self,price=1000,product=None):
        d=self.deal();return self.rpc('quote',id=d['id'],version=d['version'],product_id=product,price_rub=price)
    def pay(self,amount,actor=1,**kw):
        d=self.deal();return self.rpc('payment',actor,**dict(dict(id=d['id'],version=d['version'],amount_rub=amount,note='Synthetic confirmation'),**kw))

    def test_catalog_permissions_and_version(self):
        with self.assertRaises(PermissionError):self.product(actor=4)
        iid=self.product()
        self.product(id=iid,version=0,price_rub=1200)
        with self.assertRaises(ValueError):self.product(id=iid,version=0)
        self.assertEqual(self.rpc('catalog',actor=4)['products'][0]['price_rub'],1200)
        self.product(id=iid,version=1,active=False)
        self.assertEqual(self.rpc('catalog',actor=4)['products'],[])
        self.assertEqual(self.calls,[])

    def test_deal_snapshot_and_duplicate(self):
        iid=self.product()
        a=self.rpc('deal_create',client_id=2,direction='books',product_id=iid)['id']
        b=self.rpc('deal_create',client_id=2,direction='books',product_id=iid)['id']
        self.assertEqual(a,b)
        self.product(id=iid,version=0,name='Updated',price_rub=2000)
        self.assertEqual((self.deal()['product_name'],self.deal()['price_rub']),('Test book',1000))
        self.assertEqual(len(self.rpc('list')['deals']),2)

    def test_wrong_direction_and_access(self):
        iid=self.product()
        with self.assertRaises(ValueError):self.rpc('deal_create',client_id=2,direction='tours',product_id=iid)
        with self.assertRaises(PermissionError):self.rpc('deal_create',actor=4,client_id=2,direction='books',product_id=iid)
        d=self.deal()
        with self.assertRaises(PermissionError):self.rpc('quote',actor=4,id=d['id'],version=d['version'],product_id=iid,price_rub=1)

    def test_partial_full_and_refund(self):
        self.quote();self.pay(300)
        self.assertEqual((self.deal()['paid_rub'],self.deal()['balance_rub']),(300,700))
        self.pay(700)
        self.assertEqual(self.deal()['balance_rub'],0)
        self.pay(-100)
        self.assertEqual((self.deal()['paid_rub'],self.deal()['balance_rub']),(900,100))
        self.assertEqual(self.deal()['stage'],'new')
        self.assertEqual(self.db.execute('SELECT count(*) FROM payment_entries').fetchone()[0],3)

    def test_payment_stale_and_bounds(self):
        self.quote();d=self.deal();self.pay(400)
        for amount in (601,-401,0):
            with self.assertRaises(ValueError):self.pay(amount)
        with self.assertRaises(ValueError):self.pay(400,version=d['version'])
        with self.assertRaises(ValueError):self.quote(399)
        self.assertEqual(self.deal()['paid_rub'],400)
        self.assertEqual(self.db.execute('SELECT count(*) FROM payment_entries').fetchone()[0],1)

    def test_product_switch_after_payment(self):
        iid=self.product();self.quote(product=iid);self.pay(100)
        with self.assertRaises(ValueError):self.quote(product=None)
        self.assertEqual(self.deal()['product_name'],'Test book')

    def test_refund_supervisor_only_and_closed_payment(self):
        self.quote()
        d=self.deal()
        self.rpc('assign',id=d['id'],version=d['version'],profile_version=d['profile_version'],operator_id=4)
        self.pay(200,actor=4)
        with self.assertRaises(PermissionError):self.pay(-100,actor=4)
        d=self.deal();self.rpc('stage',id=d['id'],version=d['version'],stage='won')
        self.pay(800,actor=4);self.assertEqual(self.deal()['paid_rub'],1000)
        self.pay(-100);self.assertEqual(self.deal()['paid_rub'],900)
        with self.assertRaises(ValueError):self.quote(1200)

    def test_no_payment_without_quote_and_templates(self):
        with self.assertRaises(ValueError):self.pay(1)
        self.assertTrue(self.rpc('catalog')['templates'])
        self.assertEqual(self.calls,[])
