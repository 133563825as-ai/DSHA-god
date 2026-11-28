"""Read only the rebuilt runtime archive and report bounded declaration checks."""
import hashlib
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tarfile

from online_b368_inputs import C, T, RUNTIME, digest, git


def main(p):
    assert __debug__ and p.resolve() == p and os.getuid() != 0 and socket.if_nameindex() == [(1, 'lo')]
    status = Path('/proc/self/status').read_text()
    assert 'NoNewPrivs:\t1\n' in status and 'CapEff:\t0000000000000000\n' in status
    repo = p/'receiver'
    manifest = p/'handoff/handoff.json'
    before = digest(manifest)
    rows = json.loads(manifest.read_bytes())
    assert rows['commit'] == C and len(rows['files']) == 14

    def reseal():
        assert git(repo,'rev-parse','HEAD','HEAD^{tree}').decode().split()==[C,T]
        assert not git(repo,'status','--porcelain=v1','--untracked-files=all') and not git(repo,'remote')
        assert digest(manifest)==before
        for row in rows['files']:
            f=repo/row['path']; assert f.is_relative_to(repo) and f.resolve(strict=True)==f
            info=f.stat()
            assert stat.S_ISREG(info.st_mode) and info.st_size==row['bytes'] and digest(f)==row['sha256']
            assert bool(info.st_mode & 0o111)==row['executable']

    reseal()
    arc=repo/'app/src/main/assets/dsh-runtime.bin'
    assert arc.stat().st_size==131_056_363 and digest(arc)==RUNTIME
    output=p/'original-notice-check.json'
    with (p/'original-notice-check.log').open('xb') as log:
        child=subprocess.run([sys.executable,'-sB','tools/check-third-party-notices.py','--archive',arc,'--output',output],
                             cwd=repo,stdout=log,stderr=subprocess.STDOUT,timeout=180)
    print(f'B368_NOTICE_EXIT={child.returncode}',flush=True)
    child.check_returncode()
    data=json.loads(output.read_bytes())
    assert len(data['nativeMembers'])==14 and data['rustVendor']['crates']==16
    assert data['legalOrigin']=='unknown_for_unproven_originals'
    packages=data['actualPackageDeclarations']; assert 1<=len(packages)<=1000
    assert len({r['path'] for r in packages})==len(packages)
    for name,version,license_ in [('sharp','0.35.5','Apache-2.0'),
                                  ('@img/sharp-linux-arm64','0.35.5','Apache-2.0'),
                                  ('@img/sharp-libvips-linux-arm64','1.3.4','LGPL-3.0-or-later')]:
        row,=[r for r in packages if r['name']==name]
        assert (row['version'],row['declaredLicense'])==(version,license_)
    expected=json.loads((p/'sharp-members.json').read_bytes())
    assert len(expected)==7
    found={}
    with tarfile.open(arc,'r|gz') as archive:
        for item in archive:
            if item.name not in expected:
                continue
            assert item.name not in found and item.isfile() and item.size==expected[item.name]['bytes']
            with archive.extractfile(item) as stream:
                pin=hashlib.file_digest(stream,'sha256').hexdigest()
            assert pin==expected[item.name]['sha256']
            found[item.name]=pin
    assert set(found)==set(expected)
    reseal()
    assert not (repo/'app/build').exists()
    print(f'B368_NOTICE_ARCHIVE={arc.stat().st_size}:{RUNTIME}',flush=True)
    print(f'B368_NOTICE_COUNTS=14:{len(packages)}:16',flush=True)
    print(f'B368_NOTICE_REPORT_SHA256={digest(output)}',flush=True)
    for index,path in enumerate(sorted(found),1):
        print(f'B368_NOTICE_SHARP_MEMBER={index}:{expected[path]["bytes"]}:{found[path]}',flush=True)
    print('B368_NOTICE_INPUT_RESEAL=14',flush=True)
    print('B368_REDISTRIBUTION_CLEARED=false',flush=True)


if __name__=='__main__':
    main(Path(sys.argv[1]))
