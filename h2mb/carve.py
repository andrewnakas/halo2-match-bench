"""Cuts one function out of a finished source file, so that it becomes a task.

chunks() splits a C++ file into its top-level pieces. carve() removes the
marked function, the notes above it, and every file-local helper, type, macro
or declaration that only it used and that did not exist yet when its endgame
began (the `before` text). What is left still compiles, and says nothing about
the solution. scrub() blanks comments elsewhere that name the function's
address. Line counts of other files never change."""
import re
from dataclasses import dataclass, field

IDENT = r'[A-Za-z_]\w*'


@dataclass
class Chunk:
    start: int
    end: int
    kind: str                      # function, type, macro, declaration, comment, preprocessor, other
    names: list = field(default_factory=list)
    text: str = ''
    marker: int = None             # the @retail address above a function


def skip_literal(text, i):
    """The end of the comment, string or character literal at i, or i."""
    if text.startswith('//', i):
        j = text.find('\n', i)
        return len(text) if j < 0 else j
    if text.startswith('/*', i):
        j = text.find('*/', i + 2)
        return len(text) if j < 0 else j + 2
    if text[i] in '"\'':
        q, j = text[i], i + 1
        while j < len(text) and text[j] != q:
            j += 2 if text[j] == '\\' else 1
        return min(len(text), j + 1)
    return i


def skip_other_branch(text, i):
    """At an #else or #elif: the start of its #endif line (braces of both branches must not be counted twice), or i."""
    if text[i] != '#' or text[text.rfind('\n', 0, i) + 1:i].strip() or not re.match(r'#\s*(else|elif)\b', text[i:i + 40]):
        return i
    depth = 0
    for m in re.compile(r'^[ \t]*#[ \t]*(if|ifdef|ifndef|endif)\b', re.M).finditer(text, text.find('\n', i)):
        if m[1] != 'endif':
            depth += 1
        elif depth == 0:
            return m.end()
        else:
            depth -= 1
    return i


def match(text, i, opening='{', closing='}'):
    depth = 0
    while i < len(text):
        j = skip_literal(text, i)
        j = skip_other_branch(text, i) if j == i else j
        if j != i:
            i = j
            continue
        if text[i] == opening:
            depth += 1
        elif text[i] == closing:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError('unbalanced %s%s' % (opening, closing))


def strip_comments(text):
    out, i = [], 0
    while i < len(text):
        j = skip_literal(text, i)
        if j != i:
            out.append(' ' if text[i] == '/' else text[i:j])
            i = j
        else:
            out.append(text[i])
            i += 1
    return ''.join(out)


def _function_head(head):
    h = strip_comments(head).strip()
    if '(' not in h or re.match(r'(namespace|extern\s+"C")\b', h):
        return False
    if re.match(r'(typedef|enum)\b', h) or re.search(r'=\s*$', h):
        return False
    return bool(re.search(r'\)\s*(const)?\s*(throw\s*\(\s*\))?\s*(:[^{}]*)?$', h))


def _names(kind, text):
    t = strip_comments(text)
    if kind == 'macro':
        m = re.match(r'\s*#\s*define\s+(%s)' % IDENT, t)
        return [m[1]] if m else []
    if kind == 'function':
        head = t.split('{', 1)[0]
        m = re.search(r'(~?%s)\s*\(' % IDENT, re.sub(r'__declspec\s*\([^()]*\)', '', head))
        return [m[1]] if m else []
    if kind == 'type':
        out = re.findall(r'^\s*(?:typedef\s+)?(?:struct|class|union|enum)\s+(?:__declspec\s*\([^()]*\)\s*)?(%s)' % IDENT, t)
        tail = t[t.rfind('}') + 1:] if '}' in t else ''
        out += re.findall(IDENT, tail)
        if t.lstrip().startswith('typedef') and '{' not in t:
            m = re.search(r'\(\s*(?:%s\s+)?\*\s*(%s)\s*\)\s*\(' % (IDENT, IDENT), t) or re.search(r'(%s)\s*(?:\[[^\]]*\]\s*)*;\s*$' % IDENT, t)
            out += [m[1]] if m else []
        return out
    if kind == 'declaration':
        body = t.split('=', 1)[0]
        m = re.search(r'(%s)\s*\(' % IDENT, body)
        if m and not re.search(r'\(\s*\*', body):
            return [m[1]]
        return re.findall(r'(%s)\s*(?:\[[^\]]*\]\s*)*(?=[,;]|$)' % IDENT, body.rstrip().rstrip(';').rstrip() + ';')
    return []


