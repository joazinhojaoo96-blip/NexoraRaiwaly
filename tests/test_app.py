import tempfile
import time
import unittest
import sqlite3
from unittest.mock import patch
from app import create_app

class KeysTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app({'TESTING': True, 'DATA_DIR': self.temp.name,
            'PUBLIC_URL': 'https://keys.example', 'LINKVERTISE_URL': 'https://linkvertise.com/123/zinc',
            'LINKVERTISE_TOKEN': 'a'*64, 'SECURE_COOKIE': False})
        self.client = self.app.test_client()
        self.origin = {'Origin': 'https://keys.example'}
        self.calls = []
        self.app.extensions['verify_provider'] = lambda receipt: self.calls.append(receipt) or True
    def tearDown(self):
        self.temp.cleanup()
    def start(self):
        return self.client.post('/api/start', headers=self.origin)
    def issue(self):
        self.assertEqual(self.start().status_code, 200)
        self.client.get('/checkpoint/return?hash='+'b'*64)
        return self.client.get('/api/status').json['key']
    def test_issue_validate_restore(self):
        key = self.issue()
        self.assertTrue(key.startswith('ZINC-'))
        self.assertTrue(self.client.post('/api/validate', json={'key':key}).json['valid'])
        self.assertEqual(self.client.get('/api/status').json['key'],key)
        self.assertEqual(self.start().status_code,409)
    def test_direct_callback_replay(self):
        self.client.get('/checkpoint/return?hash='+'b'*64)
        self.assertEqual(self.calls,[])
        self.issue()
        other=self.app.test_client()
        other.post('/api/start',headers=self.origin)
        other.get('/checkpoint/return?hash='+'b'*64)
        self.assertIsNone(other.get('/api/status').json['key'])
        self.assertEqual(len(self.calls),1)
    def test_verification_failure(self):
        self.app.extensions['verify_provider']=lambda _:False
        self.start()
        self.client.get('/checkpoint/return?hash='+'c'*64)
        self.assertIsNone(self.client.get('/api/status').json['key'])
    def test_configuration_origin(self):
        self.assertEqual(self.client.post('/api/start').status_code,403)
        self.app.config['LINKVERTISE_TOKEN']=''
        self.assertEqual(self.start().status_code,503)
        self.assertFalse(self.client.get('/api/status').json['configured'])
    def test_expiry_revocation(self):
        key=self.issue()
        with sqlite3.connect(self.temp.name+'/keys.sqlite3') as db:
            db.execute('UPDATE keys SET revoked=1')
        self.assertFalse(self.client.post('/api/validate',json={'key':key}).json['valid'])
        with sqlite3.connect(self.temp.name+'/keys.sqlite3') as db:
            db.execute('UPDATE keys SET revoked=0,expires=?',(time.time()-1,))
        self.assertFalse(self.client.post('/api/validate',json={'key':key}).json['valid'])
    def test_stale_session_invalid_input(self):
        self.start()
        with sqlite3.connect(self.temp.name+'/keys.sqlite3') as db:
            db.execute('UPDATE sessions SET pending=?',(time.time()-1801,))
        self.client.get('/checkpoint/return?hash='+'d'*64)
        self.assertEqual(self.calls,[])
        for payload in (None,[],{'key':123}):
            self.assertEqual(self.client.post('/api/validate',json=payload).status_code,400)
        self.assertFalse(self.client.post('/api/validate',json={'key':'bad'}).json['valid'])
    def test_provider_fail_closed(self):
        verifier=create_app({'DATA_DIR':self.temp.name}).extensions['verify_provider']
        with patch('urllib.request.urlopen',side_effect=TimeoutError):
            self.assertFalse(verifier('a'*64))
        with patch('urllib.request.urlopen') as mocked:
            mocked.return_value.__enter__.return_value.read.return_value=b'"Invalid token."'
            self.assertFalse(verifier('a'*64))
    def test_rate_limit_headers(self):
        for _ in range(60):
            self.assertEqual(self.client.post('/api/validate',json={'key':'bad'}).status_code,200)
        self.assertEqual(self.client.post('/api/validate',json={'key':'bad'}).status_code,429)
        response=self.client.get('/')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers['Referrer-Policy'],'no-referrer')
        self.assertIn("frame-ancestors 'none'",response.headers['Content-Security-Policy'])
        response.close()

if __name__=='__main__': unittest.main()
