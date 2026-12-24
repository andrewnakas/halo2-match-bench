"""Starts a model on a task. Every model gets the same text and the same tools. Programs such as claude and codex run with their own
tools switched off: they only see the referee's, through mcp.py. A plain API is driven by a small loop here."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

from . import config, prompts


class Usage(dict):
    def add(self, **k):
        for a, b in k.items():
            self[a] = self.get(a, 0) + (b or 0)


def _bridge(ref):
    return dict(command=sys.executable, args=['-m', 'h2mb.mcp', ref.socket_path], env={'PYTHONPATH': config.HOME})


def _drive(ref, cmd, cwd, env, on_event, prompt=None):
    """Runs a model program and reads its JSON lines until it ends, the run is over or the time is up."""
    transcript = open(os.path.join(ref.out, 'transcript.jsonl'), 'a')
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE if prompt else subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=open(os.path.join(ref.out, 'stderr.txt'), 'a'), text=True, start_new_session=True)
    if prompt:
        p.stdin.write(prompt)
        p.stdin.close()
    import threading

    def watch():
        while p.poll() is None:
            if ref.done or ref.minutes() > ref.limits['minutes'] + 2:
                try:
                    p.wait(45 if ref.done else 5)      # let it report its usage
                except subprocess.TimeoutExpired:
                    ref.event('stopped', why='done' if ref.done else 'time')
                    os.killpg(p.pid, 15)
                return
            time.sleep(2)
    threading.Thread(target=watch, daemon=True).start()
    for line in p.stdout:
        transcript.write(line)
        try:
            on_event(json.loads(line))
        except ValueError:
            pass
    transcript.close()
    return p.wait()


def _env(**more):
    keep = {k: v for k, v in os.environ.items() if not k.startswith(('CLAUDE', 'H2M', 'XDK', 'RETAIL', 'INGATE'))}
    return {**keep, **more}


def claude(ref, model, effort=None, **_):
    """Claude Code, on its own login."""
    u = Usage()
    room = tempfile.mkdtemp(prefix='h2mb-claude-')
    mcp = os.path.join(room, 'mcp.json')
    json.dump({'mcpServers': {'bench': _bridge(ref)}}, open(mcp, 'w'))
    cmd = ['claude', '-p', '--model', model, '--tools', '', '--strict-mcp-config', '--mcp-config', mcp, '--allowedTools', 'mcp__bench',
           '--setting-sources', '', '--system-prompt', prompts.SYSTEM, '--output-format', 'stream-json', '--verbose', '--no-session-persistence']
    if effort:
        cmd += ['--effort', effort]
    seen = {}

    def event(e):
        if e.get('type') == 'system' and e.get('subtype') == 'init':
            ref.event('model', model=e.get('model'), tools=e.get('tools'), version=e.get('claude_code_version'))
        m = e.get('message') or {}
        if e.get('type') == 'assistant' and m.get('usage'):
            seen[m['id']] = m['usage']
        if e.get('type') == 'result':
            t = e.get('usage') or {}
            u.update(input=t.get('input_tokens'), cache_write=t.get('cache_creation_input_tokens'), cache_read=t.get('cache_read_input_tokens'),
                     output=t.get('output_tokens'), turns=e.get('num_turns'), cost_usd=e.get('total_cost_usd'), ended=e.get('subtype'))
    _drive(ref, cmd, room, _env(CLAUDE_CODE_DISABLE_AUTO_MEMORY='1', MCP_TOOL_TIMEOUT='3600000', MCP_TIMEOUT='60000'), event, prompts.task_text(ref))
    if 'output' not in u:
        for t in seen.values():
            u.add(input=t.get('input_tokens'), cache_write=t.get('cache_creation_input_tokens'), cache_read=t.get('cache_read_input_tokens'),
                  output=t.get('output_tokens'))
        u['turns'] = len(seen)
    return u


CODEX_OFF = ('shell_tool', 'unified_exec', 'apps', 'plugins', 'browser_use', 'browser_use_external', 'computer_use', 'image_generation', 'multi_agent',
             'view_image', 'goals', 'tool_suggest', 'skill_search')


def codex(ref, model, effort=None, **_):
    """OpenAI's Codex, on its own login."""
    u = Usage()
    room = tempfile.mkdtemp(prefix='h2mb-codex-')
    b = _bridge(ref)
    q = json.dumps                       # a JSON string is a TOML string too
    cmd = ['codex', 'exec', '--json', '--ignore-user-config', '--ignore-rules', '--ephemeral', '--skip-git-repo-check', '-s', 'read-only', '-C', room]
    for f in CODEX_OFF:
        cmd += ['--disable', f]
    cmd += ['-c', 'web_search="disabled"', '-c', 'mcp_servers.bench.command=%s' % q(b['command']), '-c', 'mcp_servers.bench.args=%s' % q(b['args']),
            '-c', 'mcp_servers.bench.env={PYTHONPATH=%s}' % q(config.HOME), '-c', 'mcp_servers.bench.tool_timeout_sec=3600',
            '-c', 'mcp_servers.bench.default_tools_approval_mode="approve"', '-c', 'approval_policy="never"']
    if model and model != 'default':
        cmd += ['-m', model]
    if effort:
        cmd += ['-c', 'model_reasoning_effort=%s' % q(effort)]

    def event(e):
        t = e.get('usage') or {}
        if e.get('type') == 'turn.completed':
            cached = t.get('cached_input_tokens') or 0
            u.add(input=(t.get('input_tokens') or 0) - cached, cache_read=cached, output=t.get('output_tokens'), turns=1)
        if e.get('type') == 'item.completed' and (e.get('item') or {}).get('type') == 'command_execution':
            ref.event('escape', what=str(e['item'].get('command'))[:200])          # must never happen: its shell is off
    _drive(ref, cmd + ['-'], room, _env(), event, prompts.SYSTEM + '\n\n' + prompts.task_text(ref))
    return u


