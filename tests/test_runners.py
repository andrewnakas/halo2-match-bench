import http.server
import json
import os
import shutil
import subprocess
import sys
import threading

import pytest

from h2mb import box, prompts, runners


class Fake(http.server.BaseHTTPRequestHandler):
    """A model that solves the miniature task in four steps, after one hiccup of the service."""
    steps = []
    seen = []

    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        Fake.seen.append(q)
        if len(Fake.seen) == 1:
            self.send_response(503)
            self.end_headers()
            self.wfile.write(b'busy')
            return
        name, args = Fake.steps.pop(0)
        m = dict(role='assistant', content=None, tool_calls=[dict(id='c%d' % len(Fake.seen), type='function', function=dict(name=name, arguments=args))])
        body = json.dumps(dict(choices=[dict(message=m)], usage=dict(prompt_tokens=100, completion_tokens=7, prompt_tokens_details=dict(cached_tokens=60)))).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def test_api_runner(bench, monkeypatch):
    monkeypatch.setattr(runners.time, 'sleep', lambda s: None)
    code = '// @retail 0x2000\nlong function_2000(long x) { long y = x + 1; return y * 3; }\n'
    Fake.seen, Fake.steps = [], [('write_file', '{broken'), ('write_file', json.dumps(dict(path='src/a.cpp', text='#include "a.h"\n' + code))), ('score', '{}'), ('submit', '')]
    s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Fake)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    r = bench()
    u = runners.api(r, 'm', base_url='http://127.0.0.1:%d/v1' % s.server_port, key_env='NO_SUCH_KEY')
    s.shutdown()
    v = r.verdict(full=False)
    assert v['solved'] and u['output'] == 28 and u['cache_read'] == 240 and u['turns'] == 4
    assert 'not valid JSON' in Fake.seen[2]['messages'][-1]['content'] and 'MATCH' in Fake.seen[4]['messages'][-1]['content']
    assert [t['function']['name'] for t in Fake.seen[0]['tools']] == [t['name'] for t in prompts.CORE]


def test_mcp_bridge(bench):
    r = bench()
    r.listen()
    b = runners._bridge(r)
    lines = [dict(jsonrpc='2.0', id=1, method='initialize', params={}), dict(jsonrpc='2.0', method='notifications/initialized'),
             dict(jsonrpc='2.0', id=2, method='tools/list'), dict(jsonrpc='2.0', id=3, method='tools/call', params=dict(name='task', arguments={})),
             dict(jsonrpc='2.0', id=4, method='tools/call', params=dict(name='read_file', arguments=dict(path='/etc/passwd'))), dict(jsonrpc='2.0', id=5, method='x')]
    p = subprocess.run([b['command'], *b['args']], input='\n'.join(map(json.dumps, lines)) + '\n', capture_output=True, text=True, env={**os.environ, **b['env']}, timeout=20)
    out = [json.loads(l) for l in p.stdout.splitlines()]
    r.close()
    assert [o['id'] for o in out] == [1, 2, 3, 4, 5] and len(out[1]['result']['tools']) == len(prompts.CORE)
    assert 'Task: match 0x2000' in out[2]['result']['content'][0]['text'] and out[3]['result']['isError'] and 'error' in out[4]


@pytest.mark.skipif(not shutil.which('bwrap') or subprocess.run(['bwrap', '--ro-bind', '/', '/', 'true'], capture_output=True).returncode != 0, reason='no bubblewrap')
def test_the_box(tmp_path):
    (tmp_path / 'a.txt').write_text('hello')
    assert box.run(str(tmp_path), 'cat a.txt; echo new > b.txt') == (0, 'hello') and (tmp_path / 'b.txt').read_text() == 'new\n'
    home = os.path.expanduser('~')
    assert box.run(str(tmp_path), 'ls %s; ls %s' % (home, os.path.dirname(os.path.abspath(__file__))))[0] != 0
    code = 'import socket\ntry:\n socket.create_connection(("127.0.0.1", 22), 2); print("OPEN")\nexcept OSError: print("closed")'
    assert 'closed' in box.run(str(tmp_path), "python3 -c '%s'" % code)[1]
    status, out = box.run(str(tmp_path), 'sleep 30', timeout=1)
    assert status is None and 'stopped' in out
