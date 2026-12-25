"""Builds one function on a reduced image with the project's own fast check, and measures it against retail. Runs as its own
process in a run's tree:   python -m h2mb.judge SPEC.json VA OUT.json [jobs]

OUT.json: ok, lock (the project's score: instructions that differ position by position, plus the difference in length),
dist, sem (listing.measure), size, retail_size, match, ours / retail (rows), errors, seconds."""
import bisect
import contextlib
import importlib
import io
import json
import re
import sys
import time

from . import listing, upstream


def _errors(text):
    keep = [l.strip() for l in text.splitlines() if re.search(r'\b(error|fatal error|warning C4716)\b', l)]
    return keep[:40]


def names(check, build, tree):
    """The project's names of functions by retail address, and the globals that its sources name by address."""
    rows = check.read_rows(tree + '/config/functions.csv')
    marked = {m.retail: m.name for m in build.marked_sources(tree) + build.stub_sources(tree)}

    def name(value):
        """(what to call the address, whether it is a function of the project's own source)"""
        if value in marked:
            return marked[value], True
        if value in rows:
            return rows[value]['name'] or 'function_%x' % value, False
        return 'g_%x' % value, False
    return name, marked


def neighbours(check, build, tree, va):
    """The marked functions that call va or that it calls."""
    rows = check.read_rows(tree + '/config/functions.csv')
    calls = {k: {int(c, 16) for c in (r.get('calls') or '').split()} for k, r in rows.items()}
    marked = {m.retail for m in build.marked_sources(tree)}
    return {k for k in (calls.get(va, set()) | {k for k, c in calls.items() if va in c}) if k in marked}


def whole(check, build, reduced, va, retail, jobs, tree, xdk):
    """Level 2: links the whole game and looks at the one function in it."""
    build.build(tree, xdk, jobs=jobs)
    rows = check.read_rows(tree + '/config/functions.csv')
    marked, stubs = build.marked_sources(tree), build.stub_sources(tree)
    check.check_unique_markers(marked + stubs)
    ours = reduced.Image.read(tree + '/build/' + build.MAP_NAME, tree + '/build/' + build.EXE_NAME)
    standin = check.StandinCalls(ours.linkmap, ours.image, marked)
    identity = check.Identity(ours.linkmap, rows, marked + stubs, standin)
    m = next((m for m in marked if m.retail == va), None)
    if m is None:
        raise SystemExit('no @retail marker in src/ for: %#x' % va)
    entry, _ = check.check_one(m, rows[va], ours, retail, identity, standin, check.Targets(identity, ours.image, retail))
    check.settle_statuses({'%08x' % va: entry})


