import os

import pytest

from h2mb import expert, listing, referee, verdict, workspace

CODE = '#include "a.h"\n// @retail 0x2000\nlong function_2000(long x) { %s }\n'


@pytest.fixture
def run(bench, monkeypatch):
    monkeypatch.setattr(referee, 'Referee', expert.Expert)
    monkeypatch.setattr(expert.Expert, '_kit', lambda self: 'THE KIT')
    monkeypatch.setattr(verdict, 'whole_game', lambda ref, tree: (dict(target=True, lost=['00003000'] if '__stdcall' in workspace.read(tree + '/src/a.cpp') else []), None))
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
    return expert.diagnosis(a, b, dict(match=False, dist=listing.measure(a, b)[0]))[0]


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
    for chapter in ('Calls and inlining', 'Operations', 'Stack', 'Registers', 'Order', 'The last twenty rows'):
        assert '\n## %s\n' % chapter in guide and len(expert.chapter(chapter)) > 300


def test_a_long_session_ends_and_the_next_one_knows_the_rest(run, monkeypatch):
    r = run(builds=9)
    first = r.opening()
    assert 'Task: match 0x2000' in first and r.session == 1 and r.between() is None
    r.call('write_file', dict(path='src/a.cpp', text=CODE % 'return (x + 1) * 3;'))
    r.call('score')
    r.call('write_file', dict(path='src/a.cpp', text=CODE % 'return x;'))                  # worse, and left in place
    monkeypatch.setattr(expert, 'SESSION', 10)
    monkeypatch.setattr(expert, 'GRACE', 100000)
    assert 'NOTES.md' in r.call('score')[1]
    monkeypatch.setattr(expert, 'GRACE', 0)
    ok, text = r.call('diff')
    assert not ok and 'session is over' in text
    assert r.call('write_file', dict(path='NOTES.md', text='x + 1 first'))[0]
    card = r.between()
    assert r.session == 2 and 'x + 1 first' in card and 'return (x + 1) * 3;' in card and 'aligned 1' in card
    from h2mb import workspace
    assert '(x + 1) * 3' in workspace.read(r.work + '/src/a.cpp')
    r.call('submit')
    assert r.between() is None


def test_the_search_starts_by_itself_and_looks_once(run, monkeypatch):
    from h2mb import search, workspace
    asked = []

    def fake(ref, start, minutes, keep=5, ideas=()):
        asked.append(workspace.read(start))
        workspace.write(ref.work + '/search/1.cpp', CODE % 'long y = x + 1; return y * 3;')
        return [ref.work + '/search/1.cpp'], '9 variants, 2 different codes'
    monkeypatch.setattr(search, 'available', lambda *a: True)
    monkeypatch.setattr(search, 'run', fake)
    r = run(builds=9)
    r.call('write_file', dict(path='src/a.cpp', text=CODE % 'return (x + 1) * 3;'))
    r.call('score')
    text = r.between()
    assert len(asked) == 1 and 'found a MATCH' in text and 'long y' in workspace.read(r.work + '/src/a.cpp') and r.builds == 1
    assert r.between() is None and len(asked) == 1


def test_regions():
    a, b = rows('push esi', 'inc eax', 'nop', 'ret'), rows('push esi', 'dec eax', 'nop', 'ret')
    assert expert.regions(a, b) == [(0, 7)] and expert.regions(a, a) == []


def test_a_match_that_breaks_others_is_told_at_once(run):
    r = run(builds=9)
    good = CODE % 'long y = x + 1; return y * 3;'
    r.call('write_file', dict(path='src/a.cpp', text=good.replace('long function_2000', 'long __stdcall function_2000')))
    text = r.call('score')[1]
    assert 'MATCH' in text and 'NOT SOLVED YET' in text and '0x3000' in text and not r.sound
    assert 'Not submitted' in r.call('submit')[1] and not r.done
    r.call('write_file', dict(path='src/a.cpp', text=good))
    assert 'no other function is lost' in r.call('score')[1] and r.sound
    r.call('write_file', dict(path='src/a.cpp', text=good.replace('long function_2000', 'long __stdcall  function_2000')))
    assert 'an earlier one breaks none' in r.call('score')[1] and '__stdcall' not in r.best[2]['src/a.cpp']
    r.call('submit')
    assert r.done and r.verdict(full=False)['solved']


