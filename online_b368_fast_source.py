"""Run the same ten registered source checks on Linux; print only counts and digests."""
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess as sp
import sys

p, commit, tree = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
repo = p / 'src'
assert __debug__ and p.resolve() == p and os.getuid() != 0 and socket.if_nameindex() == [(1, 'lo')]
status = Path('/proc/self/status').read_text()
assert 'NoNewPrivs:\t1\n' in status and 'CapEff:\t0000000000000000\n' in status

def git(*args):
    return sp.check_output(['/usr/bin/git', '--no-optional-locks', '--no-replace-objects', *args], cwd=repo, timeout=20)

assert git('rev-parse', 'HEAD', 'HEAD^{tree}').decode().split() == [commit, tree]
assert not git('status', '--porcelain=v1', '--untracked-files=all') and not git('remote')
labels = ('test-ci-toolchain.py', 'test-ui-language-catalog.py', 'test-sunset-ci-inputs.py',
          'test-runtime-descriptor-inputs.py', 'test-runtime-input-contract.py', 'test-core-boundaries.py',
          'test-ui-i18n.py', 'test-runtime-descriptor-source.py', 'test-release-identity.py', 'test-validation-inputs.py')
paths = ['tools/' + name for name in labels]
registered = json.loads((repo / 'tools/host-tests.manifest.json').read_bytes())['tests']
rows = [r for r in registered if r['stage'] == 'fast' and r['path'] in paths]
assert [r['path'] for r in rows] == paths and all(r['requires'] == ['python39'] for r in rows)
out = p / 'fast'
with (p / 'fast.log').open('xb') as log:
    run = sp.run([sys.executable, '-sB', 'tools/run-host-tests.py', '--stage', 'fast', '--output', out,
                  *sum((['--only', name] for name in labels), [])], cwd=repo, stdout=log, stderr=sp.STDOUT,
                 timeout=240)
report = json.loads((out / 'manifest.json').read_bytes())
assert report['requestedStage'] == 'fast' and report['runtimeFixtureVerification'] == []
assert [r['path'] for r in report['tests']] == paths
passing = 0
for row in report['tests']:
    label = Path(row['path']).name
    data = (out / (label + '.log')).read_bytes()
    assert hashlib.sha256(data).hexdigest() == row['logSha256']
    assert row['status'] in {'PASS', 'FAILED', 'TIMEOUT'}
    code = row.get('exitCode', -1)
    assert type(code) is int and -128 <= code <= 255 and (code == 0) == (row['status'] == 'PASS')
    passing += code == 0
    print(f'B368_FAST_CASE={label}:{row["status"]}:{code}:{row["logSha256"]}', flush=True)
    for kind, name in sorted(set(re.findall(rb'(?m)^(FAIL|ERROR): (test_[A-Za-z0-9_]{1,100})(?= \()', data))):
        print(f'B368_FAST_FAILURE={label}:{kind.decode()}:{name.decode()}', flush=True)
assert (run.returncode == 0) == (passing == len(paths)) == (report['status'] == 'PASS_FOR_SELECTED_STAGES')
assert not (repo / 'app/build').exists() and not git('status', '--porcelain=v1', '--untracked-files=all')
print(f'B368_FAST_COMPLETE={passing}:{len(paths) - passing}', flush=True)
"""A completed diagnostic may have red tests; it never emits a candidate admission."""
