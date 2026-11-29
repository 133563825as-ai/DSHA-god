"""Run the unchanged historical patch-chain test in direct archive mode."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def main(p, repo, raw):
    archive = p/'build212-runtime.bin'
    assert archive.is_file() and archive.resolve()==archive and archive.stat().st_size==127671447
    assert not os.environ.get('DSHA_PREVIOUS_RUNTIME_APK') and not os.environ.get('DSHA_PREVIOUS_RUNTIME_ARCHIVE')
    with (p/'history.log').open('xb') as log:
        r = subprocess.run([sys.executable,'-sB','tools/test-build193-patch-chain.py','--jdk',os.environ['JAVA_HOME'],
                            '--old-archive',archive], cwd=repo, env=dict(os.environ,DSHA_TEST_RUNTIME=raw),
                           stdout=log,stderr=subprocess.STDOUT,timeout=220)
    print(f'B368_HISTORY_TEST_EXIT={r.returncode}',flush=True)
    body=(p/'history.log').read_bytes()
    assert len(body)<4*2**20
    print(f'B368_HISTORY_LOG_SHA256={hashlib.sha256(body).hexdigest()}',flush=True)
    print('B368_HISTORY_NO_APK=true',flush=True)
    if r.returncode:
        for reason in ('OLD_212_ARCHIVE_IDENTITY','UNEXPECTED_BUILD212_MODULE_ABSENCE','BUILD212_ABSENCE_SET_MISMATCH',
                       'PINNED_212_MODULE_IDENTITY','UNKNOWN_OFFICIAL_SOURCE','RECIPE_PACKAGE_INTEGRITY',
                       'JAVA_COMPILE_FAILED','MISSING_JAVA_PREDECESSOR_RECEIPT','ALL_CURRENT_ACTIVE_MODULES_REQUIRED',
                       'PATCH_ANCHOR','RAW_RUNTIME_LOCK_IDENTITY','RAW_RUNTIME_GENERATION'):
            if re.search(rb'\b'+reason.encode()+rb'\b',body):print('B368_HISTORY_REASON='+reason,flush=True)
        return 1
    reports=list((repo/'app/build').glob('build193-java-chain-*/result.json')); assert len(reports)==1
    data=reports[0].read_bytes(); q=json.loads(data)
    assert q['historicalInput']=='actual build212 archive' and q['previousApkSha256'] is None and q['previousApkUrl'] is None
    assert q['previousBuild']==212 and q['previousArchiveSha256']=='a02cc5a42727238491ee36d4b0b46461d035dd6f8fca22580eb19d8456fbefc3'
    assert q['status']=='PASS' and q['exitCode']==0 and q['predecessorExecutionReceiptsComplete'] is True
    assert q['exactNewApkValidation'] is False and q['apkSha256'] is None and q['deviceValidation'] is False
    assert q['activeModuleCount']==len(q['modules'])>=30 and q['predecessorPartialVariants']>0
    print(f'B368_HISTORY_RESULT={q["activeModuleCount"]}:{q["predecessorPartialVariants"]}:{hashlib.sha256(data).hexdigest()}',flush=True)
    return 0


if __name__=='__main__':
    assert __debug__ and len(sys.argv)==4
    sys.exit(main(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3]))
