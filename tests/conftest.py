"""A miniature project with a fake compiler: no game, no SDK."""
import os
import shutil
import subprocess
import types

import pytest

from h2mb import calibrate, referee, workspace

FINAL = '''// @flags /O2
#include "a.h"

/* solved by adding a name */
static inline long helper_named(long x) { long y = x + 1; return y; }

// score 0: found it
// @retail 0x2000
long function_2000(long x)
{
	return helper_named(x) * 3;
}

// @retail 0x3000
long function_3000(long x) { return x; }
'''
BEFORE = FINAL.replace('/* solved by adding a name */\nstatic inline long helper_named(long x) { long y = x + 1; return y; }\n\n', '').replace(
    'helper_named(x) * 3', '(x + 1) * 3').replace('score 0: found it', 'score 2: tried all')
OTHER = '// 0x2000 wants a name for x + 1\n// @retail 0x4000\nlong function_4000(void) { return 1; }\n'


@pytest.fixture
def bench(tmp_path, monkeypatch):
    repo = tmp_path / 'repo'
    revs = []
    for text in (BEFORE, FINAL):
        for rel, t in (('src/a.cpp', text), ('src/b.cpp', OTHER), ('include/a.h', 'typedef long l;\n'),
                       ('config/functions.csv', 'va,size,owner,source,status\n00002000,30,game,src/a.cpp,matched\n'), ('tools/x.py', ''), ('build/obj/a.obj', '')):
            workspace.write(str(repo / rel), t)
        g = ['git', '-C', str(repo), '-c', 'user.name=t', '-c', 'user.email=t@t']
        subprocess.run([*g[:3], 'init', '-q'], check=True)
        subprocess.run([*g, 'add', '-Af'], check=True)
        subprocess.run([*g, 'commit', '-qm', 'x'], check=True)
        revs.append(subprocess.run([*g, 'rev-parse', 'HEAD'], check=True, capture_output=True, text=True).stdout.strip())
        shutil.copytree(repo, tmp_path / 'state' / ('tree-game' if text is BEFORE else 'tree-final'), ignore=shutil.ignore_patterns('.git'))
    cfg = types.SimpleNamespace(repo=str(repo), state=str(tmp_path / 'state'), runs=str(tmp_path / 'runs'), python='python3', wrapper=[], tools={}, toolchain=dict(xdk_dir=''),
                                tree=lambda w='final': str(tmp_path / 'state' / ('tree-' + w)))
    task = dict(id='2000', va='00002000', set='game', size=30, source='src/a.cpp', old_source='src/a.cpp', before=revs[0], final=revs[1])
    row = [0, 'ret', 'ret', 'ret']

    def judge(cfg, tree, va, **_):
        t = workspace.read(os.path.join(tree, 'src/a.cpp'))
        if '@retail 0x2000' not in t:
            return dict(ok=False, match=False, errors=[tree + '/src/a.cpp: no marker'], seconds=0)
        n = 0 if 'long y' in t else 1 if '(x + 1)' in t else 5
        return dict(ok=True, match=n == 0, lock=n, dist=n, sem=0, size=30, retail_size=30, instructions=9, retail_instructions=10, first_difference=None if n == 0 else 4,
                    ours=[row], retail=[row], seconds=0)
    monkeypatch.setattr(calibrate, 'judge', judge)
    made = []

    def make(track='cold', **limits):
        r = referee.Referee(cfg, task, track, str(tmp_path / 'runs' / 'm' / track / ('2000-%d' % len(made))), 'core', limits)
        made.append(r)
        return r
    return make
