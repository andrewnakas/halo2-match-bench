"""Disassembly with names, and how far two versions of a function are apart."""
import re
import struct
from collections import Counter
from difflib import SequenceMatcher

REGISTERS = re.compile(r'\b(e?[abcd]x|[abcd][lh]|e?[sd]i|e?[sb]p|[xm]mm[0-7]|st\(\d\)|st)\b')
FLOAT32 = re.compile(r'\b(movss|addss|subss|mulss|divss|comiss|ucomiss|sqrtss|minss|maxss|cvtss2si|cvttss2si)\b')


class Row:
    __slots__ = ('offset', 'text', 'exact', 'loose')

    def __init__(self, offset, text, exact, loose):
        self.offset, self.text, self.exact, self.loose = offset, text, exact, loose


def rows(code, va, name_of, is_address, float_at=None):
    """The function's instructions. name_of(address) names a function or a
    global, is_address(value, offset) tells an address from a number."""
    from capstone import CS_ARCH_X86, CS_MODE_32, Cs
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    md.skipdata = True
    out, end = [], va + len(code)
    for ins in md.disasm(code, va):
        off, ops = ins.address - va, ins.op_str
        note = ''

        def rename(m):
            nonlocal note
            value = int(m[0], 16)
            if va <= value < end:
                return '+%#x' % (value - va)
            if ins.mnemonic in ('call', 'jmp') and '[' not in ops or is_address(value, off):
                if float_at and '[' in ops:
                    note = float_at(value, ins.mnemonic) or note
                return name_of(value)
            return m[0]
        named = re.sub(r'0x[0-9a-f]+', rename, ops)
        jump = ins.mnemonic.startswith('j') and named.startswith('+')
        masked = 'L' if jump else named
        loose = REGISTERS.sub('R', masked)
        loose = re.sub(r'\[R( [+-] (0x)?[0-9a-f]+)?\]', '[R]', loose) if re.search(r'\be[sb]p\b', masked) else loose
        text = ('%s %s' % (ins.mnemonic, named)).strip() + ('    ; ' + note if note else '')
        out.append(Row(off, text, (ins.mnemonic + ' ' + masked).strip(), (ins.mnemonic + ' ' + loose).strip()))
    return out


def measure(ours, retail):
    """dist: rows that differ once the two listings are aligned. sem: operations that one side has and the other lacks,
    whatever registers and stack slots they use. Both are 0 for the same instructions."""
    m = SequenceMatcher(None, [r.exact for r in ours], [r.exact for r in retail], autojunk=False)
    dist = sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in m.get_opcodes() if tag != 'equal')
    a, b = Counter(r.loose for r in ours), Counter(r.loose for r in retail)
    return dist, max(sum((a - b).values()), sum((b - a).values()))


def side_by_side(ours, retail, context=3, width=58, limit=400):
    """The aligned listings, retail on the left. '!' marks a row that differs, '~' one that differs only in registers or
    stack slots. Runs of equal rows are cut to `context` rows."""
    m = SequenceMatcher(None, [r.exact for r in ours], [r.exact for r in retail], autojunk=False)
    lines = []

    def line(mark, r, o):
        left = ('+%-5x %s' % (r.offset, r.text))[:width] if r else ''
        right = ('+%-5x %s' % (o.offset, o.text))[:width] if o else ''
        lines.append('%s %-*s | %s' % (mark, width, left, right))
    for tag, i1, i2, j1, j2 in m.get_opcodes():
        if tag == 'equal':
            n = i2 - i1
            keep = range(n) if n <= 2 * context + 1 else [*range(context), None, *range(n - context, n)]
            for k in keep:
                if k is None:
                    lines.append('  ... %d equal rows' % (n - 2 * context))
                else:
                    line(' ', retail[j1 + k], ours[i1 + k])
            continue
        for k in range(max(i2 - i1, j2 - j1)):
            o = ours[i1 + k] if i1 + k < i2 else None
            r = retail[j1 + k] if j1 + k < j2 else None
            line('~' if o and r and o.loose == r.loose else '!', r, o)
    head = '  %-*s | %s' % (width, 'RETAIL', 'YOURS')
    if len(lines) > limit:
        lines = lines[:limit] + ['  ... %d more rows (ask for a range)' % (len(lines) - limit)]
    return '\n'.join([head, *lines])


def as_float(data, mnemonic):
    if FLOAT32.match(mnemonic) or mnemonic in ('fld', 'fmul', 'fadd', 'fsub', 'fsubr', 'fdiv', 'fdivr', 'fcomp', 'fcom'):
        v = struct.unpack('<f', data[:4])[0]
        if v == 0 or 1e-7 < abs(v) < 1e9:
            return '%.9g' % v
    return None