def test_ideas_are_checked_and_combined(run, monkeypatch):
    from h2mb import search
    assert search.combine('a b a', [('a', 'x'), ('b', 'y')]) == ['x b a', 'a y a', 'a b x', 'x y a', 'x b x', 'a y x', 'x y x']
    got = []
    monkeypatch.setattr(search, 'available', lambda *a: True)
    monkeypatch.setattr(search, 'run', lambda ref, start, minutes, keep=3, ideas=(): (got.append(ideas), ([], '5 variants'))[1])
    r = run(builds=9)
    r.call('write_file', dict(path='src/a.cpp', text=CODE % 'return (x + 1) * 3;'))
    r.call('score')
    assert 'None of the old texts' in r.call('search', dict(ideas=[dict(old='zzz', new='y')]))[1] and not got
    text = r.call('search', dict(ideas=[dict(old='(x + 1)', new='(1 + x)'), dict(old='zzz', new='y')]))[1]
    assert got == [[('(x + 1)', '(1 + x)')]] and 'Not used' in text
    assert 'Nothing better' in r.call('search')[1] and 'Give it ideas' in r.call('search')[1]      # twice from one version, with other numbers drawn


def test_a_series_that_does_not_compile_is_stopped(run):
    r = run(builds=20)
    r.call('shell', dict(command='true'))
    for n in range(6):
        workspace.write(r.work + '/variants/%d.cpp' % n, 'long nothing%d;\n' % n)
    text = r.call('try_files', dict(files=['variants/%d.cpp' % n for n in range(6)]))[1]
    assert 'Stopped: this error came twice' in text and r.builds == 2


