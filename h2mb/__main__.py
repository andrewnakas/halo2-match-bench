"""python -m h2mb COMMAND

  prepare [final] [game] [havok]      build the reference trees (once)
  calibrate [ID ...]                  check that the known solutions score 0 here (once)
  tasks [--set NAME]                  list the tasks
  run MODEL TASKS [options]           let a model work:  run claude:claude-opus-5-6 lite --track cold
  report [--md]                       the results so far
  play ID [--track T]                 try a task yourself: a shell in the box

MODEL is RUNNER:NAME (claude, codex, gemini, opencode, api, oracle, nothing) or a name from [models] in bench.toml.
TASKS is a list of ids, a set from sets/ (lite, hard ..), game, havok or all."""
import argparse
import datetime
import json
import os
import re
import signal
import sys

from . import config


def pick(names):
    d = config.tasks()
    by = {t['id']: t for t in d['tasks']}
    out = []
    for n in names:
        f = os.path.join(config.HOME, 'sets', n + '.txt')
        if n == 'all':
            ids = list(by)
        elif n in d['sets']:
            ids = [t['id'] for t in d['tasks'] if t['set'] == n]
        elif os.path.exists(f):
            ids = re.sub(r'#.*', '', open(f).read()).split()
        else:
            ids = [config.task(n)['id']]
        out += [i for i in ids if i not in out]
    return [by[i] for i in out]


def cmd_tasks(argv):
    a = argparse.ArgumentParser(prog='h2mb tasks')
    a.add_argument('which', nargs='*', default=['all'])
    a = a.parse_args(argv)
    print('%-8s %-6s %6s  %-22s %s' % ('id', 'set', 'bytes', 'start (score/al/op)', 'file'))
    for t in pick(a.which):
        s = t.get('start') or {}
        print('%-8s %-6s %6d  %-22s %s%s' % (t['id'], t['set'], t['size'], '%s/%s/%s' % (s.get('lock'), s.get('dist'), s.get('sem')) if s else '-', t['source'],
                                             '' if t.get('solvable', True) else '   (needs the real SDK)'))


def cmd_run(argv):
    from . import referee, runners
    cfg = config.Config()
    a = argparse.ArgumentParser(prog='h2mb run')
    a.add_argument('model')
    a.add_argument('tasks', nargs='+')
    a.add_argument('--track', choices=('cold', 'warm'), default='cold')
    a.add_argument('--tools', choices=('core', 'full', 'expert'), default='core')
    a.add_argument('--builds', type=int, default=referee.LIMITS['builds'])
    a.add_argument('--minutes', type=int, default=referee.LIMITS['minutes'])
    a.add_argument('--wall', type=int, default=0, help='an end for the whole run in minutes, builds and searches included')
    a.add_argument('--repeat', type=int, default=1)
    a.add_argument('--again', action='store_true', help='also tasks that have a result')
    a.add_argument('--fast', action='store_true', help='no build of the whole game at the end of a match')
    a = a.parse_args(argv)
    team = []                                            # a cheap model first, then a strong one: claude:small+claude:large
    for part in a.model.split('+'):
        m = dict(cfg.models.get(part) or {})
        if not m:
            runner, _, name = part.partition(':')
            m = dict(runner=runner, model=name or None)
        if m['runner'] not in runners.ALL:
            raise SystemExit('no runner %s' % m['runner'])
        team.append((part, m))
    if len(team) > 1 and a.tools != 'expert':
        raise SystemExit('a team of models needs --tools expert: the second one goes on from the status card')
    broken = 0
    label = re.sub(r'[^\w.-]+', '_', a.model)
    for t in pick(a.tasks):
        if not t.get('solvable', True):
            print(t['id'], 'left out: its solution cannot be checked with this toolchain')
            continue
        if a.track == 'warm' and (t.get('start') or {}).get('lock') == 0:
            print(t['id'], 'left out: its starting version matches already with this toolchain')
            continue
        for n in range(a.repeat):
            out = os.path.join(cfg.runs, label, '%s-%s' % (a.track, a.tools), t['id'] + ('' if n == 0 else '-%d' % (n + 1)))
            old = os.path.join(out, 'result.json')
            if os.path.exists(old) and not a.again and not json.load(open(old)).get('broken'):
                continue
            if os.path.exists(out):
                os.rename(out, out + datetime.datetime.now().strftime('.old-%m%d%H%M%S'))
            ref = referee.new(cfg, t, a.track, out, a.tools, dict(builds=a.builds, minutes=a.minutes, **({'wall': a.wall} if a.wall else {})))
            ref.listen()
            signal.signal(signal.SIGTERM, lambda *_: sys.exit('stopped'))       # so that a stopped run still gets its verdict
            usage = {'broken': 'stopped by hand'}
            try:
                usage = runners.relay(ref, team)
            finally:
                r = ref.verdict(full=not a.fast)
                r.update(model=a.model, runner=team[0][1]['runner'], usage=usage, when=datetime.datetime.now().isoformat(timespec='seconds'),
                         escapes=sum('"kind": "escape"' in l for l in open(os.path.join(out, 'events.jsonl'))))
                if usage.get('broken') and not r['solved']:
                    r['broken'] = usage['broken']
                json.dump(r, open(os.path.join(out, 'result.json'), 'w'), indent=1)
            s = r['score'] or {}
            print('%-8s %-6s score %s aligned %s operations %s  %d builds %.0f min  %s' % (
                t['id'], 'SOLVED' if r['solved'] else '-', s.get('lock'), s.get('dist'), s.get('sem'), r['builds'], r['minutes'],
                'BROKEN, does not count: ' + r['broken'] if r.get('broken') else '' if not usage else '%s output tokens' % usage.get('output')), flush=True)
            broken = broken + 1 if r.get('broken') else 0
            if broken == 2:
                raise SystemExit('Two broken runs in a row: stopped. The same command goes on where it ended and repeats the broken ones.')


def cmd_play(argv):
    import subprocess
    from . import box, referee
    a = argparse.ArgumentParser(prog='h2mb play')
    a.add_argument('task')
    a.add_argument('--track', choices=('cold', 'warm'), default='cold')
    a = a.parse_args(argv)
    cfg = config.Config()
    ref = referee.Referee(cfg, config.task(a.task), a.track, os.path.join(cfg.runs, 'human', a.track, config.task(a.task)['id']), 'core', dict(builds=10000, minutes=100000))
    ref.listen()
    print(ref.t_task(), '\n\nYou are in the box. bench score, bench diff, bench asm; exit to end.')
    subprocess.run([*[x for x in box.command(ref.work, ref.socket) if x != '--new-session'], 'bash'])
    print(json.dumps(ref.verdict(), indent=1))


def main():
    argv = sys.argv[1:]
    if not argv or argv[0] in ('-h', '--help'):
        raise SystemExit(__doc__)
    if argv[0] in ('prepare', 'calibrate', 'report'):
        import importlib
        return importlib.import_module('h2mb.' + argv[0]).main(argv[1:])
    f = globals().get('cmd_' + argv[0])
    if not f:
        raise SystemExit(__doc__)
    return f(argv[1:])


if __name__ == '__main__':
    main()
