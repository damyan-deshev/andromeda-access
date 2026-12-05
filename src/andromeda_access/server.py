"""Loopback operator interface with per-launch API authorization."""
import hmac
import json
import mimetypes
import os
import secrets
import tempfile
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from .service import Service


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, store, port=0, demo=None):
        self.store, self.service, self.token = store, Service(store), secrets.token_urlsafe(32)
        self.demo=demo
        super().__init__(('127.0.0.1', port), Handler)

    def server_close(self):
        self.service.stop_communication()
        super().server_close()

    @property
    def url(self):
        return f'http://127.0.0.1:{self.server_port}/#token={self.token}'


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass

    def output(self, status, body, content_type='application/json'):
        data = json.dumps(body, ensure_ascii=False).encode() if content_type == 'application/json' else body
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def authorized(self):
        expected_host = f'127.0.0.1:{self.server.server_port}'
        expected_origin = f'http://{expected_host}'
        if self.headers.get('Host') != expected_host or self.headers.get('Origin', expected_origin) != expected_origin:
            self.output(403, {'error':'Invalid local origin'})
            return False
        if not hmac.compare_digest(self.headers.get('Authorization',''), 'Bearer '+self.server.token):
            self.output(401, {'error':'Open the application launch URL'})
            return False
        return True

    def do_GET(self):
        path = urlsplit(self.path).path
        if path.startswith('/api/'):
            if not self.authorized():
                return
            if path == '/api/state':
                return self.output(200, {**self.server.store.state(),
                    'communication':self.server.service.communication_state(),
                    'workspace':'demo' if self.server.demo else 'installation'})
            if path == '/api/events':
                query={key:values[0] for key,values in parse_qs(urlsplit(self.path).query).items()}
                try:return self.output(200,self.server.store.events(**query))
                except (ValueError,TypeError) as error:return self.output(400,{'error':str(error)})
            if path == '/api/export':
                return self.output(200,self.server.store.export())
            if path == '/api/interfaces':
                from .discovery import interfaces
                return self.output(200, [asdict(item) for item in interfaces()])
            return self.output(404, {'error':'Unknown endpoint'})
        static = {'/':'index.html','/app.js':'app.js','/style.css':'style.css'}
        if path not in static:
            return self.output(404, {'error':'Page not found'})
        file = Path(__file__).parent / 'static' / static[path]
        self.output(200, file.read_bytes(), mimetypes.guess_type(file.name)[0] or 'application/octet-stream')

    def do_POST(self):
        if not self.authorized():
            return
        try:
            size = int(self.headers.get('Content-Length','0'))
            if size < 0 or size > 64*1024*1024:
                return self.output(413, {'error':'Request exceeds 64 MiB'})
            data = json.loads(self.rfile.read(size) or b'{}')
            path = urlsplit(self.path).path
            store, service = self.server.store, self.server.service
            if path == '/api/controllers':
                result = {'id':store.save_controller(data)}
            elif path == '/api/doors':
                result = {'id':store.save_door(data)}
            elif path == '/api/cards':
                result = {'id':store.save_card(data)}
            elif path == '/api/discover':
                if self.server.demo:
                    result={'modules':[{'identity':f'demo:{c["bus_address"]}','name':c['label'],
                        'host':c['host'],'port':c['port'],'bus_address':c['bus_address'],
                        'serial':str(self.server.demo.controllers[c['bus_address']].config.serial),
                        'hardware':str(self.server.demo.controllers[c['bus_address']].config.hardware),
                        'firmware':str(self.server.demo.controllers[c['bus_address']].config.firmware),
                        'mac':'','interface':'Loopback'} for c in store.state()['controllers']],
                        'interfaces':[],'errors':[],'address_changes':[]}
                else:result = service.discover(float(data.get('duration',2)))
            elif path == '/api/probe':
                result = service.probe(data['controller_id'])
            elif path == '/api/snapshot':
                result = service.snapshot(data['controller_id'])
            elif path == '/api/plan':
                result = service.plan(data['controller_id'],data['card_id'])
            elif path == '/api/apply':
                result = service.apply(data['operation_id'])
            elif path == '/api/poll':
                result = service.poll(data['controller_id'],data.get('limit',100))
            elif path == '/api/communication':
                result = service.start_communication(data.get('controller_ids')) if data['running'] else service.stop_communication()
            elif path == '/api/configuration':
                result = service.configuration(data['controller_id'],data.get('values'))
            elif path == '/api/schedule':
                result = service.schedule(data['controller_id'],data['index'],data.get('values'),bool(data.get('holiday')))
            elif path == '/api/clock':
                result = service.set_clock(data['controller_id'])
            elif path == '/api/relay':
                result = service.relay(data['controller_id'],data.get('relay',1),data.get('seconds',3),bool(data.get('close')))
            elif path == '/api/demo/present' and self.server.demo:
                profile=store.controller(data['controller_id'])
                result=self.server.demo.control('present',{'address':profile['bus_address'],
                    'number':data['number'],'reader':int(data.get('reader',1))})
                service.poll(profile['id'])
            elif path == '/api/backup':
                destination=store.path.parent/'backups'/('access-'+now_filename()+'.sqlite')
                result=store.backup(destination)
            elif path == '/api/export-file':
                result=store.export_file()
            elif path == '/api/import':
                temporary = None
                try:
                    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=store.path.parent,delete=False) as file:
                        file.write(data['jsonl'])
                        temporary = Path(file.name)
                    result = store.import_tool(temporary)
                finally:
                    if temporary:
                        temporary.unlink(missing_ok=True)
            else:
                return self.output(404, {'error':'Unknown endpoint'})
            self.output(200, result)
        except (ValueError, KeyError, TypeError, OSError) as error:
            self.output(400, {'error':str(error)})
        except Exception as error:
            # Database errors are reported without a traceback containing card data.
            self.output(500, {'error':str(error)})


def now_filename():
    from datetime import datetime
    return datetime.now().strftime('%Y%m%d-%H%M%S-%f')


def run(store, port=0, launch_info=None, demo=None, open_browser=False):
    with LocalServer(store, port, demo=demo) as server:
        import signal
        import threading
        if threading.current_thread() is threading.main_thread():
            signal.signal(signal.SIGTERM,lambda *_:threading.Thread(target=server.shutdown,daemon=True).start())
        if launch_info:
            target = Path(launch_info)
            descriptor = os.open(target, os.O_WRONLY|os.O_CREAT|os.O_TRUNC, 0o600)
            with os.fdopen(descriptor, 'w') as file:
                json.dump({'url':server.url,'pid':os.getpid()}, file)
        print(f'Andromeda Access: {server.url}', flush=True)
        if open_browser:
            import webbrowser
            webbrowser.open(server.url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
