"""What a solution may not do. forbidden() is checked before a build: such a file is not built at all. steering() is checked after
a match: it counts as solved, but not as clean."""
import re

from .carve import strip_comments

INCLUDE = re.compile(r'^[ \t]*#[ \t]*(?:include|import)\b[ \t]*(.*)$', re.M)
PLAIN = re.compile(r'^(?:"(?P<a>[A-Za-z0-9_][A-Za-z0-9_./]*)"|<(?P<b>[A-Za-z0-9_][A-Za-z0-9_./]*)>)\s*$')
RAW = {r'\b_emit\b': '_emit', r'\bnaked\b': '__declspec(naked)', r'\bcode_seg\b': 'code_seg', r'__declspec\s*\(\s*allocate': '__declspec(allocate)',
       r'\b__asm\b|\b_asm\b|\basm\s*\(': 'inline assembly', r'#\s*pragma\s+comment': '#pragma comment', r'\b__based\b|\b__segname\b': '__based'}
STEERS = {r'#\s*pragma\s+(?!pack|warning)': '#pragma', r'__declspec\s*\(\s*noinline': '__declspec(noinline)', r'\b_ReadWriteBarrier\b': '_ReadWriteBarrier'}


def joined(text):
    return strip_comments(re.sub(r'\\\r?\n', '', text))


def forbidden(new, old=''):
    """Reasons not to build a file: includes that reach outside, and code that is not C++."""
    out, t, before = [], joined(new), joined(old)
    known = {m[1].strip() for m in INCLUDE.finditer(before)}
    for m in INCLUDE.finditer(t):
        name = PLAIN.match(m[1].strip())
        if not name and m[1].strip() not in known or name and '..' in (name['a'] or name['b']) and m[1].strip() not in known:
            out.append('#include %s: only plain names of files in the workspace' % m[1].strip()[:80])
    if '??' in new and re.search(r'\?\?[=/\'()!<>-]', new) and not re.search(r'\?\?[=/\'()!<>-]', old):
        out.append('trigraphs')
    for pattern, name in RAW.items():
        if len(re.findall(pattern, t)) > len(re.findall(pattern, before)):
            out.append('%s: write C++' % name)
    return out


def steering(new, old='', known=()):
    """The forms in new that old has fewer of. known: declarations of the start's files (old_declarations): a copy of one is not new."""
    t, before = joined(new), joined(old)
    t = '\n'.join(x for x in t.split('\n') if ' '.join(x.split()) not in known) if known else t
    before = '\n'.join(x for x in before.split('\n') if ' '.join(x.split()) not in known) if known else before
    return [name for pattern, name in STEERS.items() if len(re.findall(pattern, t)) > len(re.findall(pattern, before))]


def old_declarations(texts):
    """Lines that declare a named function as noinline. Not #pragma: such a line says nothing about whom it is for."""
    return {' '.join(x.split()) for t in texts if 'noinline' in t for x in joined(t).split('\n')
            if re.search(r'__declspec\s*\(\s*noinline\s*\).*\b[A-Za-z_]\w*\s*\(', x)}
