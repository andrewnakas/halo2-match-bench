"""The end of a run: the best version is measured once more, and a match on the whole game."""
import json
import os
import re
import subprocess
import time

from . import config, rules, workspace


def whole_game(ref, tree):
    """Functions that matched in the reference build and do not in this one."""
    cfg = ref.cfg
    spec = cfg.spec(tree)
    for args in (['full', spec, str(cfg.full_jobs)], ['check', spec]):
        r = subprocess.run([*cfg.wrapper, cfg.python, '-m', 'h2mb.upstream', *args], cwd=config.HOME, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if args[0] == 'full' and r.returncode:
            return None, (r.stderr or r.stdout)[-800:]
    new = json.load(open(os.path.join(tree, 'build', 'report.json')))
    old = json.load(open(os.path.join(ref.reference, 'build', 'report.json')))
    ok = lambda d, k: (d.get(k) or {}).get('score') == 0
    va = '%08x' % ref.va
    lost = sorted(k for k in old if ok(old, k) and not ok(new, k) and k != va)
    return dict(target=ok(new, va), lost=lost), None


def lint(ref, files):
    """The project's own first pass for forms that steer the compiler (tools/steer_lint.py; the finished tree's, if the start had none yet) on the
    task's file, and rules.steering on every changed file."""
    home = next((t for t in (ref.reference, ref.cfg.tree('final')) if os.path.exists(os.path.join(t, 'tools', 'steer_lint.py'))), None)
    new = files.get(ref.cut.source)
    if not new:
        return None
    stub = re.sub(r'/\* TASK 0x.*?\*/', '// @retail 0x%x\n%s\n{\n}\n' % (ref.va, ref.cut.signature), ref.cut.hole, flags=re.S) if ref.track == 'cold' else ref.cut.start
    old = {rel: workspace.read(p) for rel, p in ((rel, os.path.join(ref.reference, rel)) for rel in files) if os.path.exists(p)}
    old[ref.cut.source] = stub
    known = rules.old_declarations(workspace.read(os.path.join(f, n)) for top in ('src', 'include') for f, _, ns in os.walk(os.path.join(ref.reference, top))
                                   for n in ns if n.endswith(('.c', '.cpp', '.h')))
    extra = {name for rel, text in files.items() if text for name in rules.steering(text, old.get(rel, ''), known)}
    banned = []
    if home:
        a, b = os.path.join(ref.out, 'lint_old.cpp'), os.path.join(ref.out, 'lint_new.cpp')
        workspace.write(a, stub)
        workspace.write(b, new)
        r = subprocess.run([ref.cfg.python, os.path.join(home, 'tools', 'steer_lint.py'), '--old', a, '--new', b, '--address', '0x%x' % ref.va], cwd=home,
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, env={**os.environ, 'XDK_DIR': ref.cfg.toolchain['xdk_dir']})
        os.remove(a)
        os.remove(b)
        banned = [l.strip()[:160] for l in r.stdout.splitlines() if re.match(r'\s*banned\b', l) and '__assume' not in l]
    return dict(banned=sorted(extra) + banned[:8], clean=not extra and not banned, tool=bool(home))


def settle(ref, full=True):
    out = dict(task=ref.task['id'], set=ref.task['set'], track=ref.track, toolset=ref.toolset, builds=ref.builds, minutes=round(ref.minutes(), 1),
               limits=ref.limits, solved=False, score=None, start=None, first=None)
    if ref.track == 'warm':
        out['start'] = ref.task.get('start')
    if ref.first:
        out['first'] = {k: ref.first[k] for k in ('lock', 'dist', 'sem')}
    if not ref.best:
        return dict(out, why='nothing that builds')
    _, r, files = ref.best
    out['score'] = {k: r[k] for k in ('lock', 'dist', 'sem', 'size', 'retail_size', 'retail_instructions')}
    for rel, text in files.items():
        if text is not None:
            ref.tree.put(rel, text)
    for rel in set(ref.tree.touched) - set(files):          # later changes that the best version does not have
        p = os.path.join(ref.reference, rel)
        if os.path.exists(p):
            ref.tree.put(rel, workspace.read(p))
    if r['match']:
        out['lint'] = lint(ref, files)
        if full:
            began = time.time()
            game, error = whole_game(ref, ref.tree.root)
            out['whole_game'] = game or dict(error=error)
            out['whole_game_seconds'] = round(time.time() - began)
            out['solved'] = bool(game and game['target'] and not game['lost'])
        else:
            out['solved'] = True
        out['clean'] = bool(out['solved'] and (out['lint'] is None or out['lint']['clean']))
    return out
