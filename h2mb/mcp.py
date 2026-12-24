"""The bridge between a model program and the referee: a Model Context Protocol server on standard input and output, which passes
every call to the referee's socket.   python -m h2mb.mcp SOCKET"""
import json
import socket
import sys


def main(path):
    s = socket.socket(socket.AF_UNIX)
    s.connect(path)
    back = s.makefile('r')

    def ask(q):
        s.sendall((json.dumps(q) + '\n').encode())
        return json.loads(back.readline())
    for line in sys.stdin:
        try:
            q = json.loads(line)
        except ValueError:
            continue
        if 'id' not in q:
            continue
        method, p = q.get('method'), q.get('params') or {}
        if method == 'initialize':
            r = dict(protocolVersion=p.get('protocolVersion', '2025-06-18'), capabilities=dict(tools={}),
                     serverInfo=dict(name='bench', version='0.1.0'))
        elif method == 'tools/list':
            r = dict(tools=[dict(name=t['name'], description=t['description'], inputSchema=t['input_schema']) for t in ask({'tool': '?tools'})['tools']])
        elif method == 'tools/call':
            a = ask({'tool': p.get('name'), 'args': p.get('arguments') or {}})
            r = dict(content=[dict(type='text', text=a.get('text', ''))], isError=not a.get('ok'))
        elif method == 'ping':
            r = {}
        else:
            sys.stdout.write(json.dumps(dict(jsonrpc='2.0', id=q['id'], error=dict(code=-32601, message='no method %s' % method))) + '\n')
            sys.stdout.flush()
            continue
        sys.stdout.write(json.dumps(dict(jsonrpc='2.0', id=q['id'], result=r)) + '\n')
        sys.stdout.flush()


if __name__ == '__main__':
    main(sys.argv[1])
