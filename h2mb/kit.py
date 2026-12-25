"""The starter kit: what a model otherwise collects in its first dozen calls, in one text. The retail listing with the names of the fields that it touches, the
declarations of everything that it calls, the helpers that it probably holds, the used part of each type, and the source of the matched functions that are most
like it. Checked on 100 matched functions, each hidden from its own kit: 83 % of the program's names that their sources use stand in a kit of 12,000 characters."""
import collections
import os
import re

from . import carve, examples, fields, helpers as finder, shapes, workspace

WORD = re.compile(r'\b[A-Za-z_]\w*\b')
MOST = dict(calls=24, types=9, relatives=4, ways=8, also=10)


class Source:
    """The declarations of a workspace by name: types, function heads, macros, inline helpers."""
    def __init__(self, root):
        self.types, self.heads, self.macros, self.helpers = {}, {}, {}, {}
        self.own, self.typedefs, self.globals, self.methods = {}, {}, {}, {}     # own: the types of one file, where two files use one name
        for top in ('include', 'src'):
            for folder, _, names in os.walk(os.path.join(root, top)):
                for n in sorted(names):
                    if n.endswith(('.h', '.cpp')):
                        self._file(os.path.relpath(os.path.join(folder, n), root), workspace.read(os.path.join(folder, n)), n.endswith('.h'))

    def _file(self, rel, text, header):
        plain = text
        for m in re.finditer(r'^(?:struct|class|union|enum)\s+(?:__declspec\([^)]*\)\s*)?(\w+)[^;{]*\{', plain, re.M):
            try:
                end = carve.match(plain, m.end() - 1)
            except ValueError:
                continue
            stop = plain.find(';', end)
            text = plain[m.start():(stop if 0 <= stop < end + 80 else end) + 1]
            self.own.setdefault(rel, {}).setdefault(m[1], (rel, text))
            if m[1] not in self.types or header:
                self.types[m[1]] = rel, text
            for f in re.finditer(r'^[ \t]+((?:[\w*&]+[ \t]+)+[*&]?(\w+)[ \t]*\([^;{}]*\)[ \t]*(?:const)?)[ \t]*[;{]', text, re.M):
                self.methods.setdefault('%s::%s' % (m[1], f[2]), (rel, ' '.join(f[1].split()) + ';'))
        for m in re.finditer(r'^typedef\s+([^;{}()]*?)\s*(\*?)\s*\b(\w+)\s*;', plain, re.M):
            self.typedefs.setdefault(m[3], m[1] + m[2])
        for m in re.finditer(r'^(?:extern\s+|PRIVATE\s+|static\s+)?(?:const\s+|struct\s+)*([A-Za-z_]\w*[^;(){}=\n]*?\bg_([0-9a-f]{5,8})\b[^;={}\n]*)', plain, re.M):
            if not re.match(r'(return|else|goto|case)\b', m[1]):
                self.globals.setdefault('g_' + m[2], {}).setdefault(' '.join(m[1].split()), []).append(rel)
        for m in re.finditer(r'^(?!#|//|/\*|typedef|return|else)[A-Za-z_][\w \t*&:<>,]*?[ *&](\w+)\s*\(([^;{}()]|\([^()]*\))*\)\s*(const)?\s*(;|\{)', plain, re.M):
            name, whole = m[1], m[0]
            if m[4] == '{' and re.search(r'\b(inline|__forceinline)\b', whole):
                try:
                    end = carve.match(plain, m.end() - 1)
                except ValueError:
                    continue
                if end - m.start() < 900:
                    self.helpers.setdefault(name, (rel, plain[m.start():end + 1]))
            head = ' '.join(whole[:-1].split()) + ';'
            if name not in self.heads or header and not self.heads[name][0].endswith('.h'):
                self.heads[name] = rel, head
        for m in re.finditer(r'^#define\s+(\w+)\(((?:[^\n\\]|\\\n)*)', plain, re.M):
            if len(m[0]) < 400:
                self.macros.setdefault(m[1], (rel, m[0]))


    def declared(self, name, rel=None):
        """How a global is declared: as the file has it, or as most files do."""
        ways = self.globals.get(name)
        return max(ways, key=lambda w: (rel in ways[w], len(ways[w]))) if ways else None

    def points_to(self):
        """{address: type} of the globals that are one pointer to a record."""
        out = {}
        for name in self.globals:
            m = re.match(r'(\w+)(?: const)? ?\* ?(?:const )?%s$' % name, self.declared(name))
            if m:
                out[int(name[2:], 16)] = m[1]
        return out


