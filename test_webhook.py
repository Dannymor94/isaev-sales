import http.client
import json
import threading
import unittest
from http.server import HTTPServer
from webhook import make_handler

class FakeBot:
    def __init__(self): self.updates = []
    def handle(self, update): self.updates.append(update)

class WebhookTests(unittest.TestCase):
    def setUp(self):
        self.bot = FakeBot()
        self.server = HTTPServer(('127.0.0.1', 0), make_handler(self.bot, 'test-secret'))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()
    def request(self, method='POST', path='/telegram/webhook', token='test-secret', body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        try:
            conn.request(method, path, body=body, headers={'X-Telegram-Bot-Api-Secret-Token':token})
            response=conn.getresponse(); response.read(); return response.status
        finally: conn.close()
    def test_auth(self):
        self.assertEqual(self.request(token='wrong',body='{"update_id":1}'),403)
        self.assertEqual(self.bot.updates,[])
    def test_delivery(self):
        self.assertEqual(self.request(body='{"update_id":1}'),200)
        self.assertEqual(self.bot.updates,[{'update_id':1}])
    def test_invalid(self):
        self.assertEqual(self.request(body='{"update_id":false}'),400)
        self.assertEqual(self.bot.updates,[])
    def test_health(self):
        self.assertEqual(self.request(method='GET',path='/health'),200)
        self.assertEqual(self.request(method='GET',path='/'),404)

if __name__ == '__main__': unittest.main()
