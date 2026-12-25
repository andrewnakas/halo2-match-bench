"""What the shape of retail's code says about the shape of the source. Every figure was counted over the matched functions of this program (40 to 1,500 bytes; for
loops, those with one loop): what the compiler makes of an ending, a loop, a switch or a flag is not what it looks like."""
import re

from . import layout

JUMP = re.compile(r'(j\w+) \+(?:0x)?([0-9a-f]+)$')
EPILOGUE = re.compile(r'(pop|ret|add esp|mov esp|leave|lea esp|mov eax, dword ptr \[R\]$)')


def notes(rows, signature, fields=None):
    """The lines for the starter kit. fields: {offset of a row: 'type.field'}."""
    text = [r.text.split('    ;')[0] for r in rows]
    out = []
    out += _ends(rows, text, signature)
    out += _loops(rows, text)
    out += _choices(rows, text)
    out += _flags(rows, text, fields or {})
    return out


def _ends(rows, text, signature):
    ends = [k for k, t in enumerate(text) if t.startswith('ret')]
    if len(ends) < 2:
        return []
    void = bool(re.search(r'\bvoid\s+(?:__\w+\s+)?[\w:]+\s*\(', signature or ''))

    def before(k):
        out = []
        while k > 0 and len(out) < 12 and not text[k - 1].startswith(('ret', 'jmp')):
            k -= 1
            out.append(k)
        return out
    same = None
    for i, a in enumerate(ends):
        for b in ends[:i]:
            n, x, y = 0, before(a), before(b)
            while n < min(len(x), len(y)) and rows[x[n]].loose == rows[y[n]].loose:
                n += 1
            work = [k for k in x[:n] if not EPILOGUE.match(rows[k].loose)]
            if work and (same is None or len(work) > same[0]):
                same = len(work), rows[min(y[:n])].offset, rows[min(x[:n])].offset
    line = 'It has %d `ret`, but that says nothing about returns in the source: the compiler copies a common end to every exit. ' % len(ends)
    if void:
        line += 'Of 819 matched void functions like it, 81 % have no `return` at all: nested if / else (or one condition with &&), and what all ways share once at the end.'
    else:
        line += 'Of 2,011 matched functions like it that return a value, 75 % have one single `return`, 92 % of those of a result variable that the branches set.'
    if same:
        line += ' Here the code from +%#x and from +%#x is the same: write it once.' % same[1:]
    return [line]


def _loops(rows, text):
    at, out, seen = {r.offset: k for k, r in enumerate(rows)}, {}, set()
    for k, t in enumerate(text):
        m = JUMP.match(t)
        if not m or int(m[2], 16) > rows[k].offset or int(m[2], 16) in seen or int(m[2], 16) not in at:
            continue
        top = int(m[2], 16)
        seen.add(top)
        where = '+%#x..+%#x' % (top, rows[k].offset)
        if m[1] == 'jmp':
            out.setdefault('it jumps back without a test: 76 % of such loops are a `while` in the source.', []).append(where)
            continue
        first = at[top]
        guard = any(j and int(j[2], 16) > rows[k].offset for j in (JUMP.match(x) for x in text[max(0, first - 4):first]))
        line = ('test at the end and once before it: `for` 57 %, `while` 38 %, `do` 5 %.' if guard else
                        'test only at the end: still a `for` in 70 % of cases (the first test is known to be true), `do` 15 %, `while` 14 %.')
        if re.search(r'\b(dec \w+|sub \w+, 1)\b', ' '.join(text[max(0, k - 3):k])):
            line += ' It counts down to its test; two of three such loops count UP in the source, and the compiler turned them round.'
        out.setdefault(line, []).append(where)
    return ['Loop %s: %s' % (', '.join(w[:6]), t) for t, w in out.items()]


def _choices(rows, text):
    out = []
    if any(re.match(r'jmp dword ptr \[\w+\*4', t) for t in text):
        out.append('Jump table: a `switch` (94 %).')
    chain = [k for k in range(len(text) - 1) if re.match(r'(dec|sub) \w+(, \w+)?$', text[k]) and text[k + 1].startswith('je ')]
    if len(chain) >= 2:
        out.append('+%#x: a chain of sub/dec and je is a `switch` (92 %%).' % rows[chain[0]].offset)
    pair = next((k for k in range(len(text) - 3) if text[k].startswith('cmp') and text[k + 1].startswith('je ') and text[k + 2].startswith('cmp') and text[k + 3].startswith('je ')), None)
    if pair is not None:
        out.append('+%#x: cmp je cmp je is mostly an `if` with || or an else-if chain (86 %%), not a `switch`.' % rows[pair].offset)
    neg = next((k for k in range(len(text) - 1) if text[k].startswith('neg') and any(x.startswith('sbb') for x in text[k + 1:k + 3])), None)
    if neg is not None:
        out.append('+%#x: neg, sbb is `x ? a : b` or `x ? p : 0` without a jump.' % rows[neg].offset)
    twice = next((k for k in range(len(text) - 2) if re.match(r'xor \w+, \w+$', text[k]) and re.match(r'and \w+, ', text[k + 1]) and text[k + 2].startswith('xor')), None)
    if twice is not None:
        out.append('+%#x: xor, and, xor puts a computed value into a bit field: `record->field = value;`.' % rows[twice].offset)
    return out


def _flags(rows, text, fields):
    """Which bits an and/or/test with memory means, counted from the start of the field."""
    out = {}
    for r, t in zip(rows, text):
        m = re.match(r'(and|or|test) (byte|word|dword) ptr \[[^\]]*?(?:\+ (0x[0-9a-f]+|\d+))?\], (0x[0-9a-f]+|-?\d+)$', t)
        if not m or re.search(r'\be[sb]p\b', t):
            continue
        size = layout.BASIC[m[2]]
        value = int(m[4], 0) & (1 << 8 * size) - 1
        if m[1] == 'and':
            value ^= (1 << 8 * size) - 1
        name = fields.get(r.offset, '')
        shift = re.search(r'\+(0x[0-9a-f]+)$', name)
        first = 8 * int(shift[1], 16) if shift else 0
        bits = [first + b for b in range(8 * size) if value >> b & 1]
        if not bits or len(bits) > 4:
            continue
        what = '%s bit%s %s of %s' % (dict([('and', 'clears'), ('or', 'sets'), ('test', 'tests')])[m[1]], 's' if len(bits) > 1 else '', ' and '.join(map(str, bits)),
                                      name[:shift.start()] if shift else name or 'the %s at +%s' % (m[2], m[3] or 0))
        out.setdefault(what, []).append(r.offset)
    return ['%s: %s%s' % (', '.join('+%#x' % o for o in at[:5]), what, '' if 'tests' in what or ' and ' not in what else ' (one statement for each bit gives this too)')
            for what, at in list(out.items())[:6]]
