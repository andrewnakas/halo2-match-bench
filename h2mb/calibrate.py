"""Checks every task on this machine: the known solution must score 0, and the starting version more than 0.

    python -m h2mb calibrate [ID ...]        writes tasks/calibration.json, and goes on where it stopped"""
import json
import os
import subprocess
import sys
import time

from . import config, workspace


def judge(cfg, tree, va, jobs=None, wrapper=True, level=0):
    out = os.path.join(tree, 'build', 'h2mb-result.json')
    if os.path.exists(out):
        os.remove(out)
    cmd = [*(cfg.wrapper if wrapper else []), cfg.python, '-m', 'h2mb.judge', cfg.spec(tree), '%x' % va, out, str(jobs or cfg.jobs), str(level or 0)]
    r = subprocess.run(cmd, cwd=config.HOME, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if not os.path.exists(out):
        return dict(ok=False, match=False, errors=[(r.stderr or r.stdout)[-1500:]], seconds=0)
    return json.load(open(out))


def main(argv):
    cfg = config.Config()
    d = config.tasks()
    path = os.path.join(config.HOME, 'tasks', 'calibration.json')
    done = json.load(open(path)) if os.path.exists(path) else dict(
        toolchain='substitute' if cfg.toolchain.get('substitute') else 'sdk', tasks={})
    want = set(argv)
    trees = {}
    for t in d['tasks']:
        row = {} if t['id'] in want else dict(done['tasks'].get(t['id'], {}))
        if want and t['id'] not in want or 'start' in row and 'solvable' in row:
            continue
        cut, began = workspace.Cut(cfg.repo, t), time.time()
        for key, which, rel, text in (('solvable', 'final', t['source'], cut.solution), ('start', t['set'], t['old_source'], cut.start)):
            if key in row:
                continue
            tree = trees.setdefault(which, workspace.BuildTree(cfg.tree(which), os.path.join(cfg.state, 'calibrate-' + which)))
            tree.put(rel, text)
            known = t.get('history_score') if key == 'start' else 0
            tried = []
            for level in (0, 1, 2):                       # the cheapest build that gives the score this text is known to have
                r = judge(cfg, tree.root, cut.va, wrapper=not os.environ.get('INGATE'), level=level)
                tried.append((level, r))
                if not r['ok'] or known is None or r.get('lock') == known:
                    break
            else:
                level, r = min(tried, key=lambda x: (abs((x[1].get('lock') or 0) - known), x[0]))
            row['level' if key == 'solvable' else 'start_level'] = level
            row['seconds'] = r.get('seconds')
            tree.put(rel, workspace.read(os.path.join(cfg.tree(which), rel)))
            if key == 'solvable':
                row[key] = bool(r['match'])
                if not r['match']:
                    row['solution_score'] = r.get('lock')
            else:
                row[key] = {k: r.get(k) for k in ('lock', 'dist', 'sem', 'size')} if r['ok'] else None
            if not r['ok']:
                row[key + '_error'] = (r.get('errors') or [''])[0][:200]
        done['tasks'][t['id']] = row
        json.dump(done, open(path + '.new', 'w'), indent=1)
        os.replace(path + '.new', path)
        print(t['id'], json.dumps(row), '%.0fs' % (time.time() - began), flush=True)
    for tree in trees.values():
        tree.remove()
