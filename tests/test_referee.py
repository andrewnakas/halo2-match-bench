"""The referee on a miniature project with a fake compiler (conftest.py): no game, no SDK."""
import os

from h2mb import report, workspace


def test_cold_workspace_has_no_hints(bench):
    r = bench()
    text = ''.join(workspace.read(os.path.join(f, n)) for f, _, ns in os.walk(r.work) for n in ns)
    for word in ('helper_named', 'found it', 'wants a name', '* 3', 'solved by', 'matched'):
        assert word not in text, word
    assert 'TASK 0x2000' in text and 'function_3000' in text and 'function_4000' in text


def test_a_run_from_nothing_to_a_match(bench):
    r = bench()
    ok, text = r.call('score')
    assert ok and 'NOT BUILT' in text and r.tree.root not in text and '/tree/src/a.cpp' in text
    src = workspace.read(os.path.join(r.work, 'src/a.cpp'))
    a = src.index('/* TASK')
    r.call('write_file', dict(path='src/a.cpp', text=src[:a] + '// @retail 0x2000\nlong function_2000(long x) { return (x + 1) * 3; }\n' + src[src.index('// @retail 0x3000'):]))
    assert 'score 1 ' in r.call('score')[1]
    r.call('edit_file', dict(path='src/a.cpp', old='return (x + 1) * 3;', new='return 7;'))
    assert 'best so far: score 1' in r.call('score')[1]
    r.call('edit_file', dict(path='src/a.cpp', old='return 7;', new='long y = x + 1; return y * 3;'))
    assert 'MATCH' in r.call('score')[1]
    r.call('submit')
    assert not r.call('score')[0]
    v = r.verdict(full=False)
    assert v['solved'] and v['builds'] == 4 and not os.path.exists(r.work) and report.progress(v) == 1


def test_warm_start_and_variants(bench):
    r = bench('warm')
    src = workspace.read(os.path.join(r.work, 'src/a.cpp'))
    assert '(x + 1) * 3' in src and 'tried all' not in src
    r.call('write_file', dict(path='variants/1.cpp', text=src.replace('(x + 1)', 'x')))
    r.call('write_file', dict(path='variants/2.cpp', text=src.replace('return (x + 1) * 3', 'long y = x + 1; return y * 3')))
    text = r.call('try_files', dict(files=['variants/1.cpp', 'variants/2.cpp', 'variants/3.cpp']))[1]
    assert 'score     5' in text and 'MATCH' in text and 'no such file' in text and '2 of 200 builds' in text
    assert workspace.read(os.path.join(r.tree.root, 'src/a.cpp')) == src


def test_budget_and_rules(bench):
    r = bench('warm', builds=1)
    r.call('edit_file', dict(path='src/a.cpp', old='#include "a.h"', new='#include "/etc/passwd"'))
    ok, text = r.call('score')
    assert not ok and 'only plain names' in text and r.builds == 0
    r.call('edit_file', dict(path='src/a.cpp', old='#include "/etc/passwd"', new='#include "a.h"'))
    assert r.call('score')[0] and not r.call('score')[0] and r.builds == 1
    for bad in ('../../x', '/etc/passwd', 'src/../../y'):
        assert not r.call('read_file', dict(path=bad))[0]
    assert not r.call('no_such_tool')[0]


def test_changing_back_and_new_files(bench):
    r = bench('warm')
    r.call('write_file', dict(path='include/new.h', text='x'))
    r.call('score')
    assert os.path.exists(os.path.join(r.tree.root, 'include/new.h'))
    os.remove(os.path.join(r.work, 'include/new.h'))
    r.call('score')
    assert not os.path.exists(os.path.join(r.tree.root, 'include/new.h'))


def test_two_runs_of_one_task_do_not_share_anything(bench):
    a, b = bench('warm'), bench('warm')
    a.listen()
    b.listen()
    assert a.tree.root != b.tree.root and a.socket_path != b.socket_path and a.work != b.work
    a.call('edit_file', dict(path='src/a.cpp', old='return (x + 1) * 3', new='long y = x + 1; return y * 3'))
    assert 'score 1 ' in b.call('score')[1] and 'MATCH' in a.call('score')[1] and 'score 1 ' in b.call('score')[1]
    root = a.tree.root
    a.verdict(full=False)
    assert not os.path.exists(root) and os.path.exists(b.tree.root)
    b.close()


def test_the_compilers_time_does_not_count(bench, monkeypatch):
    from h2mb import calibrate, referee
    r, now = bench(minutes=10), [1000.0]
    r.began = 1000.0
    monkeypatch.setattr(referee.time, 'time', lambda: now[0])
    judge, during = calibrate.judge, []

    def slow(*a, **k):
        now[0] += 1200
        during.append(r.minutes())
        return judge(*a, **k)
    monkeypatch.setattr(calibrate, 'judge', slow)
    now[0] += 60
    r.call('score')
    assert during == [1.0] and r.minutes() == 1.0 and 'and 1 of 10 minutes' in r.budget()
    now[0] += 600
    assert not r.call('score')[0] and len(during) == 1


def test_of_several_matches_the_last_counts(bench):
    from h2mb import workspace
    r = bench()
    code = '#include "a.h"\n// @retail 0x2000\nlong function_2000(long x) { long y = x + 1; return y * 3; }%s\n'
    workspace.write(r.work + '/variants/one.cpp', code % ' /* a trial */')
    assert 'MATCH' in r.call('try_files', dict(files=['variants/one.cpp']))[1] and 'a trial' in r.best[2]['src/a.cpp']
    r.call('write_file', dict(path='src/a.cpp', text=code % ' /* mine */'))
    assert 'MATCH' in r.call('score')[1] and 'mine' in r.best[2]['src/a.cpp']