def chunks(text):
    """The file's top-level pieces in order. They do not overlap; what lies
    between them is white space."""
    out, i, n = [], 0, len(text)
    while i < n:
        if text[i].isspace():
            i += 1
            continue
        start = i
        if text.startswith('//', i) or text.startswith('/*', i):
            i = skip_literal(text, i)
            out.append(Chunk(start, i, 'comment', text=text[start:i]))
            continue
        if text[i] == '#':
            while True:
                j = text.find('\n', i)
                j = n if j < 0 else j
                if text[i:j].rstrip().endswith('\\') and j < n:
                    i = j + 1
                    continue
                i = j
                break
            piece = text[start:i]
            kind = 'macro' if re.match(r'#\s*define\b', piece) else 'preprocessor'
            out.append(Chunk(start, i, kind, _names(kind, piece), piece))
            continue
        kind = None
        while i < n:
            j = skip_literal(text, i)
            if j != i:
                i = j
                continue
            c = text[i]
            if c == '(':
                i = match(text, i, '(', ')') + 1
                continue
            if c == '{':
                head = text[start:i]
                end = match(text, i)
                if _function_head(head):
                    i, kind = end + 1, 'function'
                    break
                if re.match(r'\s*(namespace|extern\s+"C")', strip_comments(head)):
                    i, kind = end + 1, 'other'
                    break
                i = end + 1
                kind = 'type' if re.match(r'\s*(typedef\s+)?(struct|class|union|enum)\b', strip_comments(head)) else 'declaration'
                continue
            if c == ';':
                i += 1
                if kind is None:
                    kind = 'type' if re.match(r'\s*(typedef\b|(struct|class|union|enum)\s+%s\s*;)' % IDENT, strip_comments(text[start:i])) else 'declaration'
                break
            i += 1
        piece = text[start:i]
        out.append(Chunk(start, i, kind or 'other', _names(kind or 'other', piece), piece))
    mark = None
    for c in out:
        if c.kind == 'comment':
            m = re.match(r'//\s*@retail\s+0x([0-9a-fA-F]+)', c.text)
            mark = int(m[1], 16) if m else mark
        else:
            if c.kind == 'function' and mark is not None:
                c.marker = mark
            mark = None
    return out


def signature(function_text):
    head = function_text[:function_text.index('{')].rstrip()
    depth, cut = 0, len(head)
    for i, ch in enumerate(head):          # a constructor's initialiser list is not part of the signature
        depth += ch == '('
        depth -= ch == ')'
        if ch == ':' and depth == 0 and head[i - 1] != ':' and head[i + 1:i + 2] != ':':
            cut = i
            break
    return head[:cut].rstrip()


def _norm(text):
    return re.sub(r'\s+', '', strip_comments(text))


def _assert_only(text):
    """A compile-time check (typedef char x[c ? 1 : -1], C_ASSERT): it uses types, but nothing uses it."""
    t = strip_comments(text)
    return bool(re.match(r'\s*typedef\s+char\s+%s\s*\[.*\?.*-\s*1\s*\]\s*;\s*$' % IDENT, t, re.S) or re.match(r'\s*C_ASSERT\s*\(', t))


def _directive(text):
    return re.match(r'//\s*@(?!retail)', text) is not None


