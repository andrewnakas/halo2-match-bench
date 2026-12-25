"""Where the fields of the program's own structures are, read from their text without a compiler. Good enough for a hint: a type that cannot be worked
out has no layout. A field whose name tells its offset (unknown3aa) corrects the reckoning."""
import re

from . import carve

BASIC = dict(bool=1, char=1, byte=1, __int8=1, short=2, word=2, wchar_t=2, __int16=2, long=4, dword=4, int=4, real=4, float=4, unsigned=4, signed=4, __int32=4, tag=4,
             string_id=4, HANDLE=4, DWORD=4, BOOL=4, LONG=4, ULONG=4, UINT=4, WORD=2, BYTE=1, double=8, __int64=8)
WIDE = dict(__m128=(16, 16), hkVector4=(16, 16), hkRotation=(48, 16), hkTransform=(64, 16), XUID=(8, 4), XNKID=(8, 1), XNKEY=(16, 1), FILETIME=(8, 4), t_player_key=(12, 4))
NOISE = re.compile(r'\b(const|volatile|mutable|struct|class|enum|public|private|protected|PRIVATE|static|inline|__forceinline)\b')
TOLD = re.compile(r'^(?:unknown|unk|pad|field|flags|value|entry|unused|reserved)_?([0-9a-f]{2,4})$')


class Unknown(Exception):
    pass


