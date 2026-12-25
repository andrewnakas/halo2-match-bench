"""Solved examples: matched functions whose retail code holds the same sequences, with their source. The index is made once per tree from the
retail bytes of every matched function; nothing is compiled. The task's own function is never in an answer."""
import collections
import csv
import math
import os
import pickle
import re

from . import carve, listing, workspace

N = 4
_loaded = {}


def _rows(path):
    with open(path, newline='') as f:
        return list(csv.DictReader(f))


def index(cfg, tree, retail=None):
    """{va: [masked rows]} and {n-gram: [(va, place)]} of the matched functions of a tree."""
    if tree in _loaded:
        return _loaded[tree]
    ledger, cache = os.path.join(tree, 'config', 'functions.csv'), os.path.join(tree, 'build', 'h2mb-examples.pkl')
    if os.path.exists(cache) and os.path.getmtime(cache) > os.path.getmtime(ledger):
        _loaded[tree] = pickle.load(open(cache, 'rb'))
        return _loaded[tree]
    retail = retail or Retail(cfg)
    code, grams, source = {}, collections.defaultdict(list), {}
    for r in _rows(ledger):
        if r['status'] != 'matched' or not r['source'] or int(r['size']) < 8:
            continue
        va = int(r['va'], 16)
        code[va] = masked = [x.loose for x in retail.rows(va, int(r['size']))]
        source[va] = r['source']
        for k in range(len(masked) - N + 1):
            grams[tuple(masked[k:k + N])].append((va, k))
    _loaded[tree] = code, {g: v for g, v in grams.items() if len(v) <= 400}, source
    pickle.dump(_loaded[tree], open(cache + '.tmp', 'wb'))
    os.replace(cache + '.tmp', cache)
    return _loaded[tree]


class Retail:
    """The game file, read without the project's tools: sections by address."""
    def __init__(self, cfg):
        import struct
        self.data = d = open(os.path.expanduser(cfg.toolchain['retail_xbe']), 'rb').read()
        assert d[:4] == b'XBEH'
        base, = struct.unpack_from('<I', d, 0x104)
        count, at = struct.unpack_from('<II', d, 0x11c)
        self.sections = []
        for k in range(count):
            _, va, vsize, raw, rsize = struct.unpack_from('<5I', d, at - base + k * 0x38)
            self.sections.append((va, vsize, raw, rsize))
        self.low, self.high = base, max(va + size for va, size, _, _ in self.sections)

    def read(self, va, size):
        for start, vsize, raw, rsize in self.sections:
            if start <= va < start + vsize:
                part = self.data[raw + va - start:raw + min(rsize, va - start + size)]
                return part + bytes(size - len(part))
        raise ValueError('no section at %x' % va)

    def rows(self, va, size):
        return listing.rows(self.read(va, size), va, lambda v: ('g', False), lambda v, _: self.low <= v < self.high)


def nearest(idx, rows, not_these=(), count=5, bonus=lambda va: 1.0):
    """Matched functions that share the rarest sequences with these masked rows: [(weight, va)]."""
    code, grams, _ = idx
    weight = collections.Counter()
    for g in {tuple(rows[k:k + N]) for k in range(len(rows) - N + 1)}:
        hits = grams.get(g, ())
        for va in {va for va, _ in hits}:
            weight[va] += 1 / math.log(1.5 + len(hits))
    score = [(bonus(va) * w / math.sqrt(40 + len(code[va])), va) for va, w in weight.items() if va not in not_these]
    return sorted(score, reverse=True)[:count]


def at_place(idx, rows, not_these=(), count=4):
    """Matched functions that hold these rows in one piece, or their longest part: (length, [(va, place)])."""
    code, grams, _ = idx
    for length in range(len(rows), N - 1, -1):
        found = []
        for a in range(len(rows) - length + 1):
            piece = rows[a:a + length]
            for va, k in grams.get(tuple(piece[:N]), ()):
                if va not in not_these and code[va][k:k + length] == piece and va not in {v for v, _ in found}:
                    found.append((va, k))
        if found:
            return length, sorted(found, key=lambda f: len(code[f[0]]))[:count]
    return 0, []


def source_of(root, idx, va, most=70):
    """The marked function's text in the workspace, with its marker."""
    rel = idx[2].get(va)
    path = os.path.join(root, rel) if rel else ''
    if not os.path.exists(path):
        return None
    text = workspace.read(path)
    m = re.search(r'^//\s*@retail 0x0*%x\b.*$' % va, text, re.M | re.I)
    if not m:
        return None
    start = text.find('{', m.end())
    semi = text.find(';', m.end())
    if start < 0 or 0 <= semi < start:
        return None
    body = text[m.start():carve.match(text, start) + 1]
    lines = body.split('\n')
    if len(lines) > most:
        lines = lines[:most] + ['    /* ... %d more lines in %s */' % (len(lines) - most, rel)]
    return '%s\n%s' % (rel, '\n'.join(lines))
