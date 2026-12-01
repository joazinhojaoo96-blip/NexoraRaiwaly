import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
import urllib.parse
import urllib.request
from pathlib import Path

from flask import Flask, jsonify, redirect, request, send_from_directory


def create_app(config=None):
    app = Flask(__name__, static_folder='public')
    app.config.update(DATA_DIR=os.getenv('DATA_DIR', './data'),
                      PUBLIC_URL=os.getenv('PUBLIC_URL', '').rstrip('/'),
                      LINKVERTISE_URL=os.getenv('LINKVERTISE_URL', ''),
                      LINKVERTISE_TOKEN=os.getenv('LINKVERTISE_TOKEN', ''),
                      KEY_HOURS=24, MAX_CONTENT_LENGTH=4096,
                      SECURE_COOKIE=os.getenv('COOKIE_SECURE', 'true') == 'true')
    app.config.update(config or {})
    folder = Path(app.config['DATA_DIR'])
    folder.mkdir(parents=True, exist_ok=True)
    secret_file = folder / 'secret'
    try:
        with secret_file.open('x') as f:
            os.chmod(secret_file, 0o600)
            f.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    secret = secret_file.read_bytes()
    db_path = folder / 'keys.sqlite3'

    def db():
        connection = sqlite3.connect(db_path, timeout=15)
        connection.row_factory = sqlite3.Row
        return connection

    with db() as c:
        c.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS sessions (
          id TEXT PRIMARY KEY, created REAL NOT NULL, pending REAL,
          issued REAL, expires REAL);
        CREATE TABLE IF NOT EXISTS keys (
          digest TEXT PRIMARY KEY, expires REAL NOT NULL, revoked INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS completions (hash TEXT PRIMARY KEY, created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS limits (id TEXT PRIMARY KEY, bucket INTEGER, count INTEGER);
        ''')

    def digest(value):
        return hashlib.sha256(value.encode()).hexdigest()

    def key_for(sid):
        value = hmac.new(secret, ('key:' + sid).encode(), hashlib.sha256).hexdigest().upper()
        return 'ZINC-' + '-'.join(value[i:i+8] for i in range(0, 32, 8))

    def session():
        sid = request.cookies.get('zinc_session', '')
        if not re.fullmatch(r'[a-f0-9]{64}', sid):
            return None
        with db() as c:
            return c.execute('SELECT * FROM sessions WHERE id=? AND created>?',
                             (digest(sid), time.time() - 172800)).fetchone()

    def configured():
        link = urllib.parse.urlsplit(app.config['LINKVERTISE_URL'])
        return (link.scheme == 'https' and link.hostname in ('linkvertise.com', 'link-target.net')
                and not link.username and not link.password
                and re.fullmatch(r'[a-fA-F0-9]{64}', app.config['LINKVERTISE_TOKEN']) is not None
                and app.config['PUBLIC_URL'].startswith('https://'))

    def verify_provider(value):
        query = urllib.parse.urlencode({'token': app.config['LINKVERTISE_TOKEN'], 'hash': value})
        req = urllib.request.Request('https://publisher.linkvertise.com/api/v1/anti_bypassing?' + query,
                                     method='POST', data=b'')
        try:
            with urllib.request.urlopen(req, timeout=6) as response:
                # Only Linkvertise's affirmative boolean response is accepted.
                return response.read(128).strip().lower() == b'true'
        except Exception:
            return False

    app.extensions['verify_provider'] = verify_provider

    @app.before_request
    def guard():
        # Railway's edge proxy supplies the client IP. Never expose the container port directly.
        ip = request.headers.get('X-Forwarded-For', request.remote_addr or '').split(',')[-1].strip()
        if request.path.startswith('/api/') or request.path == '/checkpoint/return':
            bucket = int(time.time() // 60)
            rate_id = digest(ip + ':' + request.path)
            with db() as c:
                c.execute('INSERT INTO limits VALUES (?,?,1) ON CONFLICT(id) DO UPDATE SET '
                          'count=CASE WHEN bucket=excluded.bucket THEN count+1 ELSE 1 END, '
                          'bucket=excluded.bucket', (rate_id, bucket))
                count = c.execute('SELECT count FROM limits WHERE id=?', (rate_id,)).fetchone()[0]
                c.execute('DELETE FROM limits WHERE bucket<?', (bucket-2,))
            if count > 60:
                return jsonify(error='Too many requests. Try again in a minute.'), 429
        if request.method == 'POST' and request.path != '/api/validate':
            if request.headers.get('Origin', '').rstrip('/') != app.config['PUBLIC_URL']:
                return jsonify(error='Open the website directly and try again.'), 403

    @app.after_request
    def headers(response):
        response.headers.update({'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
            'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'DENY',
            'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
        return response

    @app.get('/')
    def home():
        return send_from_directory('public', 'index.html')

    @app.get('/health')
    def health():
        with db() as c:
            c.execute('SELECT 1').fetchone()
        return jsonify(status='ok')

    @app.get('/api/status')
    def status():
        current = session()
        now = time.time()
        active = bool(current and current['expires'] and current['expires'] > now)
        return jsonify(configured=configured(), checkpointCount=1, keyHours=24,
                       key=key_for(current['id']) if active else None,
                       expiresAt=int(current['expires']) if active else None,
                       pending=bool(current and current['pending'] and current['pending'] > now-1800))

    @app.post('/api/start')
    def start():
        if not configured():
            return jsonify(error='Checkpoints are not configured yet. Please check back soon.'), 503
        current = session()
        now = time.time()
        if current and current['expires'] and current['expires'] > now:
            return jsonify(error='Your key is already active. Refresh to view it.'), 409
        sid = secrets.token_hex(32)
        with db() as c:
            c.execute('DELETE FROM sessions WHERE created<?', (now-172800,))
            c.execute('DELETE FROM keys WHERE expires<?', (now,))
            c.execute('DELETE FROM completions WHERE created<?', (now-172800,))
            c.execute('INSERT INTO sessions(id,created,pending) VALUES (?,?,?)', (digest(sid), now, now))
        response = jsonify(url=app.config['LINKVERTISE_URL'])
        response.set_cookie('zinc_session', sid, max_age=172800, secure=app.config['SECURE_COOKIE'],
                            httponly=True, samesite='Lax', path='/')
        return response

    @app.get('/checkpoint/return')
    def callback():
        current = session()
        value = request.args.get('hash', '')
        now = time.time()
        if (not configured() or not current or not current['pending']
                or current['pending'] < now-1800 or not re.fullmatch(r'[a-fA-F0-9]{64}', value)):
            return redirect('/?error=checkpoint')
        # Reserve the receipt before contacting Linkvertise; concurrent replays fail closed.
        with db() as c:
            try:
                c.execute('INSERT INTO completions VALUES (?,?)', (digest(value), now))
            except sqlite3.IntegrityError:
                return redirect('/?error=checkpoint')
        if not app.extensions['verify_provider'](value):
            return redirect('/?error=verification')
        expires = now + 86400
        with db() as c:
            cursor = c.execute('UPDATE sessions SET pending=NULL,issued=?,expires=? '
                               'WHERE id=? AND pending IS NOT NULL AND pending>?',
                               (now, expires, current['id'], now-1800))
            if cursor.rowcount != 1:
                return redirect('/?error=checkpoint')
            c.execute('INSERT INTO keys(digest,expires) VALUES (?,?)',
                      (digest(key_for(current['id'])), expires))
        return redirect('/?success=1')

    @app.post('/api/validate')
    def validate():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or not isinstance(payload.get('key'), str):
            return jsonify(valid=False, error='Send a JSON object containing key.'), 400
        key = payload['key'].strip().upper()
        if not re.fullmatch(r'ZINC-(?:[A-F0-9]{8}-){3}[A-F0-9]{8}', key):
            return jsonify(valid=False)
        with db() as c:
            row = c.execute('SELECT expires FROM keys WHERE digest=? AND revoked=0 AND expires>?',
                            (digest(key), time.time())).fetchone()
        return jsonify(valid=bool(row), expiresAt=int(row['expires']) if row else None)

    @app.errorhandler(413)
    def too_large(_):
        return jsonify(error='Request is too large.'), 413

    return app


if __name__ == '__main__':
    create_app().run(host='0.0.0.0', port=int(os.getenv('PORT', '8080')))