class Layouts:
    """types: {name: (file, text)}, the file's own first. numbers: {macro or enumerator: text}."""
    def __init__(self, types, typedefs=None):
        self.types, self.typedefs, self.done, self.busy = types, typedefs or {}, {}, set()

    def of(self, name):
        """(size, alignment, [(offset, size of one, count, field, its declaration)]) or None."""
        if name in self.done:
            return self.done[name]
        if name in self.busy or name not in self.types:
            return None
        self.busy.add(name)
        text = self.types[name][1]
        try:
            r = self._record(text)
        except (Unknown, ValueError, RecursionError, IndexError):
            r = None
        self.busy.discard(name)
        self.done[name] = r
        return r

    def _size(self, t):
        words = [w for w in t.split() if w]
        if not words:
            raise Unknown(t)
        if words[-1] in BASIC:
            if words[-1] == 'int' and 'short' in words:
                return 2, 2
            n = BASIC[words[-1]]
            return n, n
        name = words[-1]
        if name in self.typedefs and self.typedefs[name] != t:
            d = self.typedefs[name]
            return (4, 4) if '*' in d else self._size(NOISE.sub(' ', d))
        r = self.of(name)
        if r:
            return r[0], r[1]
        if name in WIDE:
            return WIDE[name]
        if name.startswith(('e_', 'enum_')):
            return 4, 4
        raise Unknown(t)

    def _number(self, text):
        text = re.sub(r'sizeof\s*\(\s*([^()]+?)\s*\)', lambda m: '4' if '*' in m[1] else str(self._size(NOISE.sub(' ', m[1]))[0]), text)
        text = re.sub(r'\b(0x[0-9a-fA-F]+|\d+)[uUlL]+\b', r'\1', text)
        if not re.fullmatch(r'[\s0-9a-fA-Fx+\-*/()<>]+', text):
            raise Unknown(text)
        n = eval(text.replace('/', '//'), {'__builtins__': {}})                   # digits and operators only: see the line above
        return int(n)

    def _record(self, text):
        body = _plain(text)
        head = body[:body.index('{')]
        whole = body[body.index('{') + 1:carve.match(body, body.index('{'))]
        union = bool(re.match(r'\s*union\b', head))
        fields, at, align, top = [], 0, 1, 0
        base = re.search(r':\s*(?:public|private|protected)?\s*(\w+)\s*$', head)
        if base:
            size, align = self._size(base[1])
            inner = self.of(base[1])
            fields += inner[2] if inner else []
            at = top = size
        elif re.search(r'\bvirtual\b', _outer(whole)):
            at = top = align = 4
        fixed = re.search(r'__declspec\s*\(\s*align\s*\((\d+)\)', head)
        bits = 0                                                      # bits used of the unit that ends at `at`
        unit = 0
        for d in _declarations(whole):
            for kind, size, one, count, name, shown, inner in self._fields(d):
                if kind == 'bits':
                    if count and bits and unit == size and bits + count <= 8 * size and not union:
                        start = at - size
                        bits += count
                    else:
                        start = 0 if union else -(-at // size) * size
                        bits, unit = count, size
                        if not union:
                            at = start + size
                        align = max(align, size)
                    if name:
                        fields.append((start, size, 1, name, shown))
                    top = max(top, start + size)
                    continue
                bits = 0
                start = 0 if union else -(-at // one) * one
                told = TOLD.match(name or '')
                if told and not union and fields and abs(int(told[1], 16) - start) <= 0x40 and int(told[1], 16) >= at - 3 and int(told[1], 16) % one == 0:
                    start = int(told[1], 16)
                for o, s, c, n, t in inner or ():
                    fields.append((start + o, s, c, (name + '.' if name else '') + n, t))
                if name and not (inner and not name):
                    fields.append((start, size, count, name, shown))
                align = max(align, one)
                at = start + size * count
                top = max(top, at)
        if fixed:
            align = max(align, int(fixed[1]))
        return -(-top // align) * align, align, sorted(fields, key=lambda f: f[0])

    def _fields(self, d):
        """[(kind, size, alignment, count, name, text, inner fields)] of one declaration. For bits, count is their number."""
        shown = ' '.join(d.split())
        m = re.match(r'\s*(union|struct)\b[^{;(]*\{', d)
        if m:
            end = carve.match(d, d.index('{'))
            size, align, inner = self._record(d[:end + 1])
            rest = d[end + 1:].strip()
            if not rest:
                return [('one', size, align, 1, '', shown, inner)]
            n = re.fullmatch(r'(\*?)\s*(\w+)\s*(?:\[([^\]]*)\])?', rest)
            if not n:
                raise Unknown(rest)
            return [('one', 4 if n[1] else size, 4 if n[1] else align, self._number(n[3]) if n[3] else 1, n[2], shown[:120], inner if not n[1] else None)]
        if re.match(r'\s*(enum|typedef|friend|using|static|template)\b', d) or not shown or shown.startswith('#'):
            return []
        d = NOISE.sub(' ', re.sub(r'__declspec\s*\([^()]*(\([^()]*\))?\s*\)', ' ', d))
        p = re.match(r'[^()]*\(\s*(?:__\w+\s*)?(?:\w+::)?\*\s*(\w+)\s*(?:\[([^\]]*)\])?\s*\)\s*\(', d)
        if p:
            return [('one', 4, 4, self._number(p[2]) if p[2] else 1, p[1], shown, None)]
        if '(' in re.sub(r'\[[^\]]*\]', '', d):                                   # a method
            return []
        b = re.fullmatch(r'\s*(\w[\w\s]*?)\s*:\s*(\w+)\s*', d)
        if b:
            words = b[1].split()
            t, name = (b[1], '') if words[-1] in BASIC or len(words) == 1 else (' '.join(words[:-1]), words[-1])
            size, _ = self._size(t)
            return [('bits', size, size, self._number(b[2]), name, shown, None)]
        first, *more = _split(d)
        m = re.fullmatch(r'\s*([\w\s:<>,]+?)((?:\s*[*&]\s*)*)\b(\w+)\s*((?:\[[^\]]*\]\s*)*)', first)
        if not m:
            raise Unknown(d)
        rest = [re.fullmatch(r'\s*((?:[*&]\s*)*)(\w+)\s*((?:\[[^\]]*\]\s*)*)', x) for x in more]
        if None in rest:
            raise Unknown(d)
        out = []
        for stars, name, dims in [(m[2], m[3], m[4])] + [x.groups() for x in rest]:
            size, align = (4, 4) if stars.strip() else self._size(m[1])
            count = 1
            for x in re.findall(r'\[([^\]]*)\]', dims):
                count *= self._number(x)
            inner = None
            if not stars.strip() and count == 1:
                r = self.of(m[1].split()[-1])
                inner = r[2] if r and len(r[2]) <= 40 else None
            out.append(('one', size, align, count, name, shown, inner))
        return out


def _plain(text):
    return re.sub(r'//[^\n]*', '', re.sub(r'/\*.*?\*/', ' ', text, flags=re.S))


def _outer(text):
    """The text without what stands in braces."""
    out, depth = [], 0
    for c in text:
        depth += (c == '{') - (c == '}')
        if not depth:
            out.append(c)
    return ''.join(out)


def _split(d):
    out, depth, last = [], 0, 0
    for i, c in enumerate(d):
        depth += (c in '<[(') - (c in '>])')
        if c == ',' and not depth:
            out.append(d[last:i])
            last = i + 1
    return out + [d[last:]]


def _declarations(body):
    """The declarations of a record's body: up to a ';' outside braces, or a method's body."""
    out, start, i, depth = [], 0, 0, 0
    body = re.sub(r'^\s*#.*$', '', body, flags=re.M)
    body = re.sub(r'\b(public|private|protected)\s*:', ' ', body)
    while i < len(body):
        c = body[i]
        if c == '{':
            end = carve.match(body, i)
            if re.match(r'\s*(union|struct|class|enum)\b[^(]*$', body[start:i]):
                i = end
            else:
                start = end + 1                                              # a method with its body: no field
                i = end
        elif c == ';':
            out.append(body[start:i])
            start = i + 1
        i += 1
    return [d for d in out if d.strip()]
