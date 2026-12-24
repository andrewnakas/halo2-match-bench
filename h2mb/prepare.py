"""Exports and builds the reference trees:   python -m h2mb prepare [final] [game] [havok]
Each is a checkout of the project at one commit with a full build of the game (some minutes each, about 200 MB)."""
import os
import subprocess

from . import config


def main(argv):
    cfg, d = config.Config(), config.tasks()
    commits = {'final': d['final'], **{k: v['before'] for k, v in d['sets'].items()}}
    for which in argv or list(commits):
        tree = cfg.tree(which)
        if os.path.exists(os.path.join(tree, 'build', 'report.json')):
            print(which, 'is there')
            continue
        os.makedirs(tree, exist_ok=True)
        if not os.path.exists(os.path.join(tree, 'tools')):
            a = subprocess.Popen(['git', '-C', cfg.repo, 'archive', commits[which]], stdout=subprocess.PIPE)
            subprocess.run(['tar', 'x', '-C', tree], stdin=a.stdout, check=True)
        spec = cfg.spec(tree)
        log = os.path.join(cfg.state, 'prepare-%s.log' % which)
        with open(log, 'w') as f:
            for args in (['full', spec, str(cfg.full_jobs)], ['check', spec]):
                r = subprocess.run([*cfg.wrapper, cfg.python, '-m', 'h2mb.upstream', *args], cwd=config.HOME, stdout=f, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL)
                if args[0] == 'full' and r.returncode:
                    raise SystemExit('the build of %s failed: see %s' % (which, log))
        print(which, [l for l in open(log) if l.startswith('matched')][-1].strip(), flush=True)
