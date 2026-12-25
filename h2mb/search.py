"""A search without a model: thousands of small changes to a version of the function, tried by the compiler. Needs the permuters of the machine's own
tool folder, named in bench.toml:

    [tools]
    qd = "~/tools/qd/qd.py"        # for the game's functions: link-time code generation, many copies in one link
    h2m = "~/tools/h2m.py"         # its `search` for the physics library: one object at a time

run() returns the best versions as whole source files, best first. The caller measures them again with the judge."""
import glob
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import tempfile
import time

from . import carve


def available(cfg, task):
    return os.path.exists(os.path.expanduser(cfg.tools.get('qd' if task['set'] == 'game' else 'h2m', '')))


def run(ref, start, minutes, keep=3, ideas=()):
    """start: the path of a whole source file. ideas: pairs (old text, new text) inside the function, whose combinations are tried first.
    Returns (paths of the best versions, a line about the search)."""
    room = tempfile.mkdtemp(prefix='h2mb-search-')
    try:
        return (_game if ref.task['set'] == 'game' else _object)(ref, start, minutes, keep, room, list(ideas))
    finally:
        shutil.rmtree(room, ignore_errors=True)


def batch(ref, files, start=None):
    """Many versions that differ only inside the function, in one link: {file: dict(d, code, error)}, or None if this machine or task cannot. start: the file that
    they are versions of, if it is not the tree's own. The other files of the reduced link depend on the tree only, so they are kept from call to call."""
    if ref.task['set'] != 'game':
        return _batch_object(ref, files) if available(ref.cfg, ref.task) else None
    tool = os.path.join(os.path.dirname(os.path.expanduser(ref.cfg.tools.get('qd', ''))), 'qdbatch.py')
    if not os.path.exists(tool):
        return None
    room = ref.batch_room = getattr(ref, 'batch_room', None) or tempfile.mkdtemp(prefix='h2mb-batch-')
    start = start or os.path.join(ref.tree.root, ref.cut.source)
    ref.search_images = 'h2mb-qd-' + os.path.basename(ref.tree.root)
    key = hashlib.sha1()
    for rel in sorted({*ref.tree.touched, ref.cut.source}):
        p = os.path.join(ref.tree.root, rel)
        t = open(p, encoding='latin1').read() if os.path.exists(p) else ''
        key.update((rel + (outside(t, ref.va) or '' if rel == ref.cut.source else t)).encode('latin1'))
    out = os.path.join(room, 'answer.json')
    if os.path.exists(out):
        os.remove(out)
    env = {**_env(ref), 'QD_WORK': room, 'QD_NAME': ref.search_images}
    try:
        subprocess.run([*_gate(ref.cfg), ref.cfg.python, tool, ref.task['id'], start, '--work', room, '--key', key.hexdigest(), '--out', out, *files], cwd=room, env=env,
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=1500)
        r = json.load(open(out))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return None if '_fatal' in r else r


def _batch_object(ref, files):
    """The same for a file that is compiled by itself: h2m measures them one after the other in one process. Its figures stand for the code."""
    out = {}
    for k in range(0, len(files), 60):
        part = files[k:k + 60]
        try:
            r = subprocess.run([*ref.cfg.wrapper, ref.cfg.python, os.path.expanduser(ref.cfg.tools['h2m']), 'score', ref.task['id'], *part], cwd=ref.tree.root, env=_env(ref),
                               capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=1500)
        except (OSError, subprocess.TimeoutExpired):
            return None
        lines = [l for l in r.stdout.splitlines() if l.strip()]
        for p in part:
            line = next((l for l in lines if l.rstrip().endswith(os.path.basename(p))), '')
            m = re.search(r'dist\s+(\d+)', line)
            if 'MATCH' in line or m:
                out[p] = dict(d=0 if 'MATCH' in line else int(m[1]), code=line[:line.rindex(os.path.basename(p))].rsplit('  ', 1)[0].strip())
            elif line:
                out[p] = dict(error=re.sub(r'^.*?(?=error C)|\s+\S*$', '', line)[:200])
    return out if len(out) == len(files) else None


