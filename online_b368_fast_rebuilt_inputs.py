"""Read original fast tests against the freshly rebuilt same-candidate handoff."""
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess as sp
import sys

from online_b368_inputs import C, T, digest, git

p = Path(sys.argv[1])
repo = p/'receiver'
assert __debug__ and p.resolve() == p and os.getuid() != 0 and socket.if_nameindex() == [(1, 'lo')]
status = Path('/proc/self/status').read_text()
assert 'NoNewPrivs:\t1\n' in status and 'CapEff:\t0000000000000000\n' in status
manifest = p/'handoff/handoff.json'
manifest_pin = digest(manifest)
expected = json.loads(manifest.read_bytes())
assert expected['commit'] == C and len(expected['files']) == 14


def verify_input_bytes():
    assert git(repo, 'rev-parse', 'HEAD', 'HEAD^{tree}').decode().split() == [C, T]
    assert not git(repo, 'status', '--porcelain=v1', '--untracked-files=all') and not git(repo, 'remote')
    assert digest(manifest) == manifest_pin
    for row in expected['files']:
        path = repo/row['path']
        assert path.is_relative_to(repo) and path.resolve(strict=True) == path and path.is_file()
        node = path.stat()
        assert node.st_size == row['bytes'] and digest(path) == row['sha256']
        assert bool(node.st_mode & 0o111) == row['executable'] and stat.S_ISREG(node.st_mode)


verify_input_bytes()
labels = {'test-runtime-input-contract.py', 'test-runtime-descriptor-inputs.py',
          'test-runtime-descriptor-source.py', 'test-dsh-runtime-packaging.py',
          'test-proot-runtime-libs.py', 'test-third-party-notices.py', 'test-asset-deployment.py',
          'test-runtime-stable-patches.py'}
registered = json.loads((repo/'tools/host-tests.manifest.json').read_bytes())['tests']
rows = [r for r in registered if r['stage'] == 'fast' and Path(r['path']).name in labels]
assert len(rows) == len(labels) == 8 and all(r['requires'] == ['python39'] for r in rows)
paths = [r['path'] for r in rows]
out = p/'fast-rebuilt'
with (p/'fast-rebuilt.log').open('xb') as log:
    run = sp.run([sys.executable, '-sB', 'tools/run-host-tests.py', '--stage', 'fast', '--output', out,
                  *sum((['--only', Path(name).name] for name in paths), [])], cwd=repo,
                 stdout=log, stderr=sp.STDOUT, timeout=240)
report = json.loads((out/'manifest.json').read_bytes())
assert report['requestedStage'] == 'fast' and report['runtimeFixtureVerification'] == []
assert [r['path'] for r in report['tests']] == paths
verify_input_bytes()
assert not (repo/'app/build').exists()
results = []
for row in report['tests']:
    name = Path(row['path']).name
    data = (out/(name+'.log')).read_bytes()
    assert hashlib.sha256(data).hexdigest() == row['logSha256']
    code = row.get('exitCode', -1)
    assert type(code) is int and -128 <= code <= 255 and row['status'] in {'PASS', 'FAILED', 'TIMEOUT'}
    assert (code == 0) == (row['status'] == 'PASS')
    results.append(code)
    print(f'B368_FAST_CASE={name}:{row["status"]}:{code}:{row["logSha256"]}', flush=True)
    for kind, method in sorted(set(re.findall(rb'(?m)^(FAIL|ERROR): (test_[A-Za-z0-9_]{1,100})(?= \()', data))):
        print(f'B368_FAST_FAILURE={name}:{kind.decode()}:{method.decode()}', flush=True)
assert (run.returncode == 0) == all(code == 0 for code in results) == (report['status'] == 'PASS_FOR_SELECTED_STAGES')
print(f'B368_FAST_REBUILT_COMPLETE={results.count(0)}:{len(results)-results.count(0)}', flush=True)
print('B368_FAST_REBUILT_RESEALED=14', flush=True)
