"""Loads the decompilation project's own tools (tools/build.py, check.py, reduced.py ..) from the reference tree and adapts
them to a machine without the Xbox SDK, when bench.toml names substitute folders. With the real SDK nothing is patched.

    [toolchain]
    xdk_dir       the folder with bin/, include/ and lib/ (the SDK's xbox folder, or a substitute)
    substitute    true when it is not the real SDK: unresolved library calls are allowed
    d3d_sources   folders of substitute bodies for the inlined graphics library (optional)
    pin_sources   .cpp files that fix the calling conventions of compiler helpers (optional): name.cpp, or name_noeh.cpp to
                  build without /GX

Run as a module it is the command line the referee uses:  python -m h2mb.upstream {full,check} CONFIG [jobs]"""
import glob
import hashlib
import importlib
import json
import os
import sys


def load(tree, tc):
    os.environ['XDK_DIR'] = tc['xdk_dir']
    os.environ.setdefault('HALO2_TOOL_TIMEOUT', '1500')
    if tc.get('retail_xbe'):
        os.environ['RETAIL_XBE'] = tc['retail_xbe']
    sys.path.insert(0, os.path.join(tree, 'tools'))
    os.chdir(tree)
    build = importlib.import_module('build')
    if tc.get('substitute'):
        _patch(build, tree, tc)
    return build


def _stale(out, src):
    return not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(src)


def _patch(build, tree, tc):
    xdk = tc['xdk_dir']
    have = set(os.listdir(os.path.join(xdk, 'lib'))) if os.path.isdir(os.path.join(xdk, 'lib')) else set()
    build.LIBRARIES[:] = [n for n in build.LIBRARIES if n in have]
    run = build.run_tool
    folders = tc.get('d3d_sources') or []
    pins = tc.get('pin_sources') or []
    bodies = os.path.join(tree, 'build', 'sd3d')

    def d3d_objects(root, xdk_dir, **options):
        os.makedirs(bodies, exist_ok=True)
        out = []
        for folder in folders:
            for src in sorted(glob.glob(os.path.join(folder, '*.cpp'))):
                obj = os.path.join(bodies, os.path.basename(src)[:-4] + '.obj')
                if _stale(obj, src):
                    run('CL.Exe', ['/c', '/GL', '/O2', build.tool_arg(src), '/Fo' + build.tool_arg(obj)], root, xdk_dir, **options)
                out.append(obj)
        return out

    def run_tool(tool, args, cwd, xdk_dir, **options):
        if tool.lower().startswith('link'):
            if not any(a.startswith('/FORCE') for a in args):
                args = ['/FORCE:UNRESOLVED', *args]
            at = next((i for i, a in enumerate(args) if a.startswith('@')), None)
            extra = []
            for src in pins if at is not None else []:
                obj = os.path.join(tree, 'build', 'pin_' + os.path.basename(src)[:-4] + '.obj')
                if _stale(obj, src):
                    flags = ['/c', '/O2', *([] if '_noeh' in src else ['/GX']), '/GL-']
                    run('CL.Exe', [*flags, build.tool_arg(src), '/Fo' + build.tool_arg(obj)], cwd, xdk_dir)
                extra.append(build.tool_arg(obj))
            if extra:
                args = [*args[:at + 1], *extra, *args[at + 1:]]
        return run(tool, args, cwd, xdk_dir, **options)

    build.d3d_objects = d3d_objects
    build.run_tool = run_tool


def fingerprint(tc):
    """What the reference build depends on besides the sources."""
    h = hashlib.sha1(json.dumps(tc, sort_keys=True).encode())
    for folder in [os.path.join(tc['xdk_dir'], 'include'), *(tc.get('d3d_sources') or [])]:
        for f in sorted(glob.glob(os.path.join(folder, '*'))):
            if os.path.isfile(f):
                h.update(f.encode() + open(f, 'rb').read())
    return h.hexdigest()[:16]


def main(argv):
    what, spec = argv[0], json.load(open(argv[1]))
    tree, tc = spec['tree'], spec['toolchain']
    build = load(tree, tc)
    if what == 'full':
        jobs = int(argv[2]) if len(argv) > 2 else 3
        print(build.build(tree, tc['xdk_dir'], jobs=jobs), flush=True)
        return 0
    if what == 'check':
        check = importlib.import_module('check')
        sys.argv = ['check.py', '--no-build']
        return check.main()
    raise SystemExit('full or check')


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
