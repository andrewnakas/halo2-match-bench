"""The compiler's own decisions, for the full toolset. Needs h2m with its back-end tracer (h2m trace, webs, whatif, force), named in
bench.toml:

    [tools]
    h2m = "~/h2m-backend-tools/h2m.py"
    h2m_env = { H2M_IMG_SD3D = "..." }     # what it needs beside H2M_ROOT, H2REPO, XDK_DIR and RETAIL_XBE

The tracer is a proxy around a copy of the user's own compiler. It is not part of this repository."""
import os
import re
import subprocess

ALLOWED = ('trace', 'webs', 'whatif', 'force')


def run(ref, command, path, options=''):
    cfg = ref.cfg
    tool = os.path.expanduser(cfg.tools.get('h2m', ''))
    if not os.path.exists(tool):
        return 'The back-end tools are not set up on this machine.'
    if command not in ALLOWED:
        return 'command: one of ' + ', '.join(ALLOWED)
    words = str(options or '').split()
    if any(re.search(r'[/\\]|\.\.|^-o|^--out', w) for w in words):
        return 'options must not name files'
    env = {**os.environ, 'H2M_ROOT': ref.tree.root, 'H2REPO': ref.tree.root, 'XDK_DIR': cfg.toolchain['xdk_dir'], 'RETAIL_XBE': cfg.toolchain.get('retail_xbe', ''),
           'H2M_SCRATCH': 'bench', **{k: os.path.expanduser(v) for k, v in (cfg.tools.get('h2m_env') or {}).items()}}
    r = subprocess.run([*cfg.wrapper, cfg.python, tool, command, *([path, '--va', ref.task['id']] if command == 'trace' else [ref.task['id'], path]), *([options] if command == 'force' else words)], cwd=ref.tree.root, env=env, capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, timeout=1800)
    out = (r.stdout + ('\n' + r.stderr[-1500:] if r.returncode else '')).replace(ref.tree.root, '/tree').replace(ref.work, '/work')
    return out[:40000]