def gemini(ref, model, **_):
    """Google's Gemini CLI, on its own login."""
    u = Usage()
    room = tempfile.mkdtemp(prefix='h2mb-gemini-')
    os.makedirs(os.path.join(room, '.gemini'))
    b = _bridge(ref)
    json.dump({'mcpServers': {'bench': {**b, 'timeout': 3600000, 'trust': True}}, 'tools': {'core': ['none']}, 'context': {'fileName': 'NONE.md'}},
              open(os.path.join(room, '.gemini', 'settings.json'), 'w'))
    cmd = ['gemini', '--skip-trust', '--approval-mode', 'yolo', '--allowed-mcp-server-names', 'bench', '-e', 'none', '-o', 'stream-json', '-p', ' ']
    if model and model != 'default':
        cmd += ['-m', model]

    def event(e):
        if e.get('type') == 'result':
            t = e.get('stats') or {}
            u.update(input=t.get('input_tokens') or t.get('input'), cache_read=t.get('cached'), output=t.get('output_tokens'), turns=t.get('tool_calls'))
        if e.get('type') == 'tool_use' and not re.search(r'bench|^(task|asm|score|diff|try_files|read_file|write_file|edit_file|shell|submit|backend)$', e.get('tool_name', '')):
            ref.event('escape', what=e.get('tool_name'))
    _drive(ref, cmd, room, _env(), event, prompts.SYSTEM + '\n\n' + prompts.task_text(ref))
    return u


def opencode(ref, model, **_):
    """opencode, with whatever providers its own config has: also local models."""
    u = Usage()
    room = tempfile.mkdtemp(prefix='h2mb-opencode-')
    b = _bridge(ref)
    off = {t: False for t in ('bash', 'read', 'write', 'edit', 'grep', 'glob', 'list', 'patch', 'webfetch', 'websearch', 'task', 'todowrite', 'todoread', 'skill')}
    json.dump({'$schema': 'https://opencode.ai/config.json', 'tools': off, 'share': 'disabled',
               'mcp': {'bench': {'type': 'local', 'command': [b['command'], *b['args']], 'environment': b['env'], 'enabled': True, 'timeout': 60000}}},
              open(os.path.join(room, 'opencode.json'), 'w'))

    def event(e):
        t = ((e.get('part') or {}).get('tokens') or {})
        if t:
            u.add(input=t.get('input'), output=(t.get('output') or 0) + (t.get('reasoning') or 0), cache_read=(t.get('cache') or {}).get('read'), turns=1)
    _drive(ref, ['opencode', 'run', '--format', 'json', '-m', model, prompts.SYSTEM + '\n\n' + prompts.task_text(ref)], room, _env(), event)
    return u


