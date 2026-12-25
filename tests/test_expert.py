import pytest

from h2mb import expert, listing, referee

CODE = '#include "a.h"\n// @retail 0x2000\nlong function_2000(long x) { %s }\n'


@pytest.fixture
def run(bench, monkeypatch):
    monkeypatch.setattr(referee, 'Referee', expert.Expert)
    return bench


def test_plain_drops_only_what_cannot_matter():
    p = expert.plain
    assert p('a  = 1; /* x */\tb') == p('a = 1; b') and p('// @retail 0x1\nf') != p('// @retail 0x2\nf')
    assert p('s = "a  b"') != p('s = "a b"') and p('a\nb') != p('a b') and p('a /* 1\n2 */ b') == p('a\nb') and p("c = ' '") != p("c = '  '")


def test_builds_that_bring_nothing_are_free(run):
    r = run(builds=3)
    write = lambda body: r.call('write_file', dict(path='src/a.cpp', text=CODE % body))
    write('return (x + 1) * 3;')
    r.call('score')
    assert (r.builds, r.real) == (1, 1)
    write('return (x + 1) * 3;  /* again */')
    assert 'same source as build 1' in r.call('score')[1] and (r.builds, r.real) == (1, 1)
    write('return (x + 1) * (3);')
    assert 'same code as build 1' in r.call('score')[1] and (r.builds, r.real) == (1, 2)
    write('return x;')
    r.call('score')
    assert (r.builds, r.real) == (2, 3)
    table = r.call('history')[1].split('\n')
    assert len(table) == 4 and table[1].split()[:2] == ['1', '1'] and table[1].split()[5] == '2'


def test_free_builds_have_an_end(run, monkeypatch):
    monkeypatch.setattr(expert, 'REBATE', 2)
    r = run(builds=2)
    for n in range(4):
        r.call('write_file', dict(path='src/a.cpp', text=CODE % ('return (x + 1) * 3' + ' + 0' * n + ';')))
        assert r.call('score')[0]
    r.call('write_file', dict(path='src/a.cpp', text=CODE % 'return (x + 1) * 3 - 0;'))
    assert not r.call('score')[0]


def rows(*lines):
    out = []
    for n, x in enumerate(lines):
        op, _, rest = x.partition(' ')
        out.append(listing.Row(n * 2, x, x, (op + ' ' + listing.REGISTERS.sub('R', listing.re.sub(r'\\[esp[^]]*\\]', '[R]', rest))).strip()))
    return out


def said(ours, retail):
    a, b = rows(*ours), rows(*retail)
    return expert.diagnosis(a, b, dict(match=False, dist=listing.measure(a, b)[0]))


def test_the_diagnosis_names_the_kind():
    t = said(['mov eax, esi', 'mov ecx, edi', 'ret'], ['mov ecx, esi', 'mov eax, edi', 'ret'])
    assert 'REGISTERS: 2 rows' in t and "each other's place: eax and ecx" in t and 'CALLS' not in t and 'ORDER' not in t
    t = said(['push esi', 'call f_1', 'ret'], ['push esi', 'mov eax, dword ptr [esi + 4]', 'ret'])
    assert 'yours calls, retail does not: f_1' in t and 'OPERATIONS' in t and t.index('CALLS') < t.index('OPERATIONS')
    t = said(['sub esp, 0x10', 'mov dword ptr [esp + 4], eax', 'ret'], ['sub esp, 0x14', 'mov dword ptr [esp + 8], eax', 'ret'])
    assert 'STACK: frame 0x10, retail 0x14' in t and 'REGISTERS' not in t
    t = said(['inc eax', 'push ebx', 'nop', 'ret'], ['push ebx', 'nop', 'inc eax', 'ret'])
    assert 'ORDER: 1 rows' in t and 'OPERATIONS' not in t


def test_every_chapter_that_is_named_exists():
    import os
    from h2mb import config
    guide = open(os.path.join(config.HOME, 'guides', 'EXPERT.md')).read()
    for chapter in ('Calls and inlining', 'Operations', 'Stack', 'Registers', 'Order'):
        assert '\n## %s\n' % chapter in guide