@dataclass
class Carved:
    text: str                      # the file without the function, with the task's place marked
    target: str                    # the removed function (the solution): never shown to a model
    signature: str
    orphans: list                  # texts of the removed helpers
    marker_line: str               # '// @retail 0x..', with 'standard' where the solution has it

    def solution(self):
        """The task file solved with the known solution."""
        return fill(self.text, int(re.search(r'0x([0-9a-f]+)', self.marker_line, re.I)[1], 16),
                    '\n\n'.join([*self.orphans, self.marker_line + '\n' + self.target]))


def placeholder(va, sig, forward=()):
    member = '::' in sig.split('(')[0]
    lines = ['/* TASK 0x%x: write this function here. Start with its marker line (see the task text), then its definition.' % va,
             '   Its signature, as the rest of the program declares it:', '     ' + re.sub(r'\s+', ' ', sig) + ' */']
    lines += forward
    if not member:
        lines.append(re.sub(r'\b(static|PRIVATE|inline|__inline|__forceinline)\s+', '', re.sub(r'\s+', ' ', sig)) + ';')
    return '\n'.join(lines)


def carve(text, va, before=''):
    cs = chunks(text)
    k = next((i for i, c in enumerate(cs) if c.marker == va), None)
    if k is None:
        raise KeyError('no function marked 0x%x' % va)
    target = cs[k]
    gone = {k}
    j = k - 1
    while j >= 0 and cs[j].kind == 'comment' and not _directive(cs[j].text):
        gone.add(j)
        j -= 1
    known = {_norm(c.text) for c in chunks(before)} if before else set()
    sig = signature(target.text)
    changed = True
    while changed:
        changed = False
        removed = '\n'.join(strip_comments(cs[i].text) for i in gone if cs[i].kind != 'comment')
        used = set(re.findall(IDENT, removed))
        for i, c in enumerate(cs):
            if i in gone or c.marker is not None or c.kind not in ('function', 'type', 'macro', 'declaration') or not c.names:
                continue
            if c.kind == 'function' and not re.search(r'\b(static|inline|__inline|__forceinline|PRIVATE)\b', c.text.split('{', 1)[0]):
                continue
            if not any(x in used for x in c.names) or _norm(c.text) in known:
                continue
            if c.kind == 'type' and any(re.search(r'\b%s\b(?!\s*(?:const\s*)?[*&])' % re.escape(x), sig) for x in c.names):
                continue                       # the signature passes it by value
            rest = [(q, strip_comments(o.text)) for q, o in enumerate(cs) if q not in gone and q != i and o.kind != 'comment']
            users = [q for q, t in rest if any(re.search(r'\b%s\b' % re.escape(x), t) for x in c.names)]
            if not all(_assert_only(cs[q].text) for q in users):
                continue
            gone.update(users)
            gone.add(i)
            q = i - 1
            while q >= 0 and q not in gone and cs[q].kind == 'comment' and not _directive(cs[q].text) \
                    and text[cs[q].end:cs[q + 1].start].count('\n') <= 1:
                gone.add(q)
                q -= 1
            changed = True
    forward = []
    for i in sorted(gone):
        m = re.match(r'\s*(?:typedef\s+)?(struct|class|union)\b', strip_comments(cs[i].text)) if cs[i].kind == 'type' else None
        forward += ['%s %s;' % (m[1], x) for x in dict.fromkeys(cs[i].names) if m and re.search(r'\b%s\b' % re.escape(x), sig)]
    out, pos = [], 0
    first = min(i for i in gone if i >= j + 1 and i <= k)
    for i, c in enumerate(cs):
        if i in gone:
            out.append(text[pos:c.start])
            if i == first:
                out.append(placeholder(va, sig, forward))
            pos = c.end
    out.append(text[pos:])
    body = re.sub(r'\n{4,}', '\n\n\n', ''.join(out))
    line = next(cs[i].text for i in range(k - 1, -1, -1) if re.match(r'//\s*@retail\b', cs[i].text))
    return Carved(body, target.text, sig, [cs[i].text for i in sorted(gone) if cs[i].kind not in ('comment',) and i != k], line)


