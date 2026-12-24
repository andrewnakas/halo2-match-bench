"""What a model gets to see: the finished source without the task's function and without hints about it. And the private
tree beside it in which its files are built, which it never sees."""
import csv
import hashlib
import io
import os
import re
import shutil
import subprocess

from . import carve

VISIBLE = ('src', 'include', 'config')
TEXT = ('.c', '.cpp', '.h', '.inc', '.md', '.json', '.csv', '.txt')
GUIDES = ('DECOMPILING.md',)              # of the project's docs; everything that names the task's address is cut out
TRACKS = {'cold': 'the finished source without the function: write it from the disassembly',
          'warm': 'the whole source as it stood when the endgame began, with the function close, or not, but wrong'}


def reference(track, task):
    """Which reference tree a run starts from."""
    return 'final' if track == 'cold' else task['set']


def show(repo, rev, path):
    r = subprocess.run(['git', '-C', repo, 'show', '%s:%s' % (rev, path)], capture_output=True)
    return r.stdout.decode('latin1').replace('\r\n', '\n') if r.returncode == 0 else ''


def read(path):
    return open(path, encoding='latin1', newline='').read().replace('\r\n', '\n')


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='latin1', newline='') as f:
        f.write(text)


class Cut:
    """A task's texts. hole: the finished file without the function (cold). start: the file of the endgame's beginning, without
    the notes about the function (warm). solution: never shown."""

    def __init__(self, repo, task, track='cold'):
        self.va = int(task['va'], 16)
        final = show(repo, task['final'], task['source'])
        before = show(repo, task['before'], task['old_source'])
        c = carve.carve(final, self.va, before)
        self.hole, self.solution = c.text, c.solution()
        self.start = carve.without_notes(before, self.va)
        self.source = task['source'] if track == 'cold' else task['old_source']
        self.signature = c.signature if track == 'cold' else next(carve.signature(x.text) for x in carve.chunks(before) if x.marker == self.va)

    def text(self, track):
        return {'cold': self.hole, 'warm': self.start}[track]


def digest(path):
    return hashlib.sha1(open(path, 'rb').read()).hexdigest()


def snapshot(root):
    out = {}
    for top in VISIBLE:
        for folder, _, names in os.walk(os.path.join(root, top)):
            for n in names:
                p = os.path.join(folder, n)
                if os.path.isfile(p) and not os.path.islink(p):
                    out[os.path.relpath(p, root)] = digest(p)
    return out


def paragraphs_without(text, va):
    hexes = re.compile(r'(?<![0-9a-f])0{0,3}%x(?![0-9a-f])' % va, re.I)
    return '\n\n'.join(p for p in re.split(r'\n\s*\n', text) if not hexes.search(p))


def make(tree, cut, track, dest):
    """Writes the workspace and returns its snapshot."""
    for top in VISIBLE:
        shutil.copytree(os.path.join(tree, top), os.path.join(dest, top))
    mention = re.compile(('%x' % cut.va).encode(), re.I)
    for top in VISIBLE:
        for folder, _, names in os.walk(os.path.join(dest, top)):
            for n in names:
                p = os.path.join(folder, n)
                if n.endswith(('.c', '.cpp', '.h')) and mention.search(open(p, 'rb').read()):
                    write(p, carve.scrub(read(p), cut.va))
    write(os.path.join(dest, cut.source), carve.scrub(cut.text(track), cut.va))
    table = os.path.join(dest, 'config', 'functions.csv')
    rows = list(csv.reader(io.StringIO(read(table))))
    at = rows[0].index('status')
    for r in rows[1:]:
        if int(r[0], 16) == cut.va:
            r[at] = 'todo'
    out = io.StringIO()
    csv.writer(out, lineterminator='\n').writerows(rows)
    write(table, out.getvalue())
    for g in GUIDES:
        p = os.path.join(tree, 'docs', g)
        if os.path.exists(p):
            write(os.path.join(dest, 'docs', g), paragraphs_without(read(p), cut.va))
    return snapshot(dest)


class BuildTree:
    """A private copy of the reference tree with its objects. apply() brings a workspace's changed files into it."""

    def __init__(self, reference, root):
        self.root = root
        if not os.path.exists(os.path.join(root, 'src')):
            os.makedirs(root, exist_ok=True)
            for top in ('src', 'include', 'config', 'tools', 'build'):
                subprocess.run(['cp', '-a', os.path.join(reference, top), root], check=True)
            for folder, _, names in os.walk(os.path.join(root, 'build', 'gen')):     # generated sources name their tree
                for n in names:
                    p = os.path.join(folder, n)
                    b = open(p, 'rb').read()
                    if reference.encode() in b:
                        st = os.stat(p)
                        open(p, 'wb').write(b.replace(reference.encode(), root.encode()))
                        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))

    def put(self, rel, text):
        p = os.path.join(self.root, rel)
        if not os.path.exists(p) or read(p) != text:
            write(p, text)

    def apply(self, workspace, base):
        """base: the workspace's first snapshot. Returns the files that differ from it."""
        now = snapshot(workspace)
        changed = sorted(p for p in now if now[p] != base.get(p))
        gone = sorted(p for p in base if p not in now)
        for rel in changed:
            self.put(rel, read(os.path.join(workspace, rel)))
        for rel in gone:
            p = os.path.join(self.root, rel)
            if os.path.exists(p):
                os.remove(p)
        self.back(set(changed) | set(gone), workspace, base)
        self.touched = set(changed) | set(gone)
        return changed + gone

    touched = frozenset()

    def back(self, still, workspace, base):
        """Files changed at an earlier apply and changed back since."""
        for rel in set(self.touched) - still:
            p = os.path.join(workspace, rel)
            if rel in base:
                self.put(rel, read(p))
            elif os.path.exists(os.path.join(self.root, rel)):
                os.remove(os.path.join(self.root, rel))

    def remove(self):
        shutil.rmtree(self.root, ignore_errors=True)
