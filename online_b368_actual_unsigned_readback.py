"""Inspect the worker-local unsigned APK; emit only bounded non-secret markers."""
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main(work):
    assert os.getuid() != 0 and socket.if_nameindex() == [(1, 'lo')]
    assert 'NoNewPrivs:\t1\n' in Path('/proc/self/status').read_text()
    repo = work / 'receiver'
    apks = list((repo / 'app/build/outputs/apk').rglob('*.apk'))
    print(f'B368_RELEASE_APK_COUNT={len(apks)}', flush=True)
    apk, = apks
    assert apk.parent == repo / 'app/build/outputs/apk/standard/release'
    assert apk.name.endswith('-unsigned.apk') and apk.is_file() and apk.resolve() == apk
    size, pin = apk.stat().st_size, digest(apk)
    assert size > 0
    print(f'B368_RELEASE_APK={size}:{pin}', flush=True)
    result = subprocess.run([sys.executable, '-sB', 'tools/verify-rebirth-candidate.py', '--apk', apk,
                             '--allow-unsigned', '--sdk', work / 'sdk', '--json'],
                            cwd=repo, capture_output=True, timeout=120)
    print(f'B368_RELEASE_VERIFY_EXIT={result.returncode}', flush=True)
    report = json.loads(result.stdout)
    if result.returncode:
        for row in report.get('checks', []):
            if row.get('ok') is not False:
                continue
            code = row.get('code')
            if isinstance(code, str) and re.fullmatch('[A-Z][A-Z_0-9]{2,64}', code):
                print(f'B368_RELEASE_VERIFY_REASON={code}', flush=True)
        return result.returncode
    assert report['exitCode'] == 0 and report['marker'] == 'UNSIGNED_NOT_FOR_INSTALLATION'
    assert report['signed'] is False and report['installable'] is False
    assert report['apk']['size'] == size and report['apk']['sha256'] == pin
    identity = report['identity']
    assert (identity['packageName'], identity['versionCode']) == ('dsh.android.client.rebirth', 368)
    check = subprocess.run([sys.executable, '-sB', 'tools/check-rust-native-apk.py', '--mode', 'off', '--apk', apk],
                           cwd=repo, capture_output=True, timeout=90)
    print(f'B368_RELEASE_RUST_OFF_EXIT={check.returncode}', flush=True)
    check.check_returncode()
    assert digest(apk) == pin
    print('B368_RELEASE_UNSIGNED_VERIFIED=true', flush=True)
    return 0


if __name__ == '__main__':
    assert __debug__ and len(sys.argv) == 2
    raise SystemExit(main(Path(sys.argv[1])))