def api(ref, model, base_url='https://api.openai.com/v1', key_env='OPENAI_API_KEY', effort=None, max_tokens=None, extra=None, **_):
    """Any service or local server that speaks the chat completions protocol with tools."""
    u = Usage()
    key = os.environ.get(key_env, '')
    tools = [dict(type='function', function=dict(name=t['name'], description=t['description'], parameters=t['input_schema'])) for t in ref.tools()]
    messages = [dict(role='system', content=prompts.SYSTEM), dict(role='user', content=prompts.task_text(ref))]
    log = open(os.path.join(ref.out, 'transcript.jsonl'), 'a')
    idle = 0
    while not ref.done and ref.minutes() < ref.limits['minutes']:
        body = dict(model=model, messages=messages, tools=tools, **(extra or {}))
        if effort:
            body['reasoning_effort'] = effort
        if max_tokens:
            body['max_tokens'] = max_tokens
        request = urllib.request.Request(base_url.rstrip('/') + '/chat/completions', json.dumps(body).encode(),
                                         {'Content-Type': 'application/json', **({'Authorization': 'Bearer ' + key} if key else {})})
        for wait in (5, 20, 60, 120, None):
            try:
                with urllib.request.urlopen(request, timeout=1800) as f:
                    r = json.load(f)
                break
            except urllib.error.HTTPError as e:
                text = e.read().decode('utf-8', 'replace')[:2000]
                if e.code not in (408, 409, 429, 500, 502, 503, 504, 529) or wait is None:
                    ref.event('api', code=e.code, text=text)
                    if 'context' in text.lower() and len(messages) > 12:
                        messages[2:-8] = [dict(role='user', content='(Earlier steps were cut to fit. Your files are as you left them; best: %s)' % (ref.best and ref.say(ref.best[1])))]
                        while messages[3].get('role') == 'tool':
                            del messages[3]
                        r = None
                        break
                    return Usage(u, ended='api error %s' % e.code)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if wait is None:
                    return Usage(u, ended=str(e))
            t = time.time()
            time.sleep(wait)
            ref.waited += time.time() - t
        if r is None:
            continue
        t = r.get('usage') or {}
        cached = (t.get('prompt_tokens_details') or {}).get('cached_tokens') or 0
        u.add(input=(t.get('prompt_tokens') or 0) - cached, cache_read=cached, output=t.get('completion_tokens'), turns=1, cost_usd=t.get('cost'))
        m = r['choices'][0]['message']
        log.write(json.dumps(m) + '\n')
        log.flush()
        messages.append({k: v for k, v in m.items() if v is not None and k in ('role', 'content', 'tool_calls', 'reasoning_content', 'reasoning_details')})
        calls = m.get('tool_calls') or []
        for c in calls:
            try:
                args = json.loads(c['function'].get('arguments') or '{}')
                ok, text = ref.call(c['function']['name'], args)
            except ValueError as e:
                text = 'The arguments are not valid JSON: %s' % e
            messages.append(dict(role='tool', tool_call_id=c['id'], content=text))
        idle = 0 if calls else idle + 1
        if idle >= 3:
            return Usage(u, ended='stopped calling tools')
        if not calls:
            messages.append(dict(role='user', content='Go on with the task, or call submit. ' + ref.budget()))
    return u


def oracle(ref, model=None, **_):
    """Not a model: writes the known solution. For testing the benchmark itself."""
    if ref.track == 'cold':
        ref.t_write_file(ref.cut.source, ref.cut.solution)
    print(ref.call('score')[1])
    ref.call('submit')
    return Usage()


def nothing(ref, model=None, **_):
    """Not a model: builds the start and gives up."""
    print(ref.call('score')[1])
    ref.call('submit')
    return Usage()


ALL = dict(claude=claude, codex=codex, gemini=gemini, opencode=opencode, api=api, oracle=oracle, nothing=nothing)
