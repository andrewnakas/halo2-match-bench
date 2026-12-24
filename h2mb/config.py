"""bench.toml: where the project, the compiler and the game file are on this machine. See bench.example.toml."""
import json
import os
import shlex
import tomllib

HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Config:
    def __init__(self, path=None):
        path = path or os.environ.get('H2MB_CONFIG') or os.path.join(HOME, 'bench.toml')
        if not os.path.exists(path):
            raise SystemExit('%s not found: copy bench.example.toml and fill it in' % path)
        d = tomllib.load(open(path, 'rb'))
        self.repo = os.path.expanduser(d['project']['repo'])
        self.python = os.path.expanduser(d['project'].get('python', 'python3'))
        self.toolchain = {k: ([os.path.expanduser(x) for x in v] if isinstance(v, list) else os.path.expanduser(v) if isinstance(v, str) else v)
                          for k, v in d['toolchain'].items()}
        run = d.get('run', {})
        w = run.get('wrapper', [])
        self.wrapper = shlex.split(w) if isinstance(w, str) else list(w)
        self.jobs = int(run.get('jobs', 2))
        self.full_jobs = int(run.get('full_jobs', 4))
        self.state = os.path.expanduser(run.get('state', os.path.join(HOME, 'state')))
        self.runs = os.path.expanduser(run.get('runs', os.path.join(HOME, 'runs')))
        self.tools = d.get('tools', {})
        self.models = d.get('models', {})

    def tree(self, which='final'):
        """A finished checkout with its full build: 'final', where every function matches, or 'game' or 'havok', the source as
        it stood when that set's endgame began (the warm track)."""
        return os.path.join(self.state, 'tree-' + which)

    def spec(self, tree):
        """The file that the judge's process reads."""
        path = os.path.join(tree, 'build', 'h2mb.json')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        json.dump(dict(tree=tree, toolchain=self.toolchain), open(path, 'w'))
        return path


def tasks(path=None):
    d = json.load(open(path or os.path.join(HOME, 'tasks', 'tasks.json')))
    cal = os.path.join(HOME, 'tasks', 'calibration.json')
    c = json.load(open(cal))['tasks'] if os.path.exists(cal) else {}
    for t in d['tasks']:
        t.update(c.get(t['id'], {}), final=d['final'])
    return d


def task(ident):
    ident = ident.lower().removeprefix('0x').lstrip('0')
    for t in tasks()['tasks']:
        if t['id'] == ident:
            return t
    raise SystemExit('no task %s' % ident)