def outside(text, va):
    """The file without the function's body, or None if it is not there."""
    m = re.search(r'^//\s*@retail 0x0*%x\b' % va, text, re.M | re.I)
    try:
        a = text.index('{', m.end())
        return text[:a] + text[carve.match(text, a) + 1:]
    except (AttributeError, ValueError):
        return None


HELPER = re.compile(r'^(?:(?:static|inline|PRIVATE|__forceinline|__inline)\b[^;{}#()]*?\b(\w+)\s*\((?:[^;{}()]|\([^;{}()]*\))*\)\s*(?:const\s*)?\{|#define\s+(\w+))', re.M)


PLAIN = re.compile(r'^[ \t]*(?!return\b|else\b|typedef\b|struct\b|class\b|union\b|enum\b|extern\b|case\b|namespace\b)[A-Za-z_][\w \t*&]*?[ \t*&](\w+)[ \t]*\((?:[^;{}()]|\([^;{}()]*\))*\)\s*(?:const\s*)?\{()', re.M)


def quiet(text):
    """The text with blanks in place of comments, strings and characters: the same places, but nothing in them that looks like code."""
    return re.sub(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', lambda m: re.sub(r'[^\n]', ' ', m[0]), text, flags=re.S)


def helpers_apart(text):
    """(text without its helpers and macros, {name: definition}): what a version may bring along of its own. Functions of the game, with their marker, stay."""
    out, defs, at, code = [], {}, 0, quiet(text)
    for m in sorted([*HELPER.finditer(code), *PLAIN.finditer(code)], key=lambda m: m.start()):
        if m.start() < at or re.search(r'//\s*@retail[^\n]*\s*$', text[max(0, m.start() - 200):m.start()]):
            continue
        if m[1]:
            try:
                end = carve.match(text, m.end() - 1) + 1
            except ValueError:
                continue
        else:
            end = m.end()
            while True:
                n = text.find('\n', end)
                n = len(text) if n < 0 else n
                if text[end:n].rstrip().endswith('\\') and n < len(text):
                    end = n + 1
                    continue
                end = n
                break
        name = m[1] or m[2]
        if name in defs:                                              # overloads, or a macro defined twice: leave them alone
            continue
        defs[name] = text[m.start():end]
        out.append(text[at:m.start()])
        at = end
    return ''.join(out) + text[at:], defs


def together(own, texts, va):
    """Versions that differ in the function and in inline helpers or macros before it, made into versions that differ in the function only: every other helper
    stands in the file under a name of its own. own: the file as it is. Returns the new texts, or None if they differ in something else."""
    from .expert import plain
    mark = re.compile(r'^//\s*@retail 0x0*%x\b' % va, re.M | re.I)

    def cut(t):
        m = mark.search(t)
        a = t.index('{', m.end())
        z = carve.match(t, a) + 1
        return t[:m.start()], t[m.start():a], t[a:z], t[z:]
    try:
        pre, head, _, post = cut(own)
        bare, defs = helpers_apart(pre)
        squeeze = lambda x: re.sub(r'\s+', ' ', plain(x))
        bare, end = squeeze(bare), squeeze(post)
        extra, out = {}, []
        for t in texts:
            p, h, body, q = cut(t)
            b, d = helpers_apart(p)
            if squeeze(b) != bare or squeeze(q) != end or squeeze(h) != squeeze(head):
                return None
            new = {n: x for n, x in d.items() if squeeze(x) != squeeze(defs.get(n, ''))}
            while True:                                               # a helper that calls a changed one is another one too
                more = {n: x for n, x in d.items() if n not in new and any(re.search(r'\b%s\b' % c, x) for c in new)}
                if not more:
                    break
                new.update(more)
            tag = hashlib.sha1(repr(sorted((n, squeeze(x)) for n, x in new.items())).encode('latin1', 'replace')).hexdigest()[:6]
            rename = lambda x: re.sub(r'(?<![\w.])(?<!->)(%s)\b' % '|'.join(map(re.escape, new)), lambda m: '%s__v%s' % (m[1], tag), x) if new else x
            for n, x in d.items():                                    # in the order of the file
                if n in new:
                    extra.setdefault((n, tag), rename(x))
            out.append(rename(body))
        front = pre.rstrip('\n') + '\n\n' + '\n\n'.join(extra.values()) + '\n\n' + head
        return [front + b + post for b in out]
    except (AttributeError, ValueError):
        return None


def tidy(text, va):
    """The file with the function laid out as the search tools expect it: its braces on lines of their own, and nothing inside it at the start of a line."""
    m = re.search(r'^//\s*@retail 0x0*%x\b' % va, text, re.M | re.I)
    try:
        a = text.index('{', m.end())
        z = carve.match(text, a)
    except (AttributeError, ValueError):
        return text
    body = text[a + 1:z]
    if body and not body.startswith('\n'):
        body = '\n\t' + body.lstrip(' \t')
    lines = [('\t' + l if l and not l[0].isspace() and l[0] != '#' else l) for l in body.split('\n')]
    body = '\n'.join(lines)
    return text[:a].rstrip() + '\n{' + body.rstrip(' \t').rstrip('\n') + '\n}' + text[z + 1:]


def forget(ref):
    """Removes the reduced images of the run's searches."""
    if getattr(ref, 'batch_room', None):
        shutil.rmtree(ref.batch_room, ignore_errors=True)
    name = getattr(ref, 'search_images', None)
    for s in 'abc' if name else '':
        subprocess.run([ref.cfg.python, os.path.expanduser(ref.cfg.tools['h2m']), 'scratch', 'rm', '--scratch', '%s_%s' % (name, s)], cwd=ref.tree.root, env=_env(ref),
                       capture_output=True, stdin=subprocess.DEVNULL)


def _env(ref):
    from . import backend
    return {**backend._env(ref), 'JRT': ref.tree.root, 'QD_INGATE': '1'}


def _gate(cfg):
    """The queue for heavy jobs, once for the whole search: its two compilers together need twice what a build does."""
    w = list(cfg.wrapper)
    for k, x in enumerate(w[:-1]):
        if x in ('--need', '--max') and w[k + 1].isdigit():
            w[k + 1] = str(int(w[k + 1]) + 2)
    return w


def _game(ref, start, minutes, keep, room, ideas):
    text = open(start, encoding='latin1').read()
    if tidy(text, ref.va) != text:
        start = os.path.join(room, os.path.basename(start))
        open(start, 'w', encoding='latin1').write(tidy(text, ref.va))
    cfg, name = ref.cfg, 'h2mb-qd-' + os.path.basename(ref.tree.root)
    env = {**_env(ref), 'QD_WORK': room, 'QD_NAME': name}
    tool, out, more = os.path.expanduser(cfg.tools['qd']), os.path.join(room, 'out'), []
    if ideas:
        open(os.path.join(room, 'ideas.txt'), 'w', encoding='latin1').write('\n====\n'.join('%s\n----\n%s' % i for i in ideas))
        more = ['--alts', os.path.join(room, 'ideas.txt'), '--alt-weight', '14']
    try:
        r = subprocess.run([*_gate(cfg), cfg.python, tool, ref.task['id'], start, '--out', out, '--minutes', str(minutes), '--budget', '1000000', '--drain', '1', '--seed', str(sum(getattr(ref, 'searched', {}).values()) or 1), '--stop-on-match', *more],
                           cwd=room, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60 * minutes + 3600)
        said = r.stdout + r.stderr[-800:]
    except subprocess.TimeoutExpired as e:
        said = 'the search did not end in time ' + str(e)[:200]
    ref.search_images = name                               # they stay for the next search of this run: forget() removes them
    n = re.search(r'stage-1 variants (\d+)', said)
    codes = re.search(r'stage-1 distinct codes (\d+)', said)
    found = sorted(glob.glob(out + '/match_*.cpp')) + [p for p in [out + '/best.cpp'] if os.path.exists(p)]
    try:
        elite = sorted(json.load(open(out + '/archive.json'))['archive'], key=lambda e: (e['s1d'], e['hunks']))
        found += [p for p in ('%s/t/elite_%d.cpp' % (out, e['id']) for e in elite[:10]) if os.path.exists(p)]
    except (OSError, ValueError, KeyError):
        pass
    paths = _collect(ref, found, keep)
    if not n:
        return paths, 'the search failed: ' + ' '.join(said.split())[-400:]
    return paths, '%s variants, %s different codes' % (format(int(n[1]), ','), format(int(codes[1]), ',') if codes else '?')


def combine(text, ideas, most=160):
    """Every idea alone at each of its places, then pairs, then triples."""
    single, out = [], []
    for old, new in ideas:
        at = text.find(old)
        while at >= 0 and old and len(single) < 60:
            single.append((at, at + len(old), new))
            at = text.find(old, at + 1)
    for size in (1, 2, 3):
        for c in itertools.combinations(sorted(single), size):
            if all(x[1] <= y[0] for x, y in zip(c, c[1:])):
                t = text
                for lo, hi, new in reversed(c):
                    t = t[:lo] + new + t[hi:]
                out.append(t)
                if len(out) >= most:
                    return out
    return out


def _ideas_object(ref, start, ideas, room):
    """The combinations of a model's ideas for one object, measured by h2m. Returns the best file, or start."""
    cfg, text = ref.cfg, open(start, encoding='latin1').read()
    a = re.search(r'^//\s*@retail 0x0*%x\b' % ref.va, text, re.M | re.I).start()
    b = carve.match(text, text.index('{', a)) + 1
    files = []
    for n, t in enumerate(combine(text[a:b], ideas)):
        files.append('%s/idea%03d.cpp' % (room, n))
        open(files[-1], 'w', encoding='latin1').write(text[:a] + t + text[b:])
    best = (None, start)
    for k in range(0, len(files), 40):
        r = subprocess.run([*cfg.wrapper, cfg.python, os.path.expanduser(cfg.tools['h2m']), 'score', ref.task['id'], *files[k:k + 40]], cwd=ref.tree.root, env=_env(ref),
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=1800)
        for line in r.stdout.splitlines():
            f = re.search(r'(idea\d+)\.cpp', line)
            m = re.search(r'lock\s+(\d+)\s+dist\s+(\d+)', line)
            if f and ('MATCH' in line or m):
                key = (0, 0) if 'MATCH' in line else (int(m[2]), int(m[1]))
                if best[0] is None or key < best[0]:
                    best = key, '%s/%s.cpp' % (room, f[1])
    return best[1], len(files), best[0]


def _object(ref, start, minutes, keep, room, ideas):
    """One object at a time: h2m's beam search. It writes its finds beside its own notes: only what is new there is ours."""
    cfg, first, tried = ref.cfg, [], 0
    tool = os.path.expanduser(cfg.tools['h2m'])
    if ideas:
        start, tried, key = _ideas_object(ref, start, ideas, room)
        first = [start] if key else []
        if key == (0, 0):
            return _collect(ref, first, keep), '%d combinations of your ideas' % tried
    began = time.time()
    try:
        r = subprocess.run([*cfg.wrapper, cfg.python, tool, 'search', ref.task['id'], '--start', start, '--time', str(int(60 * minutes)), '--jobs', '2'], cwd=ref.tree.root,
                           env=_env(ref), capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60 * minutes + 1500)
        said = r.stdout + r.stderr[-800:]
    except subprocess.TimeoutExpired as e:
        said = 'the search did not end in time ' + str(e)[:200]
    m = re.search(r'\(files and log in (\S+)\)', said)
    folder = os.path.normpath(os.path.join(ref.tree.root, m[1])) if m else None
    new = [p for p in glob.glob(folder + '/*.cpp') if os.path.getmtime(p) >= began - 1] if folder else []
    new.sort(key=os.path.getmtime, reverse=True)                      # every find is better than the one before it
    paths = _collect(ref, new + first, keep)
    for p in new:
        os.remove(p)
    n = re.findall(r'(\d+) candidates scored', said)
    if not m:
        return paths, 'the search failed: ' + ' '.join(said.split())[-400:]
    return paths, '%s variants, %d better ones%s' % (n[-1] if n else 'its', len(new), ', and %d combinations of your ideas' % tried if tried else '')


def _collect(ref, found, keep):
    folder = os.path.join(ref.work, 'search')
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    seen, paths = set(), []
    for p in found:
        t = open(p, encoding='latin1').read()
        if t not in seen and len(paths) < keep:
            seen.add(t)
            paths.append(os.path.join(folder, '%d.cpp' % (len(paths) + 1)))
            shutil.copyfile(p, paths[-1])
    return paths