def build(ref, listing_text, retail_rows, idx=None):
    """listing_text: what asm shows. retail_rows: its rows (listing.Row). idx: examples.index of the task's tree."""
    src = ref.source_names = getattr(ref, 'source_names', None) or Source(ref.work)
    rel, signature = ref.cut.source, ref.cut.signature or ''
    own = os.path.join(ref.work, rel)
    own = workspace.read(own) if os.path.exists(own) else ''
    count = collections.Counter(WORD.findall(own))
    code = '\n'.join(l for l in listing_text.split('\n') if not l.startswith(';'))
    calls = list(dict.fromkeys(re.findall(r'(?:call|jmp) ([A-Za-z_][\w:]*)', code)))
    heads = [(src.methods.get(w) or src.heads.get(w.split('::')[-1])) for w in calls]
    heads = ['%s    // %s%s' % (h[1], w.rsplit('::', 1)[0] + ', ' if '::' in w else '', h[0]) for w, h in zip(calls, heads) if h][:MOST['calls']]
    world = [g for g in dict.fromkeys(re.findall(r'\bg_[0-9a-f]+', code)) if src.declared(g, rel)][:MOST['calls']]
    ref.likely, relatives = finder.of_task(ref, src) if idx else [], []
    best = [h for h in ref.likely if h['weight'] >= 14][:8]
    if idx:
        for w, va in examples.nearest(idx, [x.loose for x in retail_rows], {ref.va}, 12, lambda x: 1.5 if idx[2].get(x) == rel else 1.0):
            t = examples.source_of(ref.work, idx, va, 45 if idx[2].get(va) == rel else 30)
            if t and len(relatives) < MOST['relatives']:
                relatives.append('0x%x, %s' % (va, t))
    shown = '\n\n'.join(relatives)
    notes, types = {}, []
    near = '\n'.join([signature, *heads, *(h['text'] for h in best)])
    if idx:
        try:
            notes, types = fields.of_task(ref, src, near, retail_rows)
            ref.notes = notes
        except Exception as e:                                      # a hint only: never a reason to have no kit
            ref.event('fields', error=repr(e)[:200])
    out = ['# Starter kit for 0x%s\n\n## Retail\n%s%s' % (
        ref.task['id'], 'The field names behind ; are worked out from the offsets: mostly right, not always.\n' if notes else '', annotated(listing_text, notes))]
    told = shapes.notes(retail_rows, signature, notes) if idx else []
    if told:
        out.append('## What its shape says\n' + '\n'.join('- ' + x for x in told))
    if heads:
        out.append('## What it calls\n' + '\n'.join(heads))
    if world:
        out.append('## Globals\n' + '\n'.join(src.declared(g, rel) + ';' for g in world))
    if best:
        out.append('## Helpers that the original probably used\nRead from the retail code: other matched functions with these helpers have the same traits. Do not write by hand what a helper does.\n\n' +
                   '\n\n'.join('// %s, near +%#x..+%#x; %d matched functions use it; %s\n%s' % (
                       finder.odds(h['weight']), h['start'], h['end'], h['users'], h['file'], _short(h['text'], 24)) for h in best))
    told = {h['name'] for h in best}
    also = [h for h in ref.likely if h['name'] not in told and h['weight'] > 8][:MOST['also']]
    if also:
        out.append(('Perhaps also: ' if best else '## Helpers that the original may have used\n') + '; '.join(_head(h['text']) for h in also))
    names = {t for t, *_ in types[:MOST['types']]}
    ways = [w for w in {**src.macros, **src.helpers} if w not in told and ((src.macros.get(w) or src.helpers[w])[0] == rel or (src.macros.get(w) or src.helpers[w])[0].endswith('.h') and count[w])]
    text_of = lambda w: (src.macros.get(w) or src.helpers[w])[1]
    in_shown = set(WORD.findall(shown))
    ways = sorted((w for w in ways if names & set(WORD.findall(text_of(w))) or w in in_shown), key=lambda w: (-(w in in_shown), -count[w]))[:MOST['ways']]
    if types:
        out.append('## Types\nOnly the fields at the offsets that retail uses. The rest: grep -n -A80 "struct NAME" FILE.\n\n' + '\n\n'.join(
            '%s, %s, %#x bytes\n%s' % (t, file, size, '\n'.join('  +%#-6x %s' % (o, d) for o, d in at)) for t, file, size, at in types[:MOST['types']]))
    more = [w for w in dict.fromkeys(WORD.findall(near)) if w in src.types and w not in names and len(src.types[w][1].split('\n')) <= 30][:4]
    if more:
        out.append('## Types that the signatures name\n' + '\n\n'.join('// %s\n%s' % (src.own.get(rel, {}).get(w) or src.types[w]) for w in more))
    if ways:
        out.append('## Helpers and macros of the file for these types\n' + '\n'.join('%s    // %s' % (_short(text_of(w), 16), (src.macros.get(w) or src.helpers[w])[0]) for w in ways))
    if relatives:
        out.append('## Matched functions that are most like it in retail\nThey match byte for byte: write in their manner.\n\n' + shown)
    return '\n\n'.join(out) + '\n'


