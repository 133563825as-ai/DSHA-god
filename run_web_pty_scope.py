"""Run six original lifecycle methods using same-job inputs; diagnostic only."""
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import time
import subprocess as sp
import sys

from online_b368_jvm_x64_fixture import check as check_x64
from web_pty_scope import CASE_GROUPS, inspect

p, gradle, commit, tree, *opts = sys.argv[1:]
p = Path(p)
repo = p/'receiver'
assert __debug__ and os.getuid() != 0 and socket.if_nameindex() == [(1, 'lo')]
assert 'NoNewPrivs:\t1\n' in Path('/proc/self/status').read_text()
assert p.resolve() == p and list((repo/'app/build').iterdir()) == [repo/'app/build/test-runtimes']

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def git(*args):
    return sp.check_output(['git','--no-replace-objects','--no-optional-locks',*args],cwd=repo,timeout=25)


assert git('rev-parse','HEAD','HEAD^{tree}').decode().split() == [commit,tree]
assert not git('status','--porcelain=v1','--untracked-files=all') and not git('remote')
fixture=check_x64(p,False)
os.environ['DSHA_TEST_RUNTIME']=fixture['raw']
os.environ['DSHA_TEST_MANAGED_RUNTIME']=fixture['managed']

def phase(name, args):
    log=p/('full-'+name+'.log')
    with log.open('xb') as output:
        run=sp.run(args,cwd=repo,stdout=output,stderr=sp.STDOUT,timeout=400)
    print(f'B368_FULL_JVM_PHASE={name}:{run.returncode}:{digest(log)}',flush=True)
    if run.returncode:
        b=log.read_bytes()
        codes=sorted(set(re.findall(rb'UNIT_[A-Z0-9_]{3,65}',b)))
        for code in codes[:8]:
            print('B368_FULL_JVM_CONTRACT_CODE='+code.decode('ascii'),flush=True)
        raise SystemExit(run.returncode)


py=[sys.executable,'-sB']
phase('robo-check',py+['tools/prepare-robolectric-sdks.py','--check','--dir',p/'robo'])
for name in ('rustc','cargo','rust-std'):
    prefix=f'{name}-1.100.0-x86_64-unknown-linux-gnu'
    phase('unpack-'+name,['tar','-xJf',p/'components'/(prefix+'.tar.xz'),'-C',p/'components'])
    phase('install-'+name,['bash',p/'components'/prefix/'install.sh','--prefix='+str(p/'rust-prefix'),'--disable-ldconfig'])
lib=p/'native/libdsha_rs.so'
receipt=p/'host-rust.json'
phase('rust-build',py+['tools/rust/build.py','--host','--expect-lock','--commit',commit,'--jobs','1','--out',lib.parent,'--receipt',receipt])
locked=json.loads(receipt.read_bytes()); pin=digest(lib)
assert (locked['commit'],locked['runId'],locked['runAttempt'])==(commit,os.environ['GITHUB_RUN_ID'],os.environ['GITHUB_RUN_ATTEMPT'])
assert locked['expectation']==dict(status='PASS',target='x86_64-unknown-linux-gnu',size=369128,sha256=pin)
assert lib.stat().st_size==369128 and pin=='10c11bae9ab38b0b8ac4655c0d1c4f6e87cfdc78b1fd7349ebef25718b2adfeb'
phase('rust-abi',py+['tools/check-rust-boundaries.py','--artifact',lib])
assert 'DSHA_UNIT_TEST_STATE' not in os.environ
os.environ['DSHA_ROBOLECTRIC_DEPENDENCY_DIR']=str(p/'robo')
assert not any(x in opts for x in ('-x','--tests','--dry-run','--continue'))
projection=p/'mirror_repository_projection.init.gradle'
assert digest(projection)=='9e7154bfa568d41e118a16cf31a515bcdc7dc1abf7d50f5739eba3908268aaca'
methods=[owner+'.'+name for owner, names in CASE_GROUPS.items() for name in names]
assert len(methods)==len(set(methods))==6
os.environ['DSHA_WEB_PTY_METHODS']=json.dumps(methods)
reports=repo/'app/build/test-results/testStandardDebugUnitTest'
assert not reports.exists()
cmd=py+[p/'online_b368_compile_monitor.py',p,gradle,*opts,'--offline','--rerun-tasks',
        '--project-cache-dir',p/'web-pty-cache','-I',projection,'-I',p/'web_pty_scope.init.gradle',
        '-Pdsha.sourceOnlyTests=false','-Pdsha.rust.required=true','-Pdsha.rust.hostLib='+str(lib),
        'verifyDshaBuildConventions',':app:testStandardDebugUnitTest']
for method in methods:cmd+=['--tests',method]
began=time.time_ns()
rc=sp.run(cmd,cwd=repo).returncode
print(f'DSHA_WEB_PTY_GRADLE_EXIT={rc}',flush=True)
assert check_x64(p,False)==fixture and digest(lib)==pin
assert not any(x.suffix in {'.apk','.aab','.apks','.dex'} for x in (repo/'app/build').rglob('*'))
assert not git('status','--porcelain=v1','--untracked-files=all')
print('DSHA_WEB_PTY_INPUTS_RESEALED=PASS',flush=True)
if not reports.is_dir():
    assert rc!=0
    print('DSHA_WEB_PTY_JUNIT=NOT_REACHED',flush=True)
    raise SystemExit(rc)
log=p/'compile.log'
assert log.is_file() and log.stat().st_size<=16*2**20
assert log.read_bytes().splitlines().count(b'DSHA_WEB_PTY_SCOPE=EXACT_SIX')==1
result=inspect(reports,rc,began)
print('DSHA_WEB_PTY_RESULT='+json.dumps(result,separators=(',', ':')),flush=True)
raise SystemExit(0 if result['passed'] else rc or 1)
