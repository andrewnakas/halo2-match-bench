"""One run of one task: the tools a model gets, its budget, and the record of what it did. The model never talks to the
compiler itself. It changes files in its workspace, and the referee builds them in a private tree and reports."""
import contextlib
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time

from . import box, calibrate, config, listing, rules, workspace

LIMITS = dict(builds=200, minutes=120)
TEXT = 60000


class Over(Exception):
    pass


def new(cfg, task, track, out, toolset='core', limits=None):
    from .expert import Expert
    return (Expert if toolset == 'expert' else Referee)(cfg, task, track, out, toolset, limits)


def unpack(rows):
    return [listing.Row(*r) for r in rows]


class Referee:
    def __init__(self, cfg, task, track, out, toolset='core', limits=None):
        self.cfg, self.task, self.track, self.out, self.toolset = cfg, task, track, out, toolset
        self.limits = {**LIMITS, **(limits or {})}
        os.makedirs(out, exist_ok=True)
        self.cut = workspace.Cut(cfg.repo, task, track)
        self.reference = cfg.tree(workspace.reference(track, task))
        self.va = self.cut.va
        self.work = os.path.join(out, 'work')
        self.base = workspace.make(self.reference, self.cut, track, self.work)
        if toolset != 'core':
            shutil.copytree(os.path.join(config.HOME, 'guides'), os.path.join(self.work, 'guides'))
        # a tree of its own: two runs of one task must never build each other's files
        self.tree = workspace.BuildTree(self.reference, tempfile.mkdtemp(prefix='run-%s-' % task['id'], dir=cfg.state))
        self.log = open(os.path.join(out, 'events.jsonl'), 'a')
        self.lock = threading.RLock()
        self.began = time.time()
        self.waited = 0.0                    # builds and the queue for them, and a busy service: not the model's time
        self.building = None
        self.builds = 0
        self.best = None                     # (key, result, changed files)
        self.last = None
        self.first = None
        self.done = False
        self.calls = 0
        self.asm_cache = {}
        self.server = None

    # -- record -------------------------------------------------------------------------------------------------------------

    def event(self, kind, **data):
        self.log.write(json.dumps(dict(t=round(time.time() - self.began, 1), kind=kind, **data)) + '\n')
        self.log.flush()

    def minutes(self):
        return ((self.building or time.time()) - self.began - self.waited) / 60

    @contextlib.contextmanager
    def clock_stopped(self):
        self.building = time.time()
        try:
            yield
        finally:
            self.waited, self.building = self.waited + time.time() - self.building, None

    def budget(self):
        return '%d of %d builds and %.0f of %d minutes used' % (self.builds, self.limits['builds'], self.minutes(), self.limits['minutes'])

    def late(self, grace=0):
        """Whether the whole run has lasted longer than its --wall."""
        return bool(self.limits.get('wall')) and time.time() - self.began > 60 * (self.limits['wall'] + grace)

    def check(self):
        if self.done:
            raise Over('The run is over.')
        if self.minutes() > self.limits['minutes'] or self.late():
            raise Over('The time is up. Your best version counts.')

    # -- building -----------------------------------------------------------------------------------------------------------

    def reasons(self, texts):
        """texts: file -> new text. Why they must not be built."""
        out = []
        for rel, text in texts.items():
            old = os.path.join(self.reference, rel)
            given = self.cut.text(self.track) if rel == self.cut.source else workspace.read(old) if os.path.exists(old) else ''
            out += ['%s: %s' % (rel, x) for x in rules.forbidden(text, given)]
        return out

    def _allowed(self):
        bad = self.reasons({rel: workspace.read(os.path.join(self.work, rel)) for rel, d in workspace.snapshot(self.work).items() if d != self.base.get(rel)})
        if bad:
            self.event('forbidden', what=bad[:10])
            raise ValueError('not built: ' + '; '.join(bad[:5]))

    def hide(self, text):
        """Names of this machine's folders do not belong in what a model reads."""
        for path, name in ((self.tree.root, '/tree'), (os.path.abspath(self.work), '/work'), (self.reference, '/tree'), (config.HOME, '/bench'), (os.path.expanduser('~'), '/home')):
            for form in (path, path.replace('/', '\\'), 'Z:' + path.replace('/', '\\'), 'z:' + path.replace('/', '\\')):
                text = re.sub(re.escape(form), lambda m: name, text, flags=re.I)
        return text

    def _judge(self):
        if self.builds >= self.limits['builds']:
            raise Over('No builds left. Your best version counts.')
        self.builds += 1
        with self.clock_stopped():
            return calibrate.judge(self.cfg, self.tree.root, self.va, level=self.task.get('level' if self.track == 'cold' else 'start_level') or 0)

    def _note(self, r, changed, label=''):
        self.event('build', n=self.builds, label=label, ok=r['ok'], match=r['match'], lock=r.get('lock'), dist=r.get('dist'),
                   sem=r.get('sem'), size=r.get('size'), errors=len(r.get('errors') or []), minutes=round(self.minutes(), 1))
        if not r['ok']:
            return
        self.first = self.first or r
        key = (not r['match'], r['dist'], r['lock'])
        if self.best is None or key < self.best[0] or r['match']:       # of several matches the last: the one that is submitted
            files = {}
            for rel in changed:
                p = os.path.join(self.tree.root, rel)
                files[rel] = workspace.read(p) if os.path.exists(p) else None
            self.best = (key, r, files)
            folder = os.path.join(self.out, 'best')
            shutil.rmtree(folder, ignore_errors=True)
            for rel, text in files.items():
                if text is not None:
                    workspace.write(os.path.join(folder, rel), text)
            json.dump({k: r.get(k) for k in ('match', 'lock', 'dist', 'sem', 'size', 'retail_size')}, open(os.path.join(self.out, 'best.json'), 'w'))

    def say(self, r):
        if not r['ok']:
            return 'NOT BUILT\n' + '\n'.join(r['errors'][:20])
        if r['match']:
            return 'MATCH: every byte is right. Call submit.'
        s = ('score %d (instructions that differ position by position, plus the difference in length)\n'
             'aligned %d (instructions that differ once the two listings are aligned)\n'
             'operations %d (operations missing or extra, whatever registers they use)\n'
             'size %d bytes, retail %d; %d instructions, retail %d; first difference at +%#x'
             % (r['lock'], r['dist'], r['sem'], r['size'], r['retail_size'], r['instructions'], r['retail_instructions'], r['first_difference']))
        return s

    # -- the tools ----------------------------------------------------------------------------------------------------------

    def t_task(self):
        from . import prompts
        return prompts.task_text(self)

    def t_budget(self):
        return self.budget()

    def t_score(self):
        self._allowed()
        changed = self.tree.apply(self.work, self.base)
        first = not self.asm_cache.get('start')
        if first:                      # the workspace as given differs from the reference tree, though the model changed nothing
            self.tree.put(self.cut.source, workspace.read(os.path.join(self.work, self.cut.source)))
            self.asm_cache['start'] = True
        r = self._judge()
        self._note(r, changed or [self.cut.source])
        self.last = r
        best = self.best[1] if self.best else None
        tail = '' if not best or best is r else '\nbest so far: score %d, aligned %d, operations %d' % (best['lock'], best['dist'], best['sem'])
        return self.say(r) + tail + '\n' + self.budget()

    def t_diff(self, context=3, start=None, end=None):
        r = self.last
        if not r or not r['ok']:
            return 'Nothing built yet: call score first.'
        ours, retail = unpack(r['ours']), unpack(r['retail'])
        if start is not None or end is not None:
            lo, hi = int(str(start or '0'), 0), int(str(end or '0xffffff'), 0)
            retail = [x for x in retail if lo <= x.offset < hi]
            ours = [x for x in ours if lo - 64 <= x.offset < hi + 64]
        return listing.side_by_side(ours, retail, context=int(context))

    def t_asm(self, address=None):
        va = int(str(address), 16) if address else self.va
        if va not in self.asm_cache:
            out = os.path.join(self.tree.root, 'build', 'h2mb-asm.json')
            subprocess.run([self.cfg.python, '-m', 'h2mb.judge', '--asm', self._asm_spec(), '%x' % va, out], cwd=config.HOME,
                           capture_output=True, stdin=subprocess.DEVNULL)
            self.asm_cache[va] = json.load(open(out)) if os.path.exists(out) else None
            if os.path.exists(out):
                os.remove(out)
        d = self.asm_cache[va]
        if not d:
            return 'No function starts at %x.' % va
        return d['head'] + '\n' + '\n'.join('+%-5x %s' % (o, t) for o, t in d['rows'])

    def _asm_spec(self):
        return self.cfg.spec(self.tree.root)

    def t_try_files(self, files):
        """Each file is a whole version of the task's source file. None of them has to be the workspace's own."""
        table = []
        self._allowed()
        self.tree.apply(self.work, self.base)
        own = workspace.read(os.path.join(self.work, self.cut.source))
        for f in list(files)[:60]:
            p = self.path(f)
            if not os.path.isfile(p):
                table.append('%-32s no such file' % f)
                continue
            self.check()
            bad = self.reasons({self.cut.source: workspace.read(p)})
            if bad:
                table.append('%-32s not built: %s' % (f, bad[0][:110]))
                continue
            self.tree.put(self.cut.source, workspace.read(p))
            r = self._judge()
            self._note(r, sorted({*self.tree.touched, self.cut.source}), label=os.path.basename(f))
            table.append('%-32s %s' % (f, 'MATCH' if r['match'] else 'score %5d  aligned %4d  operations %4d  size %5d' % (r['lock'], r['dist'], r['sem'], r['size'])
                                       if r['ok'] else 'not built: ' + (r['errors'] or ['?'])[0][:110]))
            if r['ok']:
                self.last = r
            elif self._pointless(r['errors']):
                table.append('Stopped: this error came twice in a row, so the script that wrote the files is wrong. The rest was not built. The error in full:\n' + '\n'.join(r['errors'][:4]))
                break
        self.tree.put(self.cut.source, own)
        return '\n'.join(table) + '\n(diff shows the last one)\n' + self.budget()

    def _pointless(self, errors):
        """Whether to stop a series of files that do not compile. Only the expert toolset does."""
        return False

    def path(self, name):
        p = os.path.normpath(os.path.join(self.work, str(name).removeprefix('/work/').lstrip('/')))
        real = os.path.realpath(p)
        if not (real + '/').startswith(os.path.realpath(self.work) + '/'):
            raise ValueError('%s is outside the workspace' % name)
        return p

    def t_read_file(self, path, start=1, lines=400):
        text = workspace.read(self.path(path)).split('\n')
        start = max(1, int(start))
        part = text[start - 1:start - 1 + int(lines)]
        more = len(text) - (start - 1 + len(part))
        return '\n'.join('%d\t%s' % (start + i, l) for i, l in enumerate(part)) + ('\n... %d more lines' % more if more > 0 else '')

    def t_write_file(self, path, text):
        workspace.write(self.path(path), text)
        return 'written'

    def t_edit_file(self, path, old, new):
        p = self.path(path)
        s = workspace.read(p)
        n = s.count(old)
        if n != 1:
            return 'NOT CHANGED: the old text stands %d times in the file; it must stand exactly once' % n
        workspace.write(p, s.replace(old, new))
        return 'changed'

    def t_shell(self, command, timeout=120):
        status, out = box.run(self.work, command, min(int(timeout), 900), self.socket)
        return out + ('' if status == 0 else '\n(exit status %s)' % status)

    def t_backend(self, command, file=None, options=''):
        from . import backend
        self.check()
        if self.builds >= self.limits['builds']:
            raise Over('No builds left.')
        self._allowed()
        self.builds += 1
        self.tree.apply(self.work, self.base)
        with self.clock_stopped():
            text = backend.run(self, command, self.path(file) if file else os.path.join(self.work, self.cut.source), options)
        return text + '\n' + self.budget()

    def t_submit(self):
        self.done = True
        self.event('submit')
        return 'The run is over. Thank you.'

    def tools(self):
        from . import prompts
        return prompts.tool_list(self.toolset)

    def call(self, tool, args=None):
        """One tool call. Returns (ok, text)."""
        args = args or {}
        self.calls += 1
        with self.lock if tool != 'shell' else threading.Lock():
            t = time.time()
            try:
                if tool not in {x['name'] for x in self.tools()} | {'budget'}:
                    raise ValueError('no tool %s' % tool)
                if tool not in ('submit', 'budget'):
                    self.check()
                text, ok = getattr(self, 't_' + tool)(**args), True
            except Over as e:
                self.event('over', why=str(e))
                text, ok = str(e), False
            except Exception as e:
                text, ok = '%s: %s' % (type(e).__name__, e), False
            text = self.hide(text)
            if len(text) > TEXT:
                text = text[:TEXT] + '\n... cut'
            short = {k: (v if len(str(v)) < 300 else str(v)[:300] + '...') for k, v in args.items()}
            self.event('call', tool=tool, args=short, ok=ok, chars=len(text), seconds=round(time.time() - t, 1))
            return ok, text

    # -- the socket: the bridge for model programs, and the bench command in the box -----------------------------------------------

    @property
    def socket(self):
        return self.server and self.socket_path

    def listen(self):
        self.socket_path = os.path.join(tempfile.mkdtemp(prefix='h2mb-'), 'bench.sock')
        s = socket.socket(socket.AF_UNIX)
        s.bind(self.socket_path)
        os.chmod(self.socket_path, 0o600)
        s.listen(16)
        self.server = s

        def serve(c):
            with c, c.makefile('r') as f:
                for line in f:
                    try:
                        q = json.loads(line)
                        if q.get('tool') == '?tools':
                            r = dict(ok=True, tools=self.tools())
                        else:
                            ok, text = self.call(q['tool'], q.get('args'))
                            r = dict(ok=ok, text=text)
                    except Exception as e:
                        r = dict(ok=False, text='%s: %s' % (type(e).__name__, e))
                    try:
                        c.sendall((json.dumps(r) + '\n').encode())
                    except OSError:
                        return

        def loop():
            while True:
                try:
                    c, _ = s.accept()
                except OSError:
                    return
                threading.Thread(target=serve, args=(c,), daemon=True).start()
        threading.Thread(target=loop, daemon=True).start()
        return self.socket_path

    def close(self):
        if self.server:
            self.server.close()
            self.server = None
            shutil.rmtree(os.path.dirname(self.socket_path), ignore_errors=True)

    # -- the verdict ------------------------------------------------------------------------------------------------------------

    def verdict(self, full=True):
        """Measures the best version once more, on the whole game when it matches, and removes the private tree."""
        self.done = True
        from . import backend, verdict
        r = verdict.settle(self, full)
        json.dump(r, open(os.path.join(self.out, 'result.json'), 'w'), indent=1)
        self.close()
        backend.forget(self)
        self.tree.remove()
        shutil.rmtree(self.work, ignore_errors=True)
        return r
