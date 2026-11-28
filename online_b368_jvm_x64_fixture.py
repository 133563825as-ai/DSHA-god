"""Build and validate the original x64 JVM runtime fixture without test or device execution."""
import json
import os
from pathlib import Path
import socket
import subprocess as sp
import sys

from online_b368_inputs import C, T, RUNTIME, LOCK, digest, expected, git


def check(p, build):
    assert __debug__ and os.getuid() != 0 and socket.if_nameindex() == [(1, 'lo')]
    status = Path('/proc/self/status').read_text()
    assert 'NoNewPrivs:\t1\n' in status and 'CapEff:\t0000000000000000\n' in status
    repo = p/'receiver'
    assert git(repo, 'rev-parse', 'HEAD', 'HEAD^{tree}').decode().split() == [C, T]
    assert not git(repo, 'status', '--porcelain=v1', '--untracked-files=all') and not git(repo, 'remote')
    store = repo/'app/build/test-runtimes'
    lock = repo/LOCK
    node = p/'node-v24.19.0-linux-x64/bin/node'
    npm = node.parent.parent/'lib/node_modules/npm/bin/npm-cli.js'
    if build:
        assert not (repo/'app/build').exists()
        assert sp.check_output([node, npm, '--version'], timeout=10).strip() == b'11.17.0'
        seed = json.loads(sp.check_output([node, p/'seed.cjs', lock, p/'x64/sri', p/'x64-npm', npm], timeout=120))
        assert (seed['count'], seed['bytes'], len(seed['missing']), seed['lockSha256']) == (668, 153584072, 82, digest(lock))
        with (p/'x64-install.log').open('xb') as log:
            sp.run([sys.executable, '-sB', 'tools/prepare-test-runtime.py', '--platform', 'host',
                    '--cache', p/'x64-npm', '--offline'], cwd=repo, stdout=log,
                   stderr=sp.STDOUT, check=True, timeout=360)
    sys.path.insert(0, str(repo/'tools'))
    from runtime_fixture_proof import validate
    pointer = store/'current.json'
    assert pointer.is_file() and pointer.resolve() == pointer
    ptr = json.loads(pointer.read_bytes())
    assert ptr['platform'] == {'os': 'linux', 'cpu': 'x64'} and ptr['archiveCurrent'] is True
    want = expected(repo, 'x64')
    assert len(want) == 682
    rows = {'pointer': digest(pointer)}
    for kind in ('raw', 'managed'):
        root = Path(ptr[kind]); assert root.resolve() == root and root.is_relative_to(store)
        mark = root/'dsha-test-runtime.json'; proof = json.loads(mark.read_bytes())
        assert proof['kind'] == kind and proof['archiveCurrent'] is True and proof['archiveSha256'] == RUNTIME
        assert proof['platform'] == ptr['platform'] and proof['lockSha256'] == digest(lock) == digest(root/'package-lock.json')
        installed = json.loads((root/'node_modules/.package-lock.json').read_bytes())['packages']
        assert installed.keys() == want.keys()
        for key, value in installed.items():
            assert all(value[k] == want[key][k] for k in ('version', 'integrity', 'resolved'))
            assert value['version'] == json.loads((root/key/'package.json').read_bytes())['version']
        content = validate(root, proof)
        assert content == proof['contentProof']
        rows[kind] = [digest(mark), content['digest']]
    seal = p/'jvm-x64-seal.json'
    if build:
        assert list((repo/'app/build').iterdir()) == [store]
        with seal.open('x', encoding='utf8') as out:
            json.dump(rows, out)
        for kind in ('raw', 'managed'):
            print(f'B368_JVM_X64_FIXTURE={kind}:682:{rows[kind][1]}', flush=True)
    else:
        assert json.loads(seal.read_bytes()) == rows
    return ptr


if __name__ == '__main__':
    assert len(sys.argv) == 2
    check(Path(sys.argv[1]), True)
