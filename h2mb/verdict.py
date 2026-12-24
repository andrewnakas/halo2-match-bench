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
    """The project's own first pass for forms that steer the compiler (tools/steer_lint.py)."""
    tool = os.path.join(ref.reference, 'tools', 'steer_lint.py')
    new = files.get(ref.cut.source)
    if not new or not os.path.exists(tool):
        return None
    a, b = os.path.join(ref.out, 'lint_old.cpp'), os.path.join(ref.out, 'lint_new.cpp')
    stub = re.sub(r'/\* TASK 0x.*?\*/', '// @retail 0x%x\n%s\n{\n}\n' % (ref.va, ref.cut.signature), ref.cut.hole, flags=re.S) if ref.track == 'cold' else ref.cut.start
    workspace.write(a, stub)
    workspace.write(b, new)
    r = subprocess.run([ref.cfg.python, tool, '--old', a, '--new', b, '--address', '0x%x' % ref.va], cwd=ref.reference, capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, env={**os.environ, 'XDK_DIR': ref.cfg.toolchain['xdk_dir']})
    os.remove(a)
    os.remove(b)
    text = r.stdout
    extra = rules.steering(new, stub)
    banned = [l.strip()[:160] for l in text.splitlines() if re.match(r'\s*banned\b', l) and '__assume' not in l]
    return dict(banned=sorted(set(extra)) + banned[:8], clean=not extra and not banned)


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
