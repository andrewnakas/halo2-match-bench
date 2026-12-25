"""The starter kit: what a model otherwise collects in its first dozen calls, in one text. The retail listing, the declarations of everything that it
calls, the types behind the signature and the relatives, and the source of the matched functions that are most like it."""
import os
import re

from . import carve, examples, helpers as finder, workspace

WORD = re.compile(r'\b[A-Za-z_]\w*\b')
MOST = dict(calls=24, types=8, relatives=3)


class Source:
    """The declarations of a workspace by name: types, function heads, macros, inline helpers."""
    def __init__(self, root):
        self.types, self.heads, self.macros, self.helpers = {}, {}, {}, {}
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
            if m[1] not in self.types or header:
                self.types[m[1]] = rel, plain[m.start():(stop if 0 <= stop < end + 80 else end) + 1]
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


def build(ref, listing_text, retail_rows, idx=None):
    """listing_text: what asm shows. retail_rows: its masked rows. idx: examples.index of the task's tree."""
    src = ref.source_names = getattr(ref, 'source_names', None) or Source(ref.work)
    out = ['# Starter kit for 0x%s\n\n## Retail\n%s' % (ref.task['id'], listing_text)]
    words = []
    for w in WORD.findall(listing_text):
        if w not in words:
            words.append(w)
    calls = [w for w in words if w in src.heads][:MOST['calls']]
    if calls:
        out.append('## What it calls\n' + '\n'.join('%s    // %s' % (src.heads[w][1], src.heads[w][0]) for w in calls))
    relatives, shown, ref.likely = [], '', []
    if idx:
        ref.likely = finder.of_task(ref, src)
        best = [h for h in ref.likely if h['weight'] >= 14][:8] or ref.likely[:3]
        if best:
            out.append('## Helpers that the original probably used\nRead from the retail code: other matched functions with these helpers have the same traits. Do not write by hand what a helper does.\n\n' +
                       '\n\n'.join('// %s, near +%#x..+%#x; %d matched functions use it; %s\n%s' % (
                           finder.odds(h['weight']), h['start'], h['end'], h['users'], h['file'], _short(h['text'], 24)) for h in best))
        for w, va in examples.nearest(idx, retail_rows, {ref.va}, 8):
            t = examples.source_of(ref.work, idx, va)
            if t and len(relatives) < MOST['relatives']:
                relatives.append('0x%x, %s' % (va, t))
        shown = '\n\n'.join(relatives)
    signature = ref.cut.signature or ''
    near = signature + '\n' + '\n'.join(src.heads[w][1] for w in calls)
    helpers, types, macros, told = [], [], [], {h['name'] for h in ref.likely[:8] if h['weight'] >= 14}
    for w in WORD.findall(shown):
        if w in src.helpers and w not in helpers and w not in told:
            helpers.append(w)
        if w in src.macros and w not in macros and w not in told:
            macros.append(w)
    for w in WORD.findall(near + '\n' + shown):
        if w in src.types and w not in types:
            types.append(w)
    own = workspace.read(os.path.join(ref.work, ref.cut.source)) if os.path.exists(os.path.join(ref.work, ref.cut.source)) else ''
    offsets = {m[1] for m in re.finditer(r'\+ 0x([0-9a-f]{2,4})\]', listing_text)}
    for w in WORD.findall(own):                                      # the file's own types count when they have a field at an offset that retail uses
        if w in src.types and w not in types and _fields(src.types[w][1]) & offsets:
            types.append(w)
    named = set(WORD.findall(near))
    types.sort(key=lambda w: -len(_fields(src.types[w][1]) & offsets) - 5 * (w in named))
    if types:
        out.append('## Types\n' + '\n\n'.join('// %s\n%s' % (src.types[w][0], _short(src.types[w][1])) for w in types[:MOST['types']]) +
                   ('\n\nMore types, by file: ' + ', '.join('%s (%s)' % (w, src.types[w][0]) for w in types[MOST['types']:][:12]) if types[MOST['types']:] else ''))
    if helpers or macros:
        out.append('## Helpers and macros that its relatives use\n' + '\n\n'.join('// %s\n%s' % src.helpers[w] for w in helpers[:10]) +
                   ('\n\n' + '\n'.join('%s    // %s' % (src.macros[w][1], src.macros[w][0]) for w in macros[:10]) if macros else ''))
    if relatives:
        out.append('## Matched functions that are most like it in retail\nThey match byte for byte: write in their manner.\n\n' + shown)
    return '\n\n'.join(out) + '\n'


def _fields(text):
    """The offsets that a type's text names: unknown3aa, flags_134, 0x3aa."""
    return {m[1].lstrip('0').lower() for m in re.finditer(r'(?:unknown|_|0x|field)([0-9a-fA-F]{2,4})\b', text)} - {''}


def _short(text, most=60):
    lines = text.split('\n')
    return text if len(lines) <= most else '\n'.join(lines[:most] + ['    /* ... %d more lines */' % (len(lines) - most), '};'])
