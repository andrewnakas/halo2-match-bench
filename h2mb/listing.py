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


def tables_from(code, va, md):
    """Where the function's jump tables begin (they stand behind its code), or its end. A switch jumps through
    [reg*4 + table]; the byte table that some switches read first lies behind that."""
    end, first = va + len(code), va + len(code)
    for ins in md.disasm(code, va):
        if ins.address >= first:
            break
        if '[' in ins.op_str and (ins.mnemonic == 'jmp' or ins.mnemonic in ('movzx', 'mov') and 'byte ptr' in ins.op_str):
            for m in re.finditer(r'0x[0-9a-f]+', ins.op_str):
                if ins.address < int(m[0], 16) < end:
                    first = min(first, int(m[0], 16))
    return first - va


def rows(code, va, name_of, is_address, float_at=None):
    """The function's instructions. name_of(address) names a function or a global, is_address(value, offset) tells an address
    from a number. Two rows are the same when only the names of data differ: retail has no names, and a constant or a string is
    called by its address there. A call to another function of the project is a difference."""
    from capstone import CS_ARCH_X86, CS_MODE_32, Cs
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    md.skipdata = True
    out, end = [], va + len(code)
    tables = tables_from(code, va, md)
    for ins in md.disasm(code[:tables], va):
        off, ops = ins.address - va, ins.op_str
        note, tokens = '', []

        def rename(m):
            nonlocal note
            value = int(m[0], 16)
            if va <= value < end:
                tokens.append(('+%#x' % (value - va), 'L'))
                return '+%#x' % (value - va)
            if ins.mnemonic in ('call', 'jmp') and '[' not in ops or is_address(value, off):
                if float_at and '[' in ops:
                    note = float_at(value, ins.mnemonic) or note
                name, own = name_of(value)
                tokens.append((name, name if own else 'G'))
                return name
            return m[0]
        named = re.sub(r'0x[0-9a-f]+', rename, ops)
        jump = ins.mnemonic.startswith('j') and named.startswith('+')
        masked = 'L' if jump else named
        for name, token in tokens:
            masked = masked.replace(name, token, 1)
        loose = REGISTERS.sub('R', masked)
        loose = re.sub(r'\[R( [+-] (0x)?[0-9a-f]+)?\]', '[R]', loose) if re.search(r'\be[sb]p\b', masked) else loose
        text = ('%s %s' % (ins.mnemonic, named)).strip() + ('    ; ' + note if note else '')
        out.append(Row(off, text, (ins.mnemonic + ' ' + masked).strip(), (ins.mnemonic + ' ' + loose).strip()))
    while tables < len(code):
        entry = int.from_bytes(code[tables:tables + 4], 'little')
        if len(code) - tables >= 4 and va <= entry < end:
            out.append(Row(tables, 'dd +%#x' % (entry - va), 'dd L', 'dd L'))
            tables += 4
        else:
            out.append(Row(tables, 'db %#x' % code[tables], 'db %#x' % code[tables], 'db %#x' % code[tables]))
            tables += 1
    return out


def fields(code, relocated):
    """Tells the addresses in a linked function from its numbers: an address is a value whose four bytes the linker wrote."""
    def is_address(value, off):
        return any(k in relocated and int.from_bytes(code[k:k + 4], 'little') == value for k in range(off, off + 11))
    return is_address


def numbers(rows):
    """The plain numbers of a listing, whatever stands beside them."""
    return {int(x, 16) for r in rows for x in re.findall(r'(?<![\w+])0x[0-9a-f]+\b', r.exact)} | {
        int(x, 16) for r in rows for x in re.findall(r'\[[^]]*?[+] (0x[0-9a-f]+)', r.exact)}


def measure(ours, retail):
    """dist: rows that differ once the two listings are aligned. sem: operations that one side has and the other lacks,
    whatever registers and stack slots they use. Both are 0 for the same instructions."""
    m = SequenceMatcher(None, [r.exact for r in ours], [r.exact for r in retail], autojunk=False)
    dist = sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in m.get_opcodes() if tag != 'equal')
    a, b = Counter(r.loose for r in ours), Counter(r.loose for r in retail)
    return dist, max(sum((a - b).values()), sum((b - a).values()))


def _other_global(a, b):
    """Both sides name a global by its address, and not the same one: the code is equal, the source is not."""
    x, y = re.findall(r'\bg_[0-9a-f]+(?:\+0x[0-9a-f]+)?\b', a), re.findall(r'\bg_[0-9a-f]+(?:\+0x[0-9a-f]+)?\b', b)
    return bool(x and y and x != y)


def side_by_side(ours, retail, context=3, width=58, limit=400):
    """The aligned listings, retail on the left. '!' marks a row that differs, '~' one that differs only in registers or
    stack slots, '?' one that reads another global. Runs of equal rows are cut to `context` rows."""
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
            other = [k for k in range(n) if _other_global(retail[j1 + k].text, ours[i1 + k].text)]
            last = -1
            for k in sorted({k for k in keep if k is not None} | set(other)):
                if k > last + 1:
                    lines.append('  ... %d equal rows' % (k - last - 1))
                line('?' if k in other else ' ', retail[j1 + k], ours[i1 + k])
                last = k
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
