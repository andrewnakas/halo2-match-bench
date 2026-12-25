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


PROGRAM = '''#!%s
import json, os, sys
d = os.path.dirname(os.path.abspath(__file__))
steps = json.load(open(d + '/steps.json'))
n = len(open(d + '/log').readlines()) if os.path.exists(d + '/log') else 0
def log(text): open(d + '/log', 'a').write(json.dumps([sys.argv[1:], text]) + chr(10))
def say(**e): print(json.dumps(e), flush=True)
def call(step):
    import socket
    for tool, args in step:
        s = socket.socket(socket.AF_UNIX); s.connect(open(d + '/socket').read()); f = s.makefile('rw')
        f.write(json.dumps(dict(tool=tool, args=args)) + chr(10)); f.flush(); f.readline(); s.close()
''' % sys.executable

CODEX = PROGRAM + '''
log(sys.stdin.read())
say(type='thread.started', thread_id='t-1')
if steps[n] == 'limit':
    say(type='turn.failed', error=dict(message='You have hit your usage limit.')); sys.exit(1)
call(steps[n])
say(type='turn.completed', usage=dict(input_tokens=100 * (n + 1), cached_input_tokens=60 * (n + 1), output_tokens=7 * (n + 1)))
'''

CLAUDE = PROGRAM + '''
for line in sys.stdin:
    log(json.loads(line)['message']['content'])
    if steps[n] == 'limit':
        say(type='result', subtype='success', is_error=True, result='You have hit your usage limit.', usage={}, num_turns=0); break
    say(type='assistant', message=dict(id='m%d' % n, usage=dict(input_tokens=1, output_tokens=1)))
    call(steps[n]); n += 1
    say(type='result', subtype='success', is_error=False, usage=dict(input_tokens=40, cache_read_input_tokens=60, output_tokens=7), num_turns=1, total_cost_usd=0.5 * n)
'''
SOLVE = ['write_file', dict(path='src/a.cpp', text='#include "a.h"\n// @retail 0x2000\nlong function_2000(long x) { long y = x + 1; return y * 3; }\n')]


@pytest.fixture(params=['codex', 'claude'])
def program(request, bench, tmp_path, monkeypatch):
    """Runs a stand-in for the model's program, which does the given steps, one list per turn."""
    def go(*steps):
        d = tmp_path / 'bin'
        d.mkdir()
        (d / request.param).write_text(CODEX if request.param == 'codex' else CLAUDE)
        (d / request.param).chmod(0o755)
        (d / 'steps.json').write_text(json.dumps(steps))
        monkeypatch.setenv('PATH', str(d) + os.pathsep + os.environ['PATH'])
        monkeypatch.setenv('CODEX_HOME', str(tmp_path / 'codex'))
        r = bench()
        r.listen()
        (d / 'socket').write_text(r.socket_path)
        u = runners.ALL[request.param](r, 'm')
        r.close()
        return r, u, [json.loads(l) for l in (d / 'log').read_text().splitlines()]
    return go


def test_a_model_that_stops_early_is_told_to_go_on(program):
    r, u, log = program([['asm', {}]], [], [SOLVE, ['score', {}], ['submit', {}]])
    assert r.verdict(full=False)['solved'] and 'broken' not in u
    assert len(log) == 3 and 'Task: match 0x2000' in log[0][1] and all(t.startswith('Go on with the task') for _, t in log[1:])
    assert (u['input'], u['cache_read'], u['output'], u['turns']) == (120, 180, 21, 3)


def test_three_idle_stops_end_the_run(program):
    r, u, log = program([['asm', {}]], [], [], [SOLVE])
    assert len(log) == 3 and 'broken' not in u and not r.verdict(full=False)['solved']


def test_a_usage_limit_is_not_the_models_failure(program):
    r, u, log = program([['asm', {}]], 'limit')
    assert len(log) == 2 and 'usage limit' in u['broken']


def test_codex_is_not_told_that_it_may_only_read(program, request):
    log = program([['submit', {}]])[2]
    if log[0][0][0] == 'exec':
        assert 'include_permissions_instructions=false' in log[0][0] and 'sandbox_mode="read-only"' in log[0][0]


def test_a_session_that_got_long_is_followed_by_a_fresh_one(program, monkeypatch, request):
    from h2mb import expert, referee
    monkeypatch.setattr(referee, 'Referee', expert.Expert)
    monkeypatch.setattr(expert.Expert, '_kit', lambda self: 'THE KIT')
    monkeypatch.setattr('h2mb.verdict.whole_game', lambda ref, tree: (dict(target=True, lost=[]), None))
    monkeypatch.setattr(expert, 'SESSION', 6000)
    r, u, log = program([['read_file', dict(path='src/a.cpp')]] * 60, [SOLVE, ['score', {}], ['submit', {}]])
    assert r.verdict(full=False)['solved'] and 'broken' not in u and r.session == 2 and len(log) == 2
    assert 'THE KIT' in log[0][1] and 'You are in session 2' in log[1][1] and 'THE KIT' not in log[1][1]
    assert not any('resume' in a for a, _ in log) and u['turns'] == 2
    assert u['output'] == (7 + 14 if log[0][0][0] == 'exec' else 14)          # the stand-in for codex counts on, as a real thread would not


def test_a_team_hands_over(bench, monkeypatch):
    from h2mb import expert, referee
    monkeypatch.setattr(referee, 'Referee', expert.Expert)
    monkeypatch.setattr(expert.Expert, '_kit', lambda self: 'THE KIT')
    monkeypatch.setattr('h2mb.verdict.whole_game', lambda ref, tree: (dict(target=True, lost=[]), None))
    saw = []

    def small(ref, model):
        saw.append((ref.opening(), dict(ref.limits)))
        ref.call('write_file', dict(path='src/a.cpp', text='#include "a.h"\n// @retail 0x2000\nlong function_2000(long x) { return (x + 1) * 3; }\n'))
        ref.call('score')
        ref.call('submit')
        return dict(output=10, cost_usd=0.5)

    def large(ref, model):
        saw.append((ref.opening(), dict(ref.limits)))
        ref.call(SOLVE[0], SOLVE[1])
        ref.call('score')
        return dict(output=100, cost_usd=2.0)
    monkeypatch.setitem(runners.ALL, 'small', small)
    monkeypatch.setitem(runners.ALL, 'large', large)
    r = bench(builds=10, minutes=20)
    u = runners.relay(r, [('small:a', dict(runner='small', model='a')), ('large:b', dict(runner='large', model='b'))])
    assert r.best[1]['match'] and u['output'] == 110 and u['cost_usd'] == 2.5 and [p['best'] for p in u['parts']] == [1, 0]
    assert 'THE KIT' in saw[0][0] and saw[0][1] == dict(builds=5, minutes=10.0)
    assert 'You are in session 2' in saw[1][0] and 'return (x + 1) * 3;' in saw[1][0] and saw[1][1] == dict(builds=10, minutes=20.0)
