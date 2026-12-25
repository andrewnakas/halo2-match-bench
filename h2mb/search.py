"""A search without a model: thousands of small changes to a version of the function, tried by the compiler. Needs the permuters of the machine's own
tool folder, named in bench.toml:

    [tools]
    qd = "~/tools/qd/qd.py"        # for the game's functions: link-time code generation, many copies in one link
    h2m = "~/tools/h2m.py"         # its `search` for the physics library: one object at a time

run() returns the best versions as whole source files, best first. The caller measures them again with the judge."""
import glob
import json
import os
import re
import shutil
import subprocess
import tempfile


def available(cfg, task):
    return os.path.exists(os.path.expanduser(cfg.tools.get('qd' if task['set'] == 'game' else 'h2m', '')))


def run(ref, start, minutes, keep=5):
    """start: the path of a whole source file. Returns (paths of the best versions, a line about the search)."""
    room = tempfile.mkdtemp(prefix='h2mb-search-')
    try:
        return (_game if ref.task['set'] == 'game' else _object)(ref, start, minutes, keep, room)
    finally:
        shutil.rmtree(room, ignore_errors=True)


def _env(ref):
    from . import backend
    return {**backend._env(ref), 'JRT': ref.tree.root}


def _game(ref, start, minutes, keep, room):
    cfg, name = ref.cfg, 'h2mb-qd-' + os.path.basename(ref.tree.root)
    env = {**_env(ref), 'QD_WORK': room, 'QD_NAME': name}
    tool, out = os.path.expanduser(cfg.tools['qd']), os.path.join(room, 'out')
    try:
        r = subprocess.run([cfg.python, tool, ref.task['id'], start, '--out', out, '--minutes', str(minutes), '--budget', '1000000', '--drain', '2', '--stop-on-match'],
                           cwd=room, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60 * minutes + 1500)
        said = r.stdout + r.stderr[-800:]
    except subprocess.TimeoutExpired as e:
        said = 'the search did not end in time ' + str(e)[:200]
    for s in 'abc':                                        # its reduced images
        subprocess.run([cfg.python, os.path.expanduser(cfg.tools['h2m']), 'scratch', 'rm', '--scratch', '%s_%s' % (name, s)], cwd=ref.tree.root, env=env,
                       capture_output=True, stdin=subprocess.DEVNULL)
    n = re.search(r'stage-1 variants (\d+)', said)
    codes = re.search(r'stage-1 distinct codes (\d+)', said)
    found = sorted(glob.glob(out + '/match_*.cpp')) + [p for p in [out + '/best.cpp'] if os.path.exists(p)]
    try:
        elite = sorted(json.load(open(out + '/archive.json'))['archive'], key=lambda e: (e['s1d'], e['hunks']))
        found += [p for p in ('%s/t/elite_%d.cpp' % (out, e['id']) for e in elite[:10]) if os.path.exists(p)]
    except (OSError, ValueError, KeyError):
        pass
    paths = _collect(ref, found, keep)
    if not n:
        return paths, 'the search failed: ' + ' '.join(said.split())[-400:]
    return paths, '%s variants, %s different codes' % (format(int(n[1]), ','), format(int(codes[1]), ',') if codes else '?')


def _object(ref, start, minutes, keep, room):
    raise NotImplementedError


def _collect(ref, found, keep):
    folder = os.path.join(ref.work, 'search')
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    seen, paths = set(), []
    for p in found:
        t = open(p, encoding='latin1').read()
        if t not in seen and len(paths) < keep:
            seen.add(t)
            paths.append(os.path.join(folder, '%d.cpp' % (len(paths) + 1)))
            shutil.copyfile(p, paths[-1])
    return paths
