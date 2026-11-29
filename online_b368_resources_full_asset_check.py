"""Run the original asset checks and strict member check on a worker-local APK."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile


def main(work):
    repo = work/'receiver'
    apk, = (repo/'app/build/outputs/apk/standard/release').glob('*-unsigned.apk')
    with zipfile.ZipFile(apk) as z:
        names = [x.filename for x in z.infolist()]
        folded = {x.rstrip('/').casefold() for x in names}
        print(f'B368_RESOURCE_ZIP_COUNTS={len(names)}:{len(names)-len(set(names))}:{len(names)-len(folded)}', flush=True)
    with apk.open('rb') as f:
        pin = hashlib.file_digest(f,'sha256').hexdigest()
    ok = True
    for label, args in (
        ('MANAGED', ['tools/verify-apk-managed-assets.py', apk]),
        ('NOTICES', ['tools/verify-third-party-apk.py', apk, '--output', work/'notices.json']),
        ('MEMBERS', [work/'check_members.py', '--repo', repo, '--apk', apk]),
    ):
        r = subprocess.run([sys.executable, '-sB', *args], cwd=repo, capture_output=True, timeout=120)
        print(f'B368_RESOURCE_{label}_EXIT={r.returncode}', flush=True)
        ok &= r.returncode == 0
        if r.returncode:
            text = r.stdout + r.stderr
            for marker in ('APK_GENERATED_ASSETS_MISSING','MANAGED_ASSET_SOURCE_MISSING','APK_MANAGED_ASSET_DIGEST',
                           'APK_MANAGED_ASSET_MISSING','THIRD_PARTY_NOTICES_STALE','APK_LICENSE_BYTES',
                           'APK_THIRD_PARTY_RUNTIME_CHANGED','DUPLICATE_OR_CASE_COLLISION','MEMBER_DIGEST'):
                if marker.encode() in text:
                    print(f'B368_RESOURCE_{label}_REASON={marker}', flush=True)
            continue
        if label == 'MANAGED':
            report = json.loads(r.stdout.splitlines()[0]); print('B368_RESOURCE_MANAGED_COUNTS='+str(report['managedMembers'])+':'+str(report['generatedReferences']),flush=True)
        elif label == 'NOTICES':
            report = json.loads((work/'notices.json').read_bytes()); item, = report['apks']
            assert item['sha256'] == pin
            print(f'B368_RESOURCE_NPM_ROWS={len(report["shippedPackageRecords"])}', flush=True)
        else:
            report = json.loads(r.stdout); assert report['apkSha256'] == pin and report['byteChecks'] == 16
            print('B368_RESOURCE_PINNED_MEMBERS=16',flush=True)
    return 0 if ok else 1


if __name__ == '__main__':
    assert __debug__ and len(sys.argv) == 2
    sys.exit(main(Path(sys.argv[1])))
