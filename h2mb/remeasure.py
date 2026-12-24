"""Measures the best versions of finished runs again, after a change to the way the distance is counted:

    python -m h2mb.remeasure [TASK...]

The score itself (lock) is upstream's and must stay the same; a run where it does not is reported and left alone."""
import glob
import json
import os
import shutil
import sys

from . import calibrate, config, workspace


def main(argv):
    cfg = config.Config()
    for f in sorted(glob.glob(os.path.join(cfg.runs, '*', '*', '*', 'result.json')), key=lambda f: f.split(os.sep)[-3:-1]):
        r = json.load(open(f))
        best = os.path.join(os.path.dirname(f), 'best')
        if '.old-' in f or argv and r['task'] not in argv or not r.get('score') or not os.path.isdir(best):
            continue
        t = config.task(r['task'])
        tree = workspace.BuildTree(cfg.tree('final' if r['track'] == 'cold' else t['set']), os.path.join(cfg.state, 'remeasure'))
        try:
            for folder, _, names in os.walk(best):
                for n in names:
                    p = os.path.join(folder, n)
                    tree.put(os.path.relpath(p, best), workspace.read(p))
            x = calibrate.judge(cfg, tree.root, int(t['va'], 16), level=t.get('level' if r['track'] == 'cold' else 'start_level') or 0)
        finally:
            tree.remove()
        old = r['score']
        same = x.get('ok') and x['lock'] == old['lock']
        print('%-26s %-7s score %s -> %s  aligned %s -> %s  operations %s -> %s%s' % (
            r['model'], r['task'], old['lock'], x.get('lock'), old['dist'], x.get('dist'), old['sem'], x.get('sem'), '' if same else '   NOT THE SAME, left alone'), flush=True)
        if same:
            shutil.copyfile(f, f + '.before') if not os.path.exists(f + '.before') else None
            r['score'] = {k: x[k] for k in old}
            json.dump(r, open(f, 'w'), indent=1)


if __name__ == '__main__':
    main(sys.argv[1:])