def test_many_versions_go_through_one_link(run, monkeypatch):
    from h2mb import search
    asked = []

    def fake(ref, files, start=None):
        asked.append(len(files))
        return {f: dict(d=int(f[-5]), code='c%d' % (int(f[-5]) // 2), error=None if f[-5] != '7' else 'no such name') for f in files}
    monkeypatch.setattr(search, 'batch', fake)
    r = run(builds=20)
    r.call('write_file', dict(path='src/a.cpp', text=CODE % 'return x;'))
    for n in range(8):
        workspace.write(r.work + '/variants/%d.cpp' % n, CODE % ('return x + %d;' % n))
    text = r.call('try_files', dict(files=['variants/%d.cpp' % n for n in range(8)]))[1]
    assert asked == [8] and '8 files in one link: 4 different codes, 1 do not compile' in text and 'variants/1.cpp                   same code as variants/0.cpp' in text
    assert r.real == 2 and 'no such name' in text
    workspace.write(r.work + '/variants/7.cpp', 'long other;\n' + CODE % 'return x + 7;')              # differs outside the function: the slow way
    r.call('try_files', dict(files=['variants/%d.cpp' % n for n in range(4, 8)]))
    assert asked == [8] and r.real == 6


def test_a_chapter_comes_once_and_a_run_has_an_end(run):
    r = run(builds=9, minutes=60, wall=60)
    r.opening()
    r.last = dict(ok=True, match=False, dist=3, ours=[[0, 'mov eax, esi', 'mov eax, esi', 'mov R, R']], retail=[[0, 'mov ecx, esi', 'mov ecx, esi', 'mov R, R']])
    assert 'The guide on this' in r.t_diagnose() and 'The guide on this' not in r.t_diagnose()
    assert not r.late()
    r.began -= 3601
    assert r.late() and not r.call('score')[0]


def test_helpers_that_retail_probably_holds():
    from h2mb import helpers
    words = {va: {'get_thing'} if va % 3 == 0 else {'other'} for va in range(100, 160)}
    m = dict(words=words, file={va: 'src/a.cpp' for va in words}, users={'get_thing': [v for v in words if v % 3 == 0], 'other': [v for v in words if v % 3]},
             have={'field +0x18 dword': [102, 105, 108], 'number and ffff': [v for v in words if v % 3], 'global 4e0000': [101]})
    found = helpers.likely(m, {'field +0x18 dword': 7, 'number cmp 3': 9}, 111, 'src/a.cpp', {'get_thing', 'other'})
    assert found[0][1] == 'get_thing' and found[0][3:] == (7, 7)
    assert not helpers.likely(m, {'field +0x18 dword': 7}, 111, 'src/a.cpp', {'something'})
    assert helpers.odds(40) != helpers.odds(10)


def test_layout_of_a_record():
    from h2mb import layout
    types = {'v3': ('a.h', 'struct v3\n{\n\treal x, y, z;\n};'),
             's': ('a.h', 'struct s\n{\n\tbyte unknown00[4];\n\tunion { word flags_4; struct { word a : 1; word : 3; word b : 12; }; };\n\tv3 where;\n\tvoid *next, *last;\n\tbool f(long a);\n\tshort list[3];\n};')}
    size, align, fields = layout.Layouts(types).of('s')
    at = {f[3]: f[0] for f in fields}
    assert (size, align) == (0x24, 4)
    assert at['flags_4'] == at['a'] == at['b'] == 4 and at['where.y'] == 0xc and at['last'] == 0x18 and at['list'] == 0x1c and 'f' not in at


def test_fields_behind_registers():
    from h2mb import fields, layout
    import collections
    # mov eax,[0x500000]; mov ecx,[eax+8]; mov dx,[ecx+4]; ret
    code = bytes.fromhex('a100005000' '8b4808' '668b5104' 'c3')
    types = {'list': ('a.h', 'struct list\n{\n\tlong a, b;\n\titem *first;\n};'), 'item': ('a.h', 'struct item\n{\n\tlong kind;\n\tshort count;\n};')}
    found, roots, steps = fields.uses(code, 0x1000)
    solved, known = fields.solve(found, roots, steps, layout.Layouts(types), collections.Counter(list=0, item=0), {0x500000: 'list'},
                                 lambda d, n: 'item' if 'item *' in d and n == 'first' else None)
    assert [fields.name_of(known, solved[u.web][0], u.offset, u.size) for u in found] == ['first', 'count']


def test_hints_for_names_that_do_not_compile(tmp_path):
    from h2mb import fields, kit
    (tmp_path / 'include').mkdir()
    (tmp_path / 'src').mkdir()
    (tmp_path / 'include' / 'a.h').write_text('struct s_thing\n{\n\tlong first_count;\n\tlong where;\n};\nextern s_thing *g_4e0300;\ninline long thing_get(long a)\n{\n\treturn a;\n}\n')
    (tmp_path / 'src' / 'b.cpp').write_text('void function_1234(long index)\n{\n}\n')
    src = kit.Source(str(tmp_path))
    said = kit.hints(src, ["x.cpp(3) : error C2039: 'count' : is not a member of 's_thing'", "x.cpp(4) : error C3861: 'thing_get': identifier not found, even",
                           "x.cpp(5) : error C2065: 'g_4e0300' : undeclared identifier", "x.cpp(6) : error C3861: 'function_1234': identifier not found"], 'src/b.cpp',
                     fields.layouts_of(src, 'src/b.cpp'))
    assert '+0x0 long first_count' in said[0] and '#include "a.h"' in said[1] and 'extern s_thing *g_4e0300' in said[2] and 'src/b.cpp: void function_1234(long index)' in said[3]


def test_what_the_shape_says():
    from h2mb import shapes
    from h2mb.listing import Row
    code = ['push esi', 'test eax, eax', 'je +0xa', 'and byte ptr [esi + 0x349], 0x9f', 'pop esi', 'ret', 'call x', 'or dword ptr [esi + 0x134], 0x800000', 'and byte ptr [esi + 0x349], 0x9f', 'pop esi', 'ret']
    rows = [Row(k, t, t, t) for k, t in enumerate(code)]
    said = shapes.notes(rows, 'void function_1(long a)', {3: 's.flags_348+0x1', 8: 's.flags_348+0x1', 7: 's.flags_134'})
    assert '2 `ret`' in said[0] and '+0x3 and from +0x8' in said[0]
    assert '+0x3, +0x8: clears bits 13 and 14 of s.flags_348' in said[1] and 'sets bit 23 of s.flags_134' in said[2]
    loop = [Row(k, t, t, t) for k, t in enumerate(['xor eax, eax', 'inc eax', 'cmp eax, 5', 'jl +1', 'ret'])]
    assert shapes.notes(loop, 'void f()')[0].startswith('Loop +0x1..+0x3: test only at the end')


def test_arguments_in_registers():
    from h2mb.expert import inputs
    from h2mb.listing import Row
    rows = lambda *t: [Row(k, x, x, x) for k, x in enumerate(t)]
    assert inputs(rows('push ecx', 'mov ecx, dword ptr [g_4e0300]', 'mov eax, ebx', 'push esi', 'mov esi, dword ptr [eax]', 'call x', 'mov eax, edi')) == {'ebx'}
    assert inputs(rows('push ebx', 'mov ebx, dword ptr [esp + 8]', 'xor eax, eax', 'mov al, bl')) == set()
    assert inputs(rows('cmp byte ptr [ecx + 4], dl', 'sete al')) == {'ecx', 'edx'}


def test_diagnosis_sees_another_shape():
    from h2mb.expert import diagnosis
    from h2mb.listing import Row
    rows = lambda *t: [Row(k, x, x, x) for k, x in enumerate(t)]
    ours, retail = rows('test eax, eax', 'je +0x3', 'inc ecx', 'ret'), rows('test eax, eax', 'je +0x4', 'inc ecx', 'ret', 'ret')
    text, chapters = diagnosis(ours, retail, dict(match=False, dist=30))
    assert chapters[0] == 'Shape' and 'retail: 2 ret' in text


def test_a_search_that_began_in_time_counts(run, monkeypatch):
    from h2mb import search
    r = run(builds=9, wall=5)
    good = CODE % 'long y = x + 1; return y * 3;'

    def slow(ref, start, minutes, keep=3, ideas=()):
        assert minutes <= 3.6
        os.makedirs(os.path.join(ref.work, 'search'), exist_ok=True)
        workspace.write(os.path.join(ref.work, 'search', '1.cpp'), good)
        ref.began -= 3600                                       # the time is up when the search comes back
        return [os.path.join(ref.work, 'search', '1.cpp')], '5 variants'
    monkeypatch.setattr(search, 'available', lambda *a: True)
    monkeypatch.setattr(search, 'run', slow)
    r.call('write_file', dict(path='src/a.cpp', text=CODE % 'return (x + 1) * 3;'))
    r.call('score')
    assert not r.best[1]['match']
    said = r.call('submit')                                     # there is time left: it searches first
    assert r.best[1]['match'] and r.sound and r.done, said


def test_versions_with_helpers_of_their_own_go_together():
    from h2mb import search
    own = '#include "a.h"\n\nstatic inline long twice(long a)\n{\n\treturn a * 2;\n}\n\nlong other(long a)\n{\n\treturn twice(a);\n}\n\n// @retail 0x2000\nlong f(long a)\n{\n\treturn twice(a);\n}\n\nlong last;\n'
    b = own.replace('return a * 2;', 'return a + a;')
    c = own.replace('long other', '#define TWO 2\n\nlong other').replace('{\n\treturn twice(a);\n}\n\nlong last', '{\n\treturn TWO * a;\n}\n\nlong last')
    got = search.together(own, [own, b, c], 0x2000)
    assert len({search.outside(t, 0x2000) for t in got}) == 1                      # they differ in the function only
    import re
    assert 'return twice(a);\n}\n\nlong last' in got[0] and re.search(r'return twice__v\w+\(a\);\n}\n\nlong last', got[1]) and re.search(r'return TWO__v\w+ \* a;', got[2])
    assert got[0].count('long other(long a)\n{\n\treturn twice(a);') == 1 and re.search(r'twice__v\w+\(long a\)\n{\n\treturn a \+ a;', got[0])
    assert search.together(own, [own.replace('long last', 'short last')], 0x2000) is None


def test_plain_functions_come_along_and_marked_ones_stay():
    from h2mb import search
    own = 'long other(long a)\n{\n\treturn a;\n}\n\n// @retail 0x1000\nlong g(long a)\n{\n\treturn a;\n}\n\n// @retail 0x2000\nlong f(long a)\n{\n\treturn other(a);\n}\n'
    more = own.replace('// @retail 0x2000', ' long fresh(long a)\n{\n\treturn a + 1;\n}\n\n// @retail 0x2000').replace('return other(a)', 'return fresh(a)')
    assert search.together(own, [own, more], 0x2000)
    assert 'g' not in search.helpers_apart(own)[1] and 'other' in search.helpers_apart(own)[1]
    assert search.together(own, [own.replace('long g(long a)\n{\n\treturn a;', 'long g(long a)\n{\n\treturn 1;')], 0x2000) is None            # another function of the game


def test_a_function_is_laid_out_for_the_search():
    from h2mb import search
    t = '// @retail 0x2000\nlong f(long a) { if (a)\n{\nreturn 1;\n}\n  return 2; }\nlong g;\n'
    assert search.tidy(t, 0x2000) == '// @retail 0x2000\nlong f(long a)\n{\n\tif (a)\n\t{\n\treturn 1;\n\t}\n  return 2;\n}\nlong g;\n'
    good = '// @retail 0x2000\nlong f(long a)\n{\n\treturn 2;\n}\nlong g;\n'
    assert search.tidy(good, 0x2000) == good


def test_comments_are_no_code():
    from h2mb import search
    t = '/* write it here: long f(long a) */\nstatic inline long fresh(long a)\n{\n\treturn a;\n}\n\n// long g(long b)\nlong other(long (*p)(long), long a)\n{\n\treturn p(a);\n}\n'
    assert list(search.helpers_apart(t)[1]) == ['fresh', 'other'] and search.helpers_apart(t)[0].startswith('/* write it here: long f(long a) */\n')


def test_a_given_version_is_measured_and_searched_before_the_model(run, monkeypatch):
    from h2mb import runners, search
    assert not run(builds=9).begin()                                        # cold: there is nothing yet
    r = run('warm', builds=9)
    assert not r.begin() and r.best[1]['dist'] == 1 and r.builds == 0       # no search on this machine
    text = r.opening()
    assert 'The version in the workspace, measured' in text and 'aligned 1' in text
    r = run('warm', builds=9)

    def found(ref, start, minutes, keep=3, ideas=()):
        os.makedirs(os.path.join(ref.work, 'search'), exist_ok=True)
        t = workspace.read(os.path.join(ref.work, 'src/a.cpp'))
        workspace.write(os.path.join(ref.work, 'search', '1.cpp'), t.replace('return (x + 1) * 3;', 'long y = x + 1; return y * 3;'))
        return [os.path.join(ref.work, 'search', '1.cpp')], '5 variants'
    monkeypatch.setattr(search, 'available', lambda *a: True)
    monkeypatch.setattr(search, 'run', found)
    called = []
    monkeypatch.setitem(runners.ALL, 'fake', lambda ref, **k: called.append(1))
    u = runners.relay(r, [('fake', dict(runner='fake'))])
    assert r.done and r.sound and r.builds == 0 and not called and u['output'] == 0


def test_the_old_notes_stay_out_of_the_warm_workspace(run):
    """The version as given is measured in a tree that holds the original file, with the notes about the function. They must not come back with the best version."""
    r = run('warm', builds=20)
    seen = lambda: ''.join(workspace.read(os.path.join(f, n)) for f, _, ns in os.walk(r.work) for n in ns if n.endswith(('.cpp', '.h', '.md')))
    assert 'tried all' in workspace.read(r.tree.root + '/src/a.cpp') and 'tried all' not in seen()
    r.begin()
    assert r.last['dist'] == 1
    first = r.opening()
    r.session = 2
    again = r.card()
    assert 'The best version, now in the workspace' in again
    assert 'tried all' not in seen() + first + again + r.call('read_file', dict(path='src/a.cpp'))[1]
    assert 'tried all' not in workspace.read(r.tree.root + '/src/a.cpp')
