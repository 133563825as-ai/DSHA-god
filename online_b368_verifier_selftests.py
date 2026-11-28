"""Run the original release guard self-tests; no build, signing or device work."""
import hashlib
import os
from pathlib import Path
import re
import socket
import subprocess as sp
import sys

p, c, t = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
repo = p/'src'
assert __debug__ and p.resolve() == p and os.getuid() != 0
assert socket.if_nameindex() == [(1, 'lo')]
status = Path('/proc/self/status').read_text()
assert 'NoNewPrivs:\t1\n' in status and 'CapEff:\t0000000000000000\n' in status
git = lambda *args: sp.check_output(['/usr/bin/git', '--no-optional-locks', '--no-replace-objects', *args], cwd=repo, timeout=20)
assert git('rev-parse', 'HEAD', 'HEAD^{tree}').decode().split() == [c, t]
assert not git('status', '--porcelain=v1', '--untracked-files=all') and not git('remote')
checks = {'identity': ('test-release-identity.py', 10),
          'admission': ('test-rebirth-candidate-admission.py', 6),
          'workflow': ('test-rebirth-unsigned-workflow.py', 7),
          'verifier': ('test-verify-rebirth-candidate.py', 47)}
for name, (path, count) in checks.items():
    log = p/(name+'.log')
    with log.open('xb') as output:
        run = sp.run([sys.executable, '-sB', 'tools/'+path], cwd=repo, stdout=output,
                     stderr=sp.STDOUT, timeout=90)
    data = log.read_bytes()
    print(f'B368_RELEASE_GUARD_CHECK={name}:{run.returncode}:{hashlib.sha256(data).hexdigest()}', flush=True)
    run.check_returncode()
    assert re.search(rb'(?m)^Ran '+str(count).encode()+rb' tests? in ', data) and re.search(rb'(?m)^OK\s*$', data)
    print(f'B368_RELEASE_GUARD_SELFTESTS={name}:{count}', flush=True)
assert not (repo/'app/build').exists()
assert not git('status', '--porcelain=v1', '--untracked-files=all')
print('B368_RELEASE_GUARD_SELFTEST=PASS', flush=True)
