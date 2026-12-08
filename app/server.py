"""HTTP-интерфейс доступен только через 127.0.0.1."""
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
import json
import secrets
import threading
from urllib.parse import urlsplit, parse_qs

from app.model import Problem, catalog, change, info, login, register, state

ASSETS = {'/': ('index.html', 'text/html; charset=utf-8'),
          '/style.css': ('style.css', 'text/css; charset=utf-8'),
          '/ui.js': ('ui.js', 'text/javascript; charset=utf-8')}
STATIC = Path(__file__).resolve().parent / 'static'
ACTIONS = {'add', 'move', 'progress', 'remove', 'plan', 'create'}


class Server(ThreadingHTTPServer):
    daemon_threads = False
    def __init__(self, store, port=0):
        self.store = store
        self.sessions = {}
        self.session_lock = threading.Lock()
        self.cookie_name = 'kadroteka_' + secrets.token_hex(6)
        super().__init__(('127.0.0.1', port), Handler)
        self.origin = f'http://127.0.0.1:{self.server_port}'

    def server_bind(self):
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.socket.getsockname()

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(6)
        return sock, addr


class Handler(BaseHTTPRequestHandler):
    server_version = 'Kadroteka'
    def log_message(self, *args):
        pass

    def reply(self, status, body, mime, cookie=None):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy',
                         "default-src 'none'; script-src 'self'; style-src 'self'; img-src data:; connect-src 'self'; "
                         "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        if cookie is not None:
            suffix = '' if cookie else '; Max-Age=0'
            self.send_header('Set-Cookie', f'{self.server.cookie_name}={cookie}; HttpOnly; SameSite=Strict; Path=/api/{suffix}')
        self.end_headers()
        self.wfile.write(body)

    def json_reply(self, obj, status=200, cookie=None):
        self.reply(status, json.dumps(obj, ensure_ascii=False).encode(), 'application/json; charset=utf-8', cookie)

    def session(self):
        jar = SimpleCookie()
        try:
            jar.load(self.headers.get('Cookie', ''))
        except CookieError:
            return '', None
        morsel = jar.get(self.server.cookie_name)
        token = morsel.value if morsel else ''
        with self.server.session_lock:
            return token, self.server.sessions.get(token)

    def payload(self):
        if self.headers.get_content_type() != 'application/json':
            raise Problem('Для записи передайте объект JSON.', 415)
        try:
            size = int(self.headers.get('Content-Length', ''))
            if not 1 <= size <= 16384:
                raise Problem('Размер запроса должен быть от 1 до 16384 байт.', 413)
            obj = json.loads(self.rfile.read(size).decode('utf-8'))
            if not isinstance(obj, dict):
                raise ValueError('object')
            # Не допускаем одиночные суррогаты, которые невозможно сохранить в UTF-8.
            json.dumps(obj, ensure_ascii=False).encode('utf-8')
            return obj
        except (ValueError, RecursionError):
            raise Problem('Некорректный JSON. Проверьте формат данных.') from None

    def dispatch(self, write):
        if self.headers.get('Host') != self.server.origin[7:]:
            raise Problem('Используйте локальный адрес из окна запуска.', 403)
        if write and self.headers.get('Origin', self.server.origin) != self.server.origin:
            raise Problem('Откройте приложение по его локальному адресу.', 403)
        url = urlsplit(self.path)
        if not write and url.path in ASSETS:
            filename, mime = ASSETS[url.path]
            self.reply(200, (STATIC / filename).read_bytes(), mime)
            return
        token, key = self.session()
        if not write:
            with self.server.store.transaction() as data:
                user = data['users'].get(key)
                if url.path == '/api/state':
                    result = state(data, user)
                elif url.path == '/api/titles':
                    query = parse_qs(url.query).get('q', [''])[0].strip().casefold()
                    result = [info(i) for i in catalog(data, user) if query in i['title'].casefold()]
                elif url.path.startswith('/api/titles/'):
                    title_id = url.path.rsplit('/', 1)[-1]
                    item = next((i for i in catalog(data, user) if i['id'] == title_id), None)
                    if not item:
                        raise Problem('Название не найдено в каталоге.', 404)
                    result = info(item)
                else:
                    raise Problem('Страница не найдена.', 404)
            self.json_reply(result)
            return
        body = self.payload()
        if url.path == '/api/logout':
            with self.server.session_lock:
                self.server.sessions.pop(token, None)
            self.json_reply({'ok': True}, cookie='')
        elif url.path in ('/api/register', '/api/login'):
            create = url.path == '/api/register'
            with self.server.store.transaction(write=create) as data:
                key = register(data, body) if create else login(data, body)
                result = state(data, data['users'][key])
            new_token = secrets.token_urlsafe(32)
            with self.server.session_lock:
                self.server.sessions.pop(token, None)
                self.server.sessions[new_token] = key
            self.json_reply(result, cookie=new_token)
        elif url.path in {'/api/' + a for a in ACTIONS}:
            with self.server.store.transaction(write=True) as data:
                user = data['users'].get(key)
                if not user:
                    raise Problem('Войдите в локальный профиль, чтобы сохранить изменения.', 401)
                change(data, user, url.path.rsplit('/', 1)[-1], body)
                result = state(data, user)
            self.json_reply(result)
        else:
            raise Problem('Действие не найдено.', 404)

    def handle_request(self, write):
        try:
            self.dispatch(write)
        except Problem as exc:
            self.json_reply({'error': str(exc)}, exc.status)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except Exception:
            self.json_reply({'error': 'Не удалось выполнить запрос. Проверьте подключение флешки и повторите действие.'}, 500)

    def do_GET(self):
        self.handle_request(False)

    def do_POST(self):
        self.handle_request(True)
