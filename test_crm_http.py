"""Real loopback HTTP contract; all identities and data are synthetic."""
import http.client
import json
import sqlite3
import threading
import unittest
from http.server import HTTPServer
from bot import Bot
from webhook import make_handler
from test_topics_crm import TOKEN, sign


class CRMHTTPTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:',check_same_thread=False)
        self.calls=[]
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4},{2},supervisors={1})
        self.bot.handle({'update_id':1,'message':{'chat':{'id':2,'type':'private'},'from':{'id':2,'first_name':'Synthetic customer'},'message_id':1,'text':'Книги'}})
        self.start(TOKEN)

    def api(self,method,**kwargs):
        self.calls.append((method,kwargs))
        return {'message_id':len(self.calls)}

    def start(self,token):
        self.server=HTTPServer(('127.0.0.1',0),make_handler(self.bot,'synthetic-webhook-secret',token))
        self.thread=threading.Thread(target=lambda:self.server.serve_forever(poll_interval=.02),daemon=True)
        self.thread.start()

    def stop(self):
        self.server.shutdown();self.thread.join();self.server.server_close()

    def tearDown(self):
        self.stop();self.db.close()

    def request(self,path='/crm/api',method='POST',data=None,ctype='application/json'):
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
        try:
            body=None if data is None else json.dumps(data).encode()
            conn.request(method,path,body=body,headers={'Content-Type':ctype})
            resp=conn.getresponse()
            return resp.status,dict(resp.getheaders()),resp.read()
        finally:conn.close()

    def rpc(self,op,actor=1,**kw):
        return self.request(data=dict(init_data=sign(actor),op=op,**kw))

    def test_static_is_public_but_contains_no_customer_data(self):
        status,headers,body=self.request('/crm','GET')
        self.assertEqual(status,200)
        self.assertEqual(headers['Cache-Control'],'no-store')
        self.assertIn("default-src 'none'",headers['Content-Security-Policy'])
        self.assertNotIn(b'Synthetic customer',body)
        self.assertNotIn(TOKEN.encode(),body)

    def test_unauthenticated_and_wrong_actor(self):
        for data in ({'op':'list'},{'op':'list','init_data':sign(2)}):
            status,_,body=self.request(data=data)
            self.assertEqual((status,body),(403,b''))
        self.assertEqual(json.loads(self.rpc('list',actor=4)[2])['total'],0)

    def test_authorized_write_and_stale_version(self):
        status,headers,body=self.rpc('list')
        self.assertEqual(status,200)
        self.assertEqual(headers['Cache-Control'],'no-store')
        d=json.loads(body)['deals'][0]
        self.assertEqual(self.rpc('stage',id=d['id'],version=d['version'],stage='working')[0],200)
        self.assertEqual(self.rpc('stage',id=d['id'],version=d['version'],stage='won')[0],409)
        self.assertEqual(json.loads(self.rpc('list')[2])['deals'][0]['stage'],'working')

    def test_disabled_flag(self):
        self.stop();self.start(None)
        self.assertEqual(self.request('/crm','GET')[0],404)
        self.assertEqual(self.rpc('list')[0],404)

    def test_query_on_static_routes(self):
        self.assertEqual(self.request('/crm?utm_source=chatgpt.com','GET')[0],200)
        self.assertEqual(self.request('/health?probe=1','GET')[0],200)
        self.assertEqual(self.request('/crm/unknown?x=1','GET')[0],404)

    def test_expired_session_is_distinguished(self):
        status,headers,_=self.request(data={'op':'list','init_data':sign(1,1)})
        self.assertEqual(status,403)
        self.assertEqual(headers['X-CRM-Auth'],'reopen')
        status,headers,_=self.rpc('stage',actor=4,id=1,version=0,stage='working')
        self.assertEqual(status,403)
        self.assertNotIn('X-CRM-Auth',headers)

    def test_request_constraints(self):
        self.assertEqual(self.request(data={'op':'list'},ctype='text/plain')[0],415)
        self.assertEqual(self.request(data={'padding':'x'*17000})[0],413)


    def test_audience_http_large_envelope_is_bounded_and_authorized(self):
        from audience import migrate_audience
        from audience_onboarding import migrate_onboarding
        from audience_evidence import migrate_evidence
        raw='target_id,name,source_id,direction,evidence_ref\n'+''.join(
            f'{i},{"Ж"*100},fixture,tours,fixture_{i}\n' for i in range(10,50))
        self.assertGreater(len(json.dumps({'csv':raw}).encode()),16384)
        self.assertLess(len(raw.encode()),32768)
        self.assertEqual(self.rpc('audience_preview',mode='new',csv=raw)[0],403)
        migrate_audience(self.db)
        migrate_onboarding(self.db)
        migrate_evidence(self.db)
        self.bot.testers.update(range(10,50))
        self.bot.audience_offline_enabled=True
        self.assertEqual(self.rpc('audience_source_register',source_id='fixture',label='Test source')[0],200)
        self.assertEqual(self.rpc('audience_preview',actor=4,mode='new',csv=raw)[0],403)
        status,headers,body=self.rpc('audience_preview',mode='new',csv=raw)
        self.assertEqual(status,200)
        self.assertEqual(headers['Cache-Control'],'no-store')
        p=json.loads(body)
        self.assertEqual(p['rows'],40)
        calls=len(self.calls)
        status,_,body=self.rpc('audience_apply',mode='new',csv=raw,batch_id='fixture_http_batch_01',fingerprint=p['fingerprint'])
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body)['added'],40)
        self.assertEqual(len(self.calls),calls)
        self.assertEqual(self.rpc('audience_preview',mode='new',csv='x'*32769)[0],409)
        self.assertEqual(self.rpc('list',padding='x'*17000)[0],413)
