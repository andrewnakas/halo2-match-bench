"""Which inline helpers and macros a function was probably written with, read from its retail code. The compiler expands them, so no call shows them; but
the other functions that use one hold its sequences, fields, globals and constants too. Statistics over the matched functions of the tree, nothing is
compiled. Tested on matched functions of 150 to 1,500 bytes, each left out in turn: the first eight names hold about six in ten of the helpers that the source uses."""
import collections
import math
import os
import pickle
import re

from . import carve, examples, listing, workspace

WORD = re.compile(r'\b[A-Za-z_]\w*\b')
COMMON = 0.05                  # a trait that more functions than this share have says nothing
_loaded = {}


def traits(retail, va, size, skip=()):
    """{trait: number of the instruction that shows it first}: field offsets, globals, callees, constants, and sequences of two and three masked rows."""
    from capstone import CS_ARCH_X86, CS_MODE_32, Cs
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    md.skipdata = True
    code, out = retail.read(va, size), {}
    for k, i in enumerate(md.disasm(code[:listing.tables_from(code, va, md)], va)):
        ops = i.op_str
        for m in re.finditer(r'(\w+)? ?p?t?r? ?(?:fs:)?\[([^\]]*)\]', ops):
            d = re.search(r'([+-]) (0x[0-9a-f]+|\d+)$', m[2])
            if d and not re.search(r'e[sb]p', m[2]) and re.search(r'e[a-z][a-z]', m[2]):
                out.setdefault('field %s%s %s' % (d[1], d[2], ops[:m.start(2)].split(',')[-1].strip(' [')), k)
        for m in re.finditer(r'0x[0-9a-f]+', ops):
            v = int(m[0], 16)
            if retail.low <= v < retail.high and not va <= v < va + size:
                out.setdefault(('call %x' if i.mnemonic in ('call', 'jmp') and '[' not in ops else 'global %x') % v, k)
        c = re.search(r', (0x[0-9a-f]+|-?\d+)$', ops)
        if c and (int(c[1], 0) > 2 or int(c[1], 0) < -1) and not retail.low <= int(c[1], 0) < retail.high:
            out.setdefault('number %s %x' % (i.mnemonic, int(c[1], 0) & 0xffffffff), k)
    loose = [x.loose for x in retail.rows(va, size)]
    for n in (2, 3):
        for k in range(len(loose) - n + 1):
            out.setdefault('|'.join(loose[k:k + n]), k)
    return out


def model(cfg, tree, names, retail=None):
    """What the matched functions show and use: dict(have={trait: [va]}, words={va: names}, users={name: [va]}, file={va: source}). names(): what counts as a helper."""
    if tree in _loaded:
        return _loaded[tree]
    ledger, cache = os.path.join(tree, 'config', 'functions.csv'), os.path.join(tree, 'build', 'h2mb-helpers.pkl')
    if os.path.exists(cache) and os.path.getmtime(cache) > os.path.getmtime(ledger):
        _loaded[tree] = pickle.load(open(cache, 'rb'))
        return _loaded[tree]
    retail, names, have, words, file = retail or examples.Retail(cfg), names(), collections.defaultdict(list), {}, {}
    sizes = {int(r['va'], 16): (int(r['size']), r['source']) for r in examples._rows(ledger) if r['status'] == 'matched' and r['source'] and int(r['size']) >= 8}
    for rel in {s for _, s in sizes.values()}:
        path = os.path.join(tree, rel)
        text = workspace.read(path) if os.path.exists(path) else ''
        for m in re.finditer(r'^//\s*@retail 0x0*([0-9a-f]+)\b.*$', text, re.M | re.I):
            va, a = int(m[1], 16), text.find('{', m.end())
            try:
                if va in sizes and sizes[va][1] == rel and a > 0:
                    words[va], file[va] = {w for w in WORD.findall(text[m.end():carve.match(text, a) + 1]) if w in names}, rel
            except ValueError:
                pass
    for va in words:
        for t in traits(retail, va, sizes[va][0]):
            have[t].append(va)
    users = collections.defaultdict(list)
    for va, ws in words.items():
        for w in ws:
            users[w].append(va)
    _loaded[tree] = dict(have={t: v for t, v in have.items() if 2 <= len(v) <= COMMON * len(words)}, words=words, users=dict(users), file=file)
    pickle.dump(_loaded[tree], open(cache + '.tmp', 'wb'))
    os.replace(cache + '.tmp', cache)
    return _loaded[tree]


def likely(m, shown, va, file, allowed, count=8):
    """[(weight, name, users, first row, last row)], best first. shown: the traits of the function. allowed: names that its file can use."""
    have, words, users, n = m['have'], m['words'], m['users'], len(m['words'])
    near, hits = collections.Counter(), collections.defaultdict(dict)
    for t in shown:
        who = [x for x in have.get(t, ()) if x != va]
        for x in who:
            if len(who) <= 400:
                near[x] += 1 / math.log(1.5 + len(who))
            for w in words[x]:
                hits[w][t] = hits[w].get(t, 0) + 1
    size = collections.Counter()
    for t, v in have.items() if near else ():
        for x in v:
            if x in near:
                size[x] += 1
    kin = collections.Counter()
    for s, x in sorted(((s / math.sqrt(40 + size[x]), x) for x, s in near.items()), reverse=True)[:12]:
        for w in words[x]:
            kin[w] += s
    here = [x for x, f in m['file'].items() if f == file and x != va]
    out = []
    for w, ts in hits.items():
        k = len(users[w]) - (va in users[w])
        if w not in allowed or not k:
            continue
        gain = sorted(((math.log((c + 0.3) / (k + 1.0) * (n - k + 1) / (len(have[t]) - c + 0.5)), t) for t, c in ts.items()), reverse=True)[:4]
        gain = [g for g in gain if g[0] > 0]
        if not gain:
            continue
        home = sum(w in words[x] for x in here)
        weight = sum(g / (1 + 0.7 * j) for j, (g, _) in enumerate(gain)) + math.log(k / n) + 5 * kin[w]
        weight += max(-3, min(4, math.log((home + 0.05) / (len(here) + 1) * n / k)))
        at = sorted(shown[t] for _, t in gain[:3])
        out.append((weight, w, k, at[0], at[-1]))
    return sorted(out, reverse=True)[:count]


def odds(weight):
    """How often a name of this weight was right in the test."""
    return 'very likely' if weight >= 36 else 'likely' if weight >= 22 else 'possible' if weight >= 14 else 'a guess'


def of_task(ref, source):
    """For the task of a run: [dict(name, weight, users, start, end, text, file)]. source: kit.Source of its workspace."""
    from . import kit
    tree = ref.reference

    def names():
        whole = kit.Source(tree)
        return {*whole.helpers, *whole.macros}
    m, retail = model(ref.cfg, tree, names), examples.Retail(ref.cfg)
    own = os.path.join(ref.work, ref.cut.source)
    own = set(WORD.findall(workspace.read(own))) if os.path.exists(own) else set()
    known = {**source.macros, **source.helpers}
    rows = retail.rows(ref.va, ref.task['size'])
    called = set(WORD.findall(' '.join(x.text for x in rows if x.text.startswith('call '))))
    found = likely(m, traits(retail, ref.va, ref.task['size']), ref.va, ref.cut.source,
                   {w for w, (rel, _) in known.items() if (rel.endswith('.h') or w in own) and w not in called}, 20)
    return [dict(name=w, weight=weight, users=k, start=rows[a].offset, end=rows[b].offset, text=known[w][1], file=known[w][0]) for weight, w, k, a, b in found]
