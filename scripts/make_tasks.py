"""Writes tasks/tasks.json from the decompilation project's history.

A task is a function that was still open when its endgame began, with facts about it (address, size, file, how far its best
version on main was then). Nothing of the source or of the game is in it.

    python scripts/make_tasks.py REPO SCORES.json > tasks/tasks.json
REPO: a clone of kirklandsig/halo2-decompiled. SCORES.json: a full check's report of the game set's commit (optional)."""
import csv
import io
import json
import subprocess
import sys

FINAL = '7b0b4a2f4'                       # batch r1645: every function of the game and of Havok matches
SETS = {'game': dict(before='dcff5eefc', owner='game', when='2026-12-21, batch r1595: the last 82 game functions'),
        'havok': dict(before=None, owner='third:havok', when='the end of 2026-11-17: the last 21 Havok functions')}


def git(repo, *args):
    return subprocess.run(['git', '-C', repo, *args], capture_output=True, check=True).stdout.decode('latin1')


def table(repo, rev, path):
    return {r['va'].zfill(8): r for r in csv.DictReader(io.StringIO(git(repo, 'show', '%s:%s' % (rev, path))))}


def main(repo, scores=None):
    SETS['havok']['before'] = git(repo, 'log', FINAL, '--first-parent', '-1', '--until=2026-11-17T23:59:59-07:00', '--format=%h').strip()
    report = json.load(open(scores)) if scores else {}
    final = table(repo, FINAL, 'config/functions.csv')
    tasks = []
    for name, s in SETS.items():
        old = table(repo, s['before'], 'config/functions.csv')
        for va, r in sorted(old.items()):
            if r['owner'] != s['owner'] or r['status'] == 'matched':
                continue
            f = final[va]
            assert f['status'] == 'matched', va
            tasks.append(dict(id='%x' % int(va, 16), va=va, set=name, size=int(f['size']), source=f['source'], old_source=r['source'],
                              before=s['before'], history_score=(report.get(va) or {}).get('score') if name == 'game' else None))
    json.dump(dict(final=FINAL, sets={k: dict(before=v['before'], what=v['when']) for k, v in SETS.items()}, tasks=tasks), sys.stdout, indent=1)
    print()


if __name__ == '__main__':
    main(*sys.argv[1:])
