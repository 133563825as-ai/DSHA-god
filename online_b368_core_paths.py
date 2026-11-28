import hashlib
import os
from pathlib import Path
import re
import socket
import subprocess as sp
import sys

p, commit, tree = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
repo = p/'src'
assert __debug__ and p.resolve() == p and os.getuid() != 0 and socket.if_nameindex() == [(1, 'lo')]
status = Path('/proc/self/status').read_text()
assert 'NoNewPrivs:\t1\n' in status and 'CapEff:\t0000000000000000\n' in status

def git(*args):
    return sp.check_output(['/usr/bin/git','--no-replace-objects','--no-optional-locks',*args], cwd=repo, timeout=20)

assert git('rev-parse','HEAD','HEAD^{tree}').decode().split() == [commit,tree]
assert not git('status','--porcelain=v1','--untracked-files=all') and not git('remote')
run = sp.run([sys.executable,'-sB','tools/test-core-boundaries.py'], cwd=repo,
             stdout=sp.PIPE,stderr=sp.STDOUT,timeout=90)
print(f'B368_CORE_BOUNDARY_EXIT={run.returncode}',flush=True)
print('B368_CORE_BOUNDARY_LOG_SHA256='+hashlib.sha256(run.stdout).hexdigest(),flush=True)
run.check_returncode()
assert re.search(rb'(?m)^Ran 25 tests in ',run.stdout) and re.search(rb'(?m)^OK\s*$',run.stdout)
assert not git('status','--porcelain=v1','--untracked-files=all') and not (repo/'app/build').exists()
print('B368_CORE_BOUNDARY_TESTS=25',flush=True)