def run(spec, va, jobs=2, level=0):
    """level 0: the project's reduced image. 1: the same with the function's callers and callees in full. 2: the whole game."""
    started = time.time()
    tree = spec['tree']
    build = upstream.load(tree, spec['toolchain'])
    check = importlib.import_module('check')
    xbe = importlib.import_module('xbe')
    retail = xbe.Xbe(xbe.retail_xbe_path())
    seen = {}
    one = check.check_one

    def spy(m, row, ours, *rest):
        entry, symbol = one(m, row, ours, *rest)
        if m.retail != va:
            return entry, symbol
        seen.update(ours=ours, symbol=symbol, entry=entry, row=row, name=m.name)
        return entry, symbol
    check.check_one = spy
    out = io.StringIO()
    error = None
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            if level == 2:
                whole(check, build, importlib.import_module('reduced'), va, retail, jobs, tree, spec['toolchain']['xdk_dir'])
            else:
                check.fast_check({va} | (neighbours(check, build, tree, va) if level == 1 else set()), retail, jobs, root=tree)
        except (SystemExit, Exception) as e:          # a compile error ends upstream's check this way
            error = '%s: %s' % (type(e).__name__, e)
    log = out.getvalue()
    result = dict(ok=False, match=False, seconds=round(time.time() - started, 1), errors=_errors(log + '\n' + (error or '')))
    entry = seen.get('entry')
    if not entry or seen.get('symbol') is None:
        result['errors'] = result['errors'] or [(error or log.strip() or 'no result')[-1500:]]
        return result
    size = int(seen['row']['size'])
    lowest, highest = retail.base, max(s.va + s.vsize for s in retail.sections)
    name, marked = names(check, build, tree)

    def constant(read):
        def at(value, mnemonic):
            try:
                return listing.as_float(read(value, 4), mnemonic)
            except Exception:
                return None
        return at
    ours, symbol = seen['ours'], seen['symbol']
    code, masked = ours.code(symbol)
    start = ours.linkmap.extent(symbol)[0]
    linkmap = importlib.import_module('linkmap')
    by_va = sorted(ours.linkmap.symbols, key=lambda s: s.va)
    starts = [s.va for s in by_va]
    address_of = {v: k for k, v in marked.items()}

    def our_name(value):
        i = bisect.bisect_right(starts, value) - 1
        if i < 0:
            return 'unresolved', False
        s = by_va[i]
        plain = linkmap.plain_name(s.name) or s.name
        rest = value - s.va
        m = re.match(r'g_([0-9a-f]{5,6})$', plain)
        if m:
            return 'g_%x' % (int(m[1], 16) + rest), False
        if plain in address_of and not rest:
            return plain, True
        return plain + ('+%#x' % rest if rest else ''), False

    mine = listing.rows(code, start, our_name, listing.fields(code, masked), constant(ours.image.read))
    numbers = listing.numbers(mine)                       # retail does not say what is an address: a number of ours is none there either
    theirs = listing.rows(retail.read(va, size), va, name, lambda v, _: lowest <= v < highest and v not in numbers, constant(retail.read))
    match = entry['first_difference'] is None
    dist, sem = (0, 0) if match else listing.measure(mine, theirs)
    pack = lambda rs: [[r.offset, r.text, r.exact, r.loose] for r in rs]
    result.update(ok=True, match=match, lock=0 if match else entry['score'], dist=dist, sem=sem, size=entry['ours'],
                  retail_size=size, first_difference=entry['first_difference'], instructions=len(mine),
                  retail_instructions=len(theirs), caveats=entry.get('caveats', []), ours=pack(mine), retail=pack(theirs),
                  seconds=round(time.time() - started, 1))
    return result


def string_note(retail, va):
    """The text at an address, if there is one: a pushed string shows as itself."""
    try:
        raw = bytes(retail.read(va, 60))
    except Exception:
        return ''
    text = raw.split(b'\0')[0]
    return '    ; "%s"' % text.decode('latin1') if 3 <= len(text) < 60 and all(32 <= c < 127 for c in text) else ''


def asm(spec, va):
    """The retail listing of a function, by the same names as the judge's."""
    tree = spec['tree']
    build = upstream.load(tree, spec['toolchain'])
    check = importlib.import_module('check')
    xbe = importlib.import_module('xbe')
    retail = xbe.Xbe(xbe.retail_xbe_path())
    rows = check.read_rows(tree + '/config/functions.csv')
    if va not in rows:
        return None
    name, marked = names(check, build, tree)
    size = int(rows[va]['size'])
    lowest, highest = retail.base, max(s.va + s.vsize for s in retail.sections)

    def constant(value, mnemonic):
        try:
            return listing.as_float(retail.read(value, 4), mnemonic)
        except Exception:
            return None
    address = lambda v, _: lowest <= v < highest
    if spec.get('plain_numbers'):                     # a value that points into the middle of a function is a number
        starts = sorted(rows)
        ends = [s + int(rows[s]['size']) for s in starts]

        def address(v, _):
            k = bisect.bisect_right(starts, v) - 1
            return lowest <= v < highest and not (k >= 0 and starts[k] < v < ends[k])
    out = listing.rows(retail.read(va, size), va, name, address, constant)
    if spec.get('plain_numbers'):
        for r in out:
            m = re.search(r'\bg_([0-9a-f]{5,6})$', r.text)
            if m:
                r.text += string_note(retail, int(m[1], 16))
    calls = [name(int(c, 16))[0] for c in (rows[va].get('calls') or '').split()]
    return dict(head='; %s  0x%x  %d bytes  %s\n; calls: %s' % (name(va)[0], va, size, rows[va].get('source') or '', ', '.join(calls) or 'nothing'),
                rows=[[r.offset, r.text] for r in out])


def main(argv):
    if argv[0] == '--asm':
        result = asm(json.load(open(argv[1])), int(argv[2], 16))
        if result:
            json.dump(result, open(argv[3], 'w'))
        return 0
    spec = json.load(open(argv[0]))
    result = run(spec, int(argv[1], 16), int(argv[3]) if len(argv) > 3 else 2, int(argv[4]) if len(argv) > 4 else 0)
    json.dump(result, open(argv[2], 'w'))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