def annotated(listing_text, notes):
    """The listing with the names of the fields behind the rows. notes: {offset: 'type.field'}."""
    lines = []
    for l in listing_text.split('\n'):
        m = re.match(r'\+([0-9a-f]+)\s', l)
        note = notes.get(int(m[1], 16)) if m else None
        lines.append(l + ('    ; ' if note and ' ; ' not in l else ', ' if note else '') + (note or ''))
    return '\n'.join(lines)


def hints(src, errors, rel, layouts=None):
    """What a compile error about a name needs: the fields that the type does have, or where the name is declared."""
    import difflib
    out = {}
    for e in errors:
        m = re.search(r"C2039: '([\w~]+)' : is not a member of '(?:struct |class )?([\w:]+)'", e)
        if m and layouts:
            r = layouts.of(m[2])
            if r:
                names = {f[3]: f for f in r[2] if f[3]}
                close = difflib.get_close_matches(m[1], names, 6, 0.4) or list(names)[:8]
                out.setdefault(m[2] + '::' + m[1], '%s (%s) has no %s. It has: %s' % (m[2], layouts.types[m[2]][0], m[1], '; '.join('+%#x %s' % (names[n][0], names[n][4][:60]) for n in close)))
            continue
        m = re.search(r"C(?:3861|2065): '(\w+)'", e)
        if m and m[1] not in out:
            w = m[1]
            at = src.helpers.get(w) or src.macros.get(w) or src.heads.get(w)
            if w.startswith('g_') and src.declared(w):
                out[w] = '%s: declare it as other files do: extern %s;' % (w, src.declared(w))
            elif at and at[0].endswith('.h'):
                out[w] = '%s: #include "%s"' % (w, at[0].split('/', 1)[-1])
            elif at:
                out[w] = '%s stands in %s: %s' % (w, at[0], src.heads.get(w, at)[1][:300])
            else:
                close = difflib.get_close_matches(w, [*src.helpers, *src.macros, *src.heads], 3, 0.75)
                if close:
                    out[w] = 'nothing is called %s. There is: %s' % (w, '; '.join((src.heads.get(c) or src.macros.get(c) or src.helpers[c])[1][:120] for c in close))
    return list(out.values())[:5]


def _head(text):
    """One line that tells what a helper takes."""
    return ' '.join(re.sub(r'\b(static|inline|PRIVATE|__forceinline|#define)\b', ' ', text.split('{')[0] if not text.startswith('#') else text.split(')')[0] + ')').split())


def _short(text, most=60):
    lines = text.split('\n')
    return text if len(lines) <= most else '\n'.join(lines[:most] + ['    /* ... %d more lines */' % (len(lines) - most), '};'])
