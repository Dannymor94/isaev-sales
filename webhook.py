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
from crm import dispatch, CRMAuthError
from stable import staff_reminder_tick
import time

MAX_BODY = 2 * 1024 * 1024


def local_ready(bot):
    try:
        return (bot.db.execute('PRAGMA foreign_keys').fetchone()==(1,) and
                bot.db.execute('SELECT 1 FROM core_meta LIMIT 1').fetchone()==(1,) and
                bot.db.execute('SELECT COUNT(*) FROM inbox WHERE 0').fetchone()==(0,))
    except (sqlite3.Error,AttributeError):
        return False


def make_handler(bot, secret, crm_token=None):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(10)
            super().setup()

        def log_message(self, *_):
            pass  # no URLs, request data, or credentials in logs

        def reply(self, status):
            self.send_response(status)
            self.send_header('Content-Length', '0')
            self.end_headers()

        def payload(self, status, content, content_type):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(content)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self' https://telegram.org; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            path=urlsplit(self.path).path
            if crm_token and path in ('/crm','/crm.js'):
                filename,kind=('crm.html','text/html; charset=utf-8') if path=='/crm' else ('crm.js','application/javascript; charset=utf-8')
                return self.payload(200,Path(__file__).with_name(filename).read_bytes(),kind)
            if path=='/health':return self.reply(200 if local_ready(bot) else 503)
            self.reply(404)

        def crm_request(self):
            if not crm_token: return self.reply(404)
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=131072: return self.reply(413)
                if self.headers.get('Content-Type','').split(';')[0]!='application/json': return self.reply(415)
                data=json.loads(self.rfile.read(length))
                if length>16384 and (not isinstance(data,dict) or data.get('op') not in ('scenario_graph_save','scenario_graph_simulate','audience_preview','audience_apply')):
                    return self.reply(413)
                result=dispatch(bot,crm_token,data)
            except CRMAuthError:
                self.send_response(403)
                self.send_header('X-CRM-Auth','reopen')
                self.send_header('Cache-Control','no-store')
                self.send_header('Content-Length','0')
                self.end_headers()
                return
            except PermissionError:
                return self.reply(403)
            except (ValueError,TypeError,KeyError,sqlite3.IntegrityError):
                return self.reply(409)
            except Exception:
                bot.db.rollback()
                logging.warning('CRM request failed')
                return self.reply(503)
            self.payload(200,json.dumps(result,ensure_ascii=False).encode(),'application/json; charset=utf-8')

        def do_POST(self):
            if self.path == '/crm/api': return self.crm_request()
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


class PilotServer(HTTPServer):
    def service_actions(self):
        bot=getattr(self,'reminder_bot',None)
        if not bot or not getattr(bot,'reminders_enabled',False):return
        now=time.monotonic()
        if now-getattr(self,'last_reminder_tick',-60)<60:return
        self.last_reminder_tick=now
        try:staff_reminder_tick(bot)
        except Exception as exc:
            bot.db.rollback()
            logging.warning('Staff reminder tick failed (%s)',type(exc).__name__)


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
    bot = Bot(api, db, chat, admins, testers, forum=os.getenv('FORUM_MODE')=='1', supervisors=ids('SUPERVISOR_IDS') if 'SUPERVISOR_IDS' in os.environ else None)
    if bot.forum and not api('getChat',chat_id=chat).get('is_forum'):
        raise SystemExit('FORUM_MODE requires a forum supergroup')
    crm_token=os.environ['BOT_TOKEN'] if os.getenv('CRM_ENABLED')=='1' else None
    bot.crm_url=base.rstrip('/')+'/crm?v=08e' if crm_token else None
    bot.scenarios_enabled=bool(crm_token and os.getenv('SCENARIOS_ENABLED')=='1')
    bot.reminders_enabled=bool(crm_token and os.getenv('STAFF_REMINDERS_ENABLED')=='1')
    with PilotServer(('0.0.0.0', int(os.getenv('PORT', '8080'))), make_handler(bot, secret, crm_token)) as server:
        server.reminder_bot=bot
        bot.bot_username=api('getMe')['username']
        current = api('getWebhookInfo').get('url')
        if current and current != url:
            raise SystemExit('Another webhook exists; refusing to replace it')
        api('setWebhook', url=url, secret_token=secret, allowed_updates=['message'], max_connections=1, drop_pending_updates=False)
        logging.warning('Webhook configured; closed technical pilot')
        server.serve_forever()


if __name__ == '__main__':
    main()
