from http.client import HTTPConnection
from pathlib import Path
import json
import shutil
import tempfile
import threading
import unittest
from urllib.parse import quote

from app.server import Server
from app.storage import FILENAME, Store


class HttpTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / FILENAME
        shutil.copyfile(Path(__file__).resolve().parents[1] / FILENAME, self.file)
        store = Store(self.file)
        with store.transaction(write=True) as data:
            data['users'].clear()
        self.server = Server(store)
        thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02})
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def call(self, route, body=None, cookie='', headers=None):
        headers = dict({'Cookie': cookie, 'Content-Type':'application/json'}, **(headers or {}))
        conn = HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        try:
            conn.request('GET' if body is None else 'POST', route, None if body is None else json.dumps(body), headers)
            res = conn.getresponse()
            raw = res.read()
            result = json.loads(raw) if res.headers.get_content_type() == 'application/json' else raw
            return res.status, result, res.getheader('Set-Cookie', '').split(';')[0]
        finally:
            conn.close()

    def test_public_catalog_and_assets(self):
        self.assertEqual(self.call('/')[0], 200)
        self.assertEqual(self.call('/api/titles?q=interstellar')[1], [])
        item = self.call('/api/titles/garden')[1]
        self.assertEqual((item['year'], item['episodes'], item['average_episode_minutes']), (2014, 10, 11))
        self.assertEqual(self.call('/api/titles/missing')[0], 404)
        self.assertEqual(self.call('/' + quote(FILENAME))[0], 404)

    def test_validated_requests(self):
        self.assertEqual(self.call('/api/add', {})[0], 401)
        self.assertEqual(self.call('/api/register', [1])[0], 400)
        self.assertEqual(self.call('/api/register', {}, headers={'Origin':'https://example.invalid'})[0], 403)
        self.assertEqual(self.call('/api/state', headers={'Host':'example.invalid'})[0], 403)

    def test_registration_plan_isolation_logout_and_login(self):
        auth = dict(name='Проверка HTTP', password='Пароль123')
        status, state, cookie = self.call('/api/register', auth)
        self.assertEqual(status, 200)
        _, state, _ = self.call('/api/add', dict(id='garden', revision=state['revision']), cookie)
        self.assertEqual(self.call('/api/add', dict(id='fox', revision=0), cookie)[0], 409)
        _, state, _ = self.call('/api/plan', dict(budget=35, revision=state['revision']), cookie)
        self.assertEqual((state['plan']['used'], state['plan']['left']), (33, 2))
        _, state, _ = self.call('/api/create', dict(title='Личный', kind='film', year=2022, minutes=7, revision=state['revision']), cookie)
        private_id = state['queue'][-1]['id']
        _, _, other = self.call('/api/register', dict(name='Второй', password='Пароль123'))
        self.assertEqual(self.call('/api/state', cookie=other)[1]['queue'], [])
        self.assertEqual(self.call('/api/titles/'+private_id, cookie=other)[0], 404)
        self.call('/api/logout', {}, cookie)
        self.assertIsNone(self.call('/api/state', cookie=cookie)[1]['name'])
        _, signed_in, _ = self.call('/api/login', auth)
        self.assertEqual(signed_in['queue'], state['queue'])
