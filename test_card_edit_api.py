import io
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from bot import API


class CardEditAPITests(unittest.TestCase):
    def error(self,description,code=400):
        import json
        return HTTPError('https://example.invalid',code,'test',None,io.BytesIO(json.dumps({'ok':False,'error_code':code,'description':description}).encode()))

    def test_exact_unchanged_edit_is_confirmed(self):
        with patch('urllib.request.urlopen',side_effect=self.error('Bad Request: message is not modified: same text')) as req:
            self.assertIs(API('synthetic')('editMessageText',chat_id=-100,message_id=1,text='a'),True)
            self.assertEqual(req.call_args.kwargs['timeout'],8)

    def test_other_errors_remain_failures(self):
        for method,description in [('sendMessage','Bad Request: message is not modified'),('editMessageText','Bad Request: message to edit not found')]:
            with patch('urllib.request.urlopen',side_effect=self.error(description)):
                with self.assertRaises(RuntimeError):
                    API('synthetic')(method,chat_id=-100,message_id=1,text='a')
