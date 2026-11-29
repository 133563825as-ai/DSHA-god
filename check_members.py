"""Supplementary b368 byte-only APK checks; no identity, signature, provenance or distribution verdict."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess
import sys
import zipfile

COMMIT = '382f42032b1ef4e3aacc996b4ecf8c844158643b'
TREE = '887ce301ebe075dd25f6c99a8928ef4ae3dae57e'
DESCRIPTOR_SHA256 = 'd81d53a901eb819691ac729411b2f7f7bd8763a352b4d6caee0225defeacf6ea'
NATIVE_DIR = 'app/src/main/jniLibs/arm64-v8a/'
TEXT = {
    'libandroid-shmem-0.7-LICENSE.txt': '0dd43abe17196b0224cb0b159819af798cd508a82a21e5870126fff4e899a7eb',
    'proroot-1.2.8-LICENSE.txt': '0576d93d18783c1dd677c1d412757a20a3098a2585590b760e444201a3ff565e',
}


def need(value, message):
    if not value:
        raise ValueError(message)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def manifest(repo):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1', GIT_OPTIONAL_LOCKS='0', GIT_NO_LAZY_FETCH='1')

    def git(*args):
        return subprocess.check_output(['git', '--no-replace-objects', '-C', str(repo), *args], env=env, timeout=15)

    def blob(name):
        return git('cat-file', 'blob', COMMIT + ':' + name)

    need(git('rev-parse', COMMIT+'^{tree}').decode().strip() == TREE, 'GIT_TREE')
    rows = git('ls-tree', '-rz', COMMIT, '--', NATIVE_DIR).decode().split('\0')[:-1]
    descriptor = blob('app/src/main/assets/runtime-descriptor.json')
    need(sha(descriptor) == DESCRIPTOR_SHA256, 'GIT_DESCRIPTOR_HASH')
    descriptors = json.loads(descriptor)['launcherInputs']
    pins = {name: value for name, value in descriptors.items() if name.startswith(NATIVE_DIR)}
    need(len(rows) == len(pins) == 14, 'NATIVE_COUNT')
    result = {}
    for row in rows:
        attrs, name = row.split('\t', 1)
        leaf = name.removeprefix(NATIVE_DIR)
        need(attrs.split()[:2] in (['100644', 'blob'], ['100755', 'blob']) and name in pins and
             name == NATIVE_DIR+leaf and '/' not in leaf and leaf.endswith('.so'), 'NATIVE_SOURCE_PATH')
        data = blob(name)
        need(sha(data) == pins[name], 'DESCRIPTOR_NATIVE_HASH:'+leaf)
        result['lib/arm64-v8a/'+leaf] = dict(bytes=len(data), sha256=sha(data))
    for filename, pin in TEXT.items():
        name = 'assets/licenses/'+filename
        data = blob('app/src/main/'+name)
        need(sha(data) == pin, 'NOTICE_SOURCE_HASH:'+filename)
        result[name] = dict(bytes=len(data), sha256=pin)
    return result


def check(apk, expected):
    supplied = apk.lstat()
    need(stat.S_ISREG(supplied.st_mode) and not (getattr(supplied, 'st_file_attributes', 0) & 0x400), 'NOT_REGULAR_ARCHIVE')
    with apk.open('rb') as f:
        identity_before = os.fstat(f.fileno())
        need(stat.S_ISREG(identity_before.st_mode) and os.path.samestat(supplied, identity_before), 'ARCHIVE_REPLACED')
        with zipfile.ZipFile(f) as z:
            entries = {}
            folded = set()
            for row in z.infolist():
                name = row.filename
                parts = name.rstrip('/').split('/')
                need(name == row.orig_filename and name and not name.startswith('/') and '\\' not in name and
                     not any(x in ('', '.', '..') for x in parts) and not PurePosixPath(name).is_absolute(), 'UNSAFE_ZIP_NAME')
                need(parts[0].casefold() != 'lib' or parts[0] == 'lib', 'NATIVE_DIRECTORY_CASE:'+name)
                key = name.rstrip('/').casefold()
                need(key not in folded, 'DUPLICATE_OR_CASE_COLLISION:'+name)
                folded.add(key)
                entries[name] = row
            file_paths = {n.casefold() for n, row in entries.items() if not row.is_dir()}
            for name in entries:
                parts = name.rstrip('/').split('/')
                need(all('/'.join(parts[:i]).casefold() not in file_paths for i in range(1, len(parts))),
                     'ZIP_FILE_DIRECTORY_COLLISION:'+name)
            lib_files = {n for n, r in entries.items() if n.startswith('lib/') and not r.is_dir()}
            need(lib_files == {n for n in expected if n.startswith('lib/')}, 'EXACT_NATIVE_MEMBERS')
            for name, pin in expected.items():
                need(name in entries, 'MISSING:'+name)
                row = entries[name]
                kind = stat.S_IFMT(row.external_attr >> 16) if row.create_system == 3 else 0
                need(not row.is_dir() and kind in (0, stat.S_IFREG) and not row.flag_bits & 1, 'MEMBER_TYPE:'+name)
                need(row.file_size == pin['bytes'], 'MEMBER_SIZE:'+name)
                with z.open(row) as member:
                    need(hashlib.file_digest(member, 'sha256').hexdigest() == pin['sha256'], 'MEMBER_DIGEST:'+name)
        f.seek(0)
        apk_sha = hashlib.file_digest(f, 'sha256').hexdigest()
        identity_after = os.fstat(f.fileno())
        need(os.path.samestat(apk.lstat(), identity_after) and
             (identity_before.st_size, identity_before.st_mtime_ns, identity_before.st_ctime_ns) ==
             (identity_after.st_size, identity_after.st_mtime_ns, identity_after.st_ctime_ns), 'ARCHIVE_CHANGED')
    return dict(scope='ZIP_MEMBER_BYTES_ONLY', apkSha256=apk_sha, apkBytes=identity_before.st_size,
                byteChecks=len(expected), identityVerified=False, signatureVerified=False, redistributionCleared=False,
                admission=False)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', type=Path, required=True, help='trusted local Git mirror')
    p.add_argument('--apk', type=Path, help='only a current prepared APK on immutable input; never opens a historical package by default')
    a = p.parse_args()
    try:
        expected = manifest(a.repo)
        report = dict(commit=COMMIT, tree=TREE, members=expected)
        report.update(check(a.apk, expected) if a.apk else dict(scope='GIT_REFERENCE_ONLY', apkOpened=False, admission=False))
        print(json.dumps(report, indent=2))
    except (ValueError, OSError, subprocess.SubprocessError, zipfile.BadZipFile) as e:
        p.exit(2, f'B368_MEMBER_CHECK_REJECTED:{e}\n')


if __name__ == '__main__':
    sys.exit(main())
