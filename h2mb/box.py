"""The locked box: commands of a model run in it with the workspace, the system's programs and nothing else. No network, no
other files of this machine, no way to the game file, the compiler or the known solutions."""
import os
import shutil
import subprocess
import time

CLIENT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'client')
LIMIT = 20000          # characters of output a command may return


def command(work, socket=None):
    bwrap = shutil.which('bwrap')
    if not bwrap:
        raise SystemExit('bubblewrap (bwrap) is needed: it keeps the model away from the solutions')
    a = [bwrap, '--unshare-all', '--die-with-parent', '--new-session', '--clearenv',
         '--setenv', 'PATH', '/opt/bench:/usr/bin:/bin', '--setenv', 'HOME', '/tmp', '--setenv', 'LANG', 'C.UTF-8', '--setenv', 'TERM', 'dumb',
         '--ro-bind', '/usr', '/usr', '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp', '--tmpfs', '/run', '--dir', '/etc']
    for p in ('/bin', '/sbin', '/lib', '/lib64', '/lib32'):
        if os.path.islink(p):
            a += ['--symlink', os.readlink(p), p]
        elif os.path.isdir(p):
            a += ['--ro-bind', p, p]
    for p in ('/etc/ld.so.cache', '/etc/alternatives'):
        if os.path.exists(p):
            a += ['--ro-bind', p, p]
    a += ['--ro-bind', CLIENT, '/opt/bench', '--bind', work, '/work', '--chdir', '/work']
    if socket:
        a += ['--bind', socket, '/run/bench.sock']
    return a


def run(work, text, timeout=120, socket=None):
    """Runs a shell command. Returns (exit status or None on a timeout, output)."""
    began = time.time()
    p = subprocess.Popen([*command(work, socket), 'bash', '-c', text], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT)
    try:
        out, _ = p.communicate(timeout=timeout)
        status = p.returncode
    except subprocess.TimeoutExpired:
        p.kill()
        out, _ = p.communicate()
        status = None
    s = out.decode('utf-8', 'replace')
    if len(s) > LIMIT:
        s = s[:LIMIT // 2] + '\n... %d characters cut ...\n' % (len(s) - LIMIT) + s[-LIMIT // 2:]
    if status is None:
        s += '\n(stopped after %d s)' % (time.time() - began)
    return status, s