def fill(hole, va, code):
    """The task file with code in the task's place."""
    m = re.search(r'/\* TASK 0x%x:.*?\*/' % va, hole, re.S)
    tail = re.match(r'(?:\n(?:struct|class|union) \w+;)*(?:\n[^\n]*\);)?', hole[m.end():])      # the declarations under it
    end = m.end() + (tail.end() if '::' not in m[0].split('declares it:')[1].split('(')[0] else 0)
    return hole[:m.start()] + code + hole[end:]


def without_notes(text, va):
    """The file with the marked function's comments, in it and above it, blanked: they record what was tried. Line counts stay."""
    cs = chunks(text)
    k = next((i for i, c in enumerate(cs) if c.marker == va), None)
    if k is None:
        raise KeyError('no function marked 0x%x' % va)
    j = k - 1
    cuts = [(cs[k].start, cs[k].end)]
    while j >= 0 and cs[j].kind == 'comment':
        if not re.match(r'//\s*@', cs[j].text):
            cuts.append((cs[j].start, cs[j].end))
        j -= 1
    for a, b in cuts:                                  # from the end to the front
        text = text[:a] + _blank(text[a:b]) + text[b:]
    return text


def _blank(text):
    out, i = [], 0
    while i < len(text):
        j = skip_literal(text, i)
        if j != i:
            out.append('\n' * text[i:j].count('\n') if text[i] == '/' else text[i:j])
            i = j
        else:
            out.append(text[i])
            i += 1
    return ''.join(out)


def comments(text):
    """The comments of a file as runs: a /* */ comment is one, // lines with nothing but space between them are one together. Marker lines
    (// @...) and the task's own comment are in none and end a run."""
    runs, i, open_run = [], 0, False
    while i < len(text):
        j = skip_literal(text, i)
        if j == i:
            open_run = open_run and text[i].isspace()
            i += 1
            continue
        piece = text[i:j]
        if not piece.startswith('/') or re.match(r'//\s*@|/\* TASK 0x', piece):
            open_run = False
        elif piece.startswith('/*'):
            runs.append([(i, j)])
            open_run = False
        elif open_run:
            runs[-1].append((i, j))
        else:
            runs.append([(i, j)])
            open_run = True
        i = j
    return runs


def blanked(text, runs):
    out, at = [], 0
    for a, z in sorted(x for r in runs for x in r):
        out += [text[at:a], '//' if text.startswith('//', a) else '/*' + '\n' * text.count('\n', a, z) + '*/']
        at = z
    return ''.join(out) + text[at:]


NOTE = re.compile(r'\b(scores?|MATCH(ED)?|match(es|ed)?|held|lane|retail|tried|unchanged|lead|spelling|r\d{2,3}|[A-Z]{1,2}\d{3})\b|\d+ -> \d+|\(was \d+', re.I)


def scrub(text, va):
    """Blanks what is known about the function: every comment that names its address, and with a // line all the // lines around it; and
    between the function before it and itself every working note, whether it names the address or not. Keeps the line count."""
    address = re.compile(r'(?:0x0*|\b0{0,3})%x\b' % va, re.I)
    anywhere = re.compile(r'(?<![0-9a-f])0{0,3}%x(?![0-9a-f])' % va, re.I)       # also function_...
    place = re.search(r'^(?://\s*@retail 0x0*|/\* TASK 0x)%x\b' % va, text, re.M | re.I)
    if not place and not anywhere.search(text):
        return text
    runs, out = comments(text), []
    since = max([m.start() for m in re.finditer(r'^//\s*@retail\b', text[:place.start()], re.M)] or [0]) if place else 0
    for r in runs:
        whole = '\n'.join(text[a:z] for a, z in r)
        lines = whole.startswith('//')
        if (anywhere if lines else address).search(whole) or place and since < r[0][0] < place.start() and NOTE.search(whole):
            out.append(r)
    return blanked(text, out)
