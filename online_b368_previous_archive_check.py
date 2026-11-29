"""Post-check the unchanged build212 direct-archive test for the pinned b368 source only."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

SOURCE = '382f42032b1ef4e3aacc996b4ecf8c844158643b'
TREE = '887ce301ebe075dd25f6c99a8928ef4ae3dae57e'
ARCHIVE = 'a02cc5a42727238491ee36d4b0b46461d035dd6f8fca22580eb19d8456fbefc3'
ARCHIVE_SIZE = 127671447
VERSION = '0.2.2-rc.1'
ABSENT = frozenset(('@deepseek-ai/dsh-tools/lib/pipeline.js',
                    '@deepseek-ai/dsh-official-bundles/lib/index.js',
                    '@deepseek-ai/dsh-client-ui-file-actions/lib/client.js'))
OLD_FRONTEND = '@deepseek-ai/dsh-web-frontend/dist/assets/index-BXV-oxvX.js'
LIMIT = 4 * 2**20
HEX = re.compile(r'[a-f0-9]{64}')


class Reject(ValueError):
    pass


def require(ok, code):
    if not ok:
        raise Reject(code)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def git(repo, *args):
    return subprocess.check_output(['git','--no-replace-objects','--no-optional-locks',
                                    '-C',repo,*args], timeout=20)


def frozen_profile(repo):
    require(git(repo,'rev-parse','HEAD','HEAD^{tree}').decode().split()==[SOURCE,TREE], 'SOURCE_BINDING')
    prefix='app/src/main/assets/'
    def blob(path):
        fixed=git(repo,'cat-file','blob',SOURCE+':'+path)
        require((repo/path).read_bytes()==fixed, 'SOURCE_INPUT_CHANGED')
        return fixed
    def read(label):
        return json.loads(blob(prefix+label))
    for path in ('tools/test-build193-patch-chain.py','tools/runtime_stable_patches.py',
                 'tools/previous-runtime-fixture.py','tools/dsh-runtime/package.json'):
        blob(path)
    registry=read('runtime-patches.json')
    require(registry['schema']==1 and registry['dshVersion']==VERSION, 'RECIPE_PROFILE')
    expected={}
    for row in registry['active']:
        name=row['asset']; recipe=read(name)
        require(recipe['dshVersion']==VERSION and not recipe.get('previousPatches'), 'RECIPE_PROFILE')
        expected.setdefault(row.get('module',recipe['module']), []).append(name)
    require(len(expected)==46 and sum(map(len,expected.values()))==61 and ABSENT<=expected.keys(), 'RECIPE_PROFILE')
    algorithm={name:hashlib.sha256(blob('app/src/main/java/com/deepseekharness/app/util/'+name)).hexdigest()
               for name in ('ManagedPatchChain.java','ExactTextPatch.java')}
    return expected, algorithm


def bounded_bytes(path):
    with path.open('rb') as stream:
        return stream.read(LIMIT)


def unique_pairs(pairs):
    data={}
    for key,value in pairs:
        require(key not in data, 'REPORT_JSON')
        data[key]=value
    return data


def fresh_report(build):
    reports=list(build.glob('build193-java-chain-*/result.json'))
    require(reports, 'REPORT_MISSING')
    require(len(reports)==1, 'REPORT_MULTIPLE')
    path=reports[0]
    require(path.resolve()==path and path.is_file(), 'REPORT_LOCATION')
    raw=bounded_bytes(path)
    require(0<len(raw)<LIMIT, 'REPORT_SIZE')
    try:
        result=json.loads(raw,object_pairs_hook=unique_pairs)
    except (UnicodeError,json.JSONDecodeError):
        raise Reject('REPORT_JSON') from None
    require(type(result) is dict, 'REPORT_JSON')
    return path.parent,raw,result


def verify_report(build, expected, algorithm):
    folder,raw,q=fresh_report(build)
    pins={'historicalInput':'actual build212 archive','previousApkSha256':None,'previousApkUrl':None,
          'previousBuild':212,'previousGeneration':'0.2.1-rc.3','previousArchiveSha256':ARCHIVE,'currentDshVersion':VERSION,
          'exactNewApkValidation':False,'apkSha256':None,'deviceValidation':False,'output':str(folder),
          'productionAlgorithmSha256':algorithm}
    require(all(k in q and type(q[k]) is type(v) and q[k]==v for k,v in pins.items()), 'REPORT_IDENTITY')
    require(q.get('status')=='PASS' and type(q.get('exitCode')) is int and q['exitCode']==0, 'REPORT_STATUS')
    rows=q.get('modules')
    require(type(rows) is list and type(q.get('activeModuleCount')) is int
            and len(rows)==q['activeModuleCount']==len(expected), 'REPORT_COVERAGE')
    seen=set()
    for i,row in enumerate(rows):
        require(type(row) is dict and isinstance(row.get('module'),str), 'REPORT_COVERAGE')
        module=row['module']
        require(module in expected and module not in seen and row.get('recipes')==expected[module], 'REPORT_COVERAGE')
        seen.add(module)
        old=OLD_FRONTEND if module.startswith('@deepseek-ai/dsh-web-frontend/dist/assets/index-') else module
        absent=module in ABSENT
        previous=row.get('previousSha256')
        require(row.get('previousModule')==old and 'previousSha256' in row
                and (previous is None if absent else isinstance(previous,str) and HEX.fullmatch(previous))
                and all(isinstance(row.get(k),str) and HEX.fullmatch(row[k])
                        for k in ('sourceSha256','currentSha256')), 'REPORT_MODULE_IDENTITY')
        receipt=folder/str(i)/'predecessor-executed-count.txt'
        label=folder/str(i)/'name.txt'
        require(all(p.resolve()==p and p.is_file() for p in (receipt,label))
                and label.stat().st_size==len(module.encode()) and label.read_bytes()==module.encode()
                and receipt.stat().st_size==1 and receipt.read_bytes()==b'0', 'REPORT_JAVA_RECEIPT')
        counts=row.get('previousPatchCounts')
        require(type(counts) is dict and counts.keys()==set(expected[module])
                and all(type(x) is int and x==0 for x in counts.values())
                and type(row.get('predecessorPartialVariantsExecuted')) is int
                and row['predecessorPartialVariantsExecuted']==0
                and row.get('predecessorControl')==('not-applicable' if absent else 'no-signed-predecessor-patches'), 'REPORT_PREDECESSOR')
    require(q.get('predecessorExecutionReceiptsComplete') is True and q.get('predecessorNegativeControls')==[]
            and type(q.get('predecessorPartialVariants')) is int and q['predecessorPartialVariants']==0,
            'REPORT_PREDECESSOR')
    return len(rows),hashlib.sha256(raw).hexdigest()


def run(p, repo, raw):
    expected,algorithm=frozen_profile(repo)
    archive=p/'build212-runtime.bin'
    require(archive.is_file() and archive.resolve()==archive and archive.stat().st_size==ARCHIVE_SIZE
            and digest(archive)==ARCHIVE,'ARCHIVE_PIN')
    require(all(k not in os.environ for k in ('DSHA_PREVIOUS_RUNTIME_APK','DSHA_PREVIOUS_RUNTIME_ARCHIVE')), 'INPUT_OVERRIDE')
    build=repo/'app/build'
    require(build.is_dir() and build.resolve()==build and not list(build.glob('build193-java-chain-*')), 'REPORT_NOT_FRESH')
    log_path=p/'history.log'
    with log_path.open('xb') as log:
        r=subprocess.run([sys.executable,'-sB','tools/test-build193-patch-chain.py','--jdk',os.environ['JAVA_HOME'],
                          '--old-archive',archive], cwd=repo, env=dict(os.environ,DSHA_TEST_RUNTIME=raw),
                         stdout=log,stderr=subprocess.STDOUT,timeout=220)
    print(f'B368_HISTORY_TEST_EXIT={r.returncode}',flush=True)
    body=bounded_bytes(log_path)
    require(len(body)<LIMIT,'LOG_SIZE')
    print(f'B368_HISTORY_LOG_SHA256={hashlib.sha256(body).hexdigest()}',flush=True)
    print('B368_HISTORY_NO_APK=true',flush=True)
    if r.returncode:
        for reason in ('OLD_212_ARCHIVE_IDENTITY','UNEXPECTED_BUILD212_MODULE_ABSENCE','BUILD212_ABSENCE_SET_MISMATCH',
                       'PINNED_212_MODULE_IDENTITY','UNKNOWN_OFFICIAL_SOURCE','RECIPE_PACKAGE_INTEGRITY',
                       'JAVA_COMPILE_FAILED','MISSING_JAVA_PREDECESSOR_RECEIPT','ALL_CURRENT_ACTIVE_MODULES_REQUIRED',
                       'PATCH_ANCHOR','RAW_RUNTIME_LOCK_IDENTITY','RAW_RUNTIME_GENERATION'):
            if re.search(rb'\b'+reason.encode()+rb'\b',body):
                print('B368_HISTORY_REASON='+reason,flush=True)
        return 1
    require(digest(archive)==ARCHIVE,'ARCHIVE_CHANGED')
    count,report_sha=verify_report(build,expected,algorithm)
    print(f'B368_HISTORY_RESULT={count}:0:{report_sha}',flush=True)
    return 0


def main(p, repo, raw):
    require(__debug__, 'ASSERTIONS_DISABLED')
    try:
        return run(p,repo,raw)
    except Reject as failure:
        print('B368_HISTORY_REASON='+str(failure),flush=True)
    except subprocess.TimeoutExpired:
        print('B368_HISTORY_REASON=PROCESS_TIMEOUT',flush=True)
    except (OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError):
        print('B368_HISTORY_REASON=LOCAL_EXECUTION_OR_INPUT',flush=True)
    return 1


if __name__=='__main__':
    require(len(sys.argv)==4, 'USAGE')
    sys.exit(main(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3]))
