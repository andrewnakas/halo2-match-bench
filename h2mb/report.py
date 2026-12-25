"""The scoreboard:   python -m h2mb report [--md] [--set lite]

solved    the function matches byte for byte and nothing else in the game stopped matching
clean     solved without a form that only steers the compiler (the project's steer_lint finds none)
progress  how much of the way was covered, 0 to 100, averaged over the tasks: cold, the share of retail's instructions that are in place once
          the listings are aligned; warm, the share of the start's aligned difference that is gone
broken    runs that the service ended (a usage limit, a login, a crash), not the model; they count nowhere"""
import argparse
import glob
import json
import os

from . import config


def progress(r):
    if r['solved']:
        return 1.0
    s = r.get('score')
    if not s:
        return 0.0
    whole = (r.get('start') or {}).get('dist') if r['track'] == 'warm' else s.get('retail_instructions')
    return max(0.0, min(0.999, 1 - s['dist'] / whole)) if whole else 0.0


def collect(cfg, only=None):
    out = {}
    for f in sorted(glob.glob(os.path.join(cfg.runs, '*', '*', '*', 'result.json'))):
        if '.old-' in f:
            continue
        r = json.load(open(f))
        if not r.get('model') or only and r['task'] not in only:
            continue
        out.setdefault((r['model'], r['track'], r['toolset']), []).append(r)
    return out


def table(groups):
    rows = [('model', 'track', 'tools', 'tasks', 'solved', 'clean', 'progress', 'builds', 'minutes', 'output tokens', 'tokens read', 'per solved', 'escapes', 'broken')]
    for (model, track, tools), rs in sorted(groups.items(), key=lambda g: (g[0][1:], -sum(r['solved'] for r in g[1]), -sum(map(progress, g[1])))):
        every, rs = rs, [r for r in rs if not r.get('broken')]
        if not rs:
            rows.append((model, track, tools, 0, *['-'] * 9, len(every)))
            continue
        n, solved = len(rs), sum(r['solved'] for r in rs)
        tokens = sum((r.get('usage') or {}).get('output') or 0 for r in rs)
        rows.append((model, track, tools, n, solved, sum(bool(r.get('clean')) for r in rs), '%.0f' % (100 * sum(map(progress, rs)) / n),
                     '%.0f' % (sum(r['builds'] for r in rs) / n), '%.0f' % (sum(r['minutes'] for r in rs) / n), format(tokens, ',') if tokens else '-', format(sum((r.get('usage') or {}).get(k) or 0 for r in rs for k in ('input', 'cache_read', 'cache_write')), ','),
                     format(tokens // solved, ',') if tokens and solved else '-', sum(r.get('escapes') or 0 for r in rs), len(every) - n))
    return rows


def main(argv):
    a = argparse.ArgumentParser(prog='h2mb report', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--md', action='store_true')
    a.add_argument('--set')
    a.add_argument('--tasks', action='store_true', help='one line per task')
    a = a.parse_args(argv)
    from .__main__ import pick
    groups = collect(config.Config(), {t['id'] for t in pick([a.set])} if a.set else None)
    if not groups:
        print('No results yet.')
        return
    rows = table(groups)
    if a.md:
        print('| ' + ' | '.join(map(str, rows[0])) + ' |\n|' + ' --- |' * len(rows[0]))
        for r in rows[1:]:
            print('| ' + ' | '.join(map(str, r)) + ' |')
    else:
        widths = [max(len(str(r[i])) for r in rows) for i in range(len(rows[0]))]
        for r in rows:
            print('  '.join(str(x).ljust(w) for x, w in zip(r, widths)))
    if a.tasks:
        for key, rs in groups.items():
            print('\n' + ' '.join(key))
            for r in rs:
                s = r.get('score') or {}
                print('  %-8s %-7s %3.0f%%  score %5s  aligned %4s  operations %4s  %3d builds  %4.0f min' % (
                    r['task'], 'solved' if r['solved'] else 'broken' if r.get('broken') else '', 100 * progress(r), s.get('lock'), s.get('dist'), s.get('sem'), r['builds'], r['minutes']))
