"""Single-instance webhook transport for a closed technical pilot."""
import hmac
import json
import logging
import os
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from bot import API, Bot, ids

MAX_BODY = 2 * 1024 * 1024


def make_handler(bot, secret):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # no URLs, request data, or credentials in logs

        def reply(self, status):
            self.send_response(status)
            self.send_header('Content-Length', '0')
            self.end_headers()

        def do_GET(self):
            self.reply(200 if self.path == '/health' else 404)

        def do_POST(self):
            if self.path != '/telegram/webhook':
                return self.reply(404)
            supplied = self.headers.get('X-Telegram-Bot-Api-Secret-Token', '')
            if not hmac.compare_digest(supplied.encode(), secret.encode()):
                return self.reply(403)
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= MAX_BODY:
                    return self.reply(413)
                update = json.loads(self.rfile.read(length))
                if not isinstance(update, dict) or type(update.get('update_id')) is not int:
                    return self.reply(400)
            except (ValueError, UnicodeError):
                return self.reply(400)
            try:
                bot.handle(update)
            except Exception as exc:
                bot.db.rollback()
                logging.warning('Update failed: %s', type(exc).__name__)
                return self.reply(503)
            self.reply(200)
    return Handler


def main():
    secret = os.environ['WEBHOOK_SECRET']
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,256}', secret):
        raise SystemExit('WEBHOOK_SECRET must be 32-256 URL-safe characters')
    base = os.getenv('PUBLIC_BASE_URL') or ('https://' + os.environ['RAILWAY_PUBLIC_DOMAIN'])
    parts = urlsplit(base)
    if parts.scheme != 'https' or not parts.hostname or parts.path not in ('', '/') or parts.query or parts.fragment or parts.username or parts.password:
        raise SystemExit('Configure HTTPS PUBLIC_BASE_URL')
    url = base.rstrip('/') + '/telegram/webhook'
    admins, testers = ids('ADMIN_IDS'), ids('TESTER_IDS')
    chat = int(os.environ['ADMIN_CHAT_ID'])
    if not admins or not testers or chat >= 0:
        raise SystemExit('Configure ADMIN_IDS, TESTER_IDS, ADMIN_CHAT_ID')
    path = Path(os.getenv('DB_PATH', 'data/bot.sqlite3'))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    api = API(os.environ['BOT_TOKEN'])
    bot = Bot(api, db, chat, admins, testers)
    with HTTPServer(('0.0.0.0', int(os.getenv('PORT', '8080'))), make_handler(bot, secret)) as server:
        api('getMe')
        current = api('getWebhookInfo').get('url')
        if current and current != url:
            raise SystemExit('Another webhook exists; refusing to replace it')
        api('setWebhook', url=url, secret_token=secret, allowed_updates=['message'], max_connections=1, drop_pending_updates=False)
        logging.warning('Webhook configured; closed technical pilot')
        server.serve_forever()


if __name__ == '__main__':
    main()
