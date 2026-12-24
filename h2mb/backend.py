"""The compiler's own decisions, for the full toolset. Needs h2m with its back-end tracer (h2m trace, webs, whatif), named in
bench.toml:

    [tools]
    h2m = "~/h2m-backend-tools/h2m.py"
    h2m_env = { H2M_IMG_SD3D = "..." }     # what it needs beside H2M_ROOT, H2REPO, XDK_DIR and RETAIL_XBE

The tracer is a proxy around a copy of the user's own compiler. It is not part of this repository."""
import os
import re
import subprocess

WHATIF = 12
ALLOWED = ('trace', 'webs', 'whatif')       # not h2m's force: it writes raw values into the compiler, which runs outside the box


def _env(ref):
    """The tool keeps a reduced image per scratch name: each run has its own, like its build tree."""
    cfg = ref.cfg
    return {**os.environ, 'H2M_ROOT': ref.tree.root, 'H2REPO': ref.tree.root, 'XDK_DIR': cfg.toolchain['xdk_dir'], 'RETAIL_XBE': cfg.toolchain.get('retail_xbe', ''),
            **{k: os.path.expanduser(v) for k, v in (cfg.tools.get('h2m_env') or {}).items()}, 'H2M_SCRATCH': 'h2mb-' + os.path.basename(ref.tree.root)}


def forget(ref):
    """Removes the run's reduced image."""
    if getattr(ref, 'scratch', False):
        subprocess.run([ref.cfg.python, os.path.expanduser(ref.cfg.tools['h2m']), 'scratch', 'rm', '--scratch', _env(ref)['H2M_SCRATCH']], cwd=ref.tree.root,
                       env=_env(ref), capture_output=True, stdin=subprocess.DEVNULL, timeout=300)


def run(ref, command, path, options=''):
    cfg = ref.cfg
    if command not in ALLOWED:
        return 'command: one of ' + ', '.join(ALLOWED)
    words = str(options or '').split()
    if words and (command != 'whatif' or not all(re.fullmatch(r'--(kind|grep)', a) and re.fullmatch(r'[\w.,()|#@?$-]+', v) and not v.startswith('-')
                                                 for a, v in zip(words[::2], words[1::2] + [''] * (len(words) % 2)))):
        return 'options are for whatif only: --kind prio,pick,cut,flag,height,ready,alias and --grep NAME. It makes up to %d builds per call and '\
               'remembers them: call it again for the next ones' % WHATIF
    if command == 'whatif':
        words += ['--budget', str(WHATIF)]
    tool = os.path.expanduser(cfg.tools.get('h2m', ''))
    if not os.path.exists(tool):
        return 'The back-end tools are not set up on this machine.'
    where = [path, '--va', ref.task['id']] if command == 'trace' else [ref.task['id'], path]
    r = subprocess.run([*cfg.wrapper, cfg.python, tool, command, *where, *words], cwd=ref.tree.root,
                       env=_env(ref), capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=1800)
    ref.scratch = True
    out = (r.stdout + ('\n' + r.stderr[-1500:] if r.returncode else '')).replace(ref.tree.root, '/tree').replace(ref.work, '/work')
    return out[:40000]
