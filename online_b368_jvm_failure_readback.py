"""Summarize a failed full JVM invocation without publishing its private reports."""
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree as ET


UI_PREFIX = 'com.deepseekharness.app.ui.'
UI_CLASSES = {'DeviceGrantsLayoutTest': 15, 'DeviceGrantsScreenModeTest': 7,
              'DeviceGrantsSensitiveScreenTest': 3, 'GrantsAccordionTest': 3}
UI_CASE = re.compile(r'[A-Za-z0-9_$]{1,90}')
GROUP_PACKAGES = dict(core='CORE',saf='SAF',transfer='TRANSFER',ui='UI',runtime='RUNTIME',backup='BACKUP',screen='SCREEN')
THROWS_SITES = {
    'sameLengthCorruptReadbackCannotCommitAndLeavesExactPendingRow': (135, 'java.io.IOException'),
    'rejectedVisibilityUpdateKeepsPendingBytesWithoutCompletion': (161, 'java.io.IOException'),
    'failedCompleteJournalPreservesAlreadyVisibleVerifiedDestination': (173, 'java.io.IOException'),
    'cancellationAfterReadbackBeforeGateCannotMakeDestinationVisible': (186, 'java.io.InterruptedIOException'),
}

TRANSFER_CLASSES = {
    'com.deepseekharness.app.transfer.DownloadServiceBehaviorTest',
    'com.deepseekharness.app.transfer.TransferPublisherBehaviorTest',
}
TRANSFER_FRAMES = {'DownloadServiceBehaviorTest.java', 'TransferPublisherBehaviorTest.java',
                   'TransferBehaviorTestSupport.java', 'TransferPublisher.kt',
                   'DownloadService.kt', 'DownloadEngine.kt', 'DocumentStreams.java',
                   'TransferFiles.kt', 'AndroidBackupFileSystem.java', 'BackupFileSystem.java'}
EXCEPTION_TYPES = {
    'java.lang.AssertionError': 'ASSERTION', 'org.junit.ComparisonFailure': 'COMPARISON',
    'java.lang.NullPointerException': 'NULL', 'java.lang.IllegalStateException': 'STATE',
    'java.lang.IllegalArgumentException': 'ARGUMENT', 'java.io.IOException': 'IO',
    'java.io.InterruptedIOException': 'INTERRUPTED_IO', 'java.io.FileNotFoundException': 'MISSING_FILE',
    'java.lang.SecurityException': 'SECURITY', 'java.lang.reflect.InvocationTargetException': 'REFLECTION',
    'java.lang.NoSuchFieldException': 'MISSING_FIELD', 'java.lang.NoSuchMethodException': 'MISSING_METHOD',
    'org.junit.runners.model.TestTimedOutException': 'TIMEOUT', 'java.util.concurrent.TimeoutException': 'TIMEOUT',
    'android.system.ErrnoException': 'ERRNO', 'java.lang.UnsupportedOperationException': 'UNSUPPORTED',
    'java.lang.ExceptionInInitializerError': 'INITIALIZER', 'java.lang.NoClassDefFoundError': 'NO_CLASS',
    'java.lang.ClassCastException': 'CAST', 'java.lang.LinkageError': 'LINKAGE',
    'java.lang.UnsatisfiedLinkError': 'NATIVE_LINK', 'java.lang.NoSuchMethodError': 'MISSING_METHOD',
}
CAUSE = re.compile(r'(?m)^\s*Caused by: ([A-Za-z0-9_.$]+)(?=[:\r\n]|$)')
FRAME = re.compile(r'(?m)^\s*at com\.deepseekharness\.app\.[\w.$]+\(([A-Za-z0-9_]+\.(?:java|kt)):([1-9][0-9]{0,4})\)')


def transfer_cause(failure):
    text = failure.text or ''
    causes = list(CAUSE.finditer(text))
    if not causes:
        return 'NONE', '-', 0
    cause = causes[-1]
    # Match only a named cause and its own project frame, never exception messages or paths.
    file, line = next(((f, int(n)) for f, n in FRAME.findall(text[cause.end():])
                       if f in TRANSFER_FRAMES), ('-', 0))
    return EXCEPTION_TYPES.get(cause[1], 'OTHER'), file, line


def transfer_outcome(case, failure):
    if failure is None:
        return ('SKIPPED' if case.find('skipped') is not None else 'PASS', 'NONE', '-', 0)
    frames = FRAME.findall(CAUSE.split(failure.text or '', maxsplit=1)[0])
    file, line = next(((f, int(n)) for f, n in frames if f in TRANSFER_FRAMES), ('-', 0))
    return 'FAIL', EXCEPTION_TYPES.get(failure.get('type'), 'OTHER'), file, line


def assertion_result(key, failure):
    if not key[0].endswith('.TransferPublisherBehaviorTest') or key[1] not in THROWS_SITES:
        return None
    line, expected = THROWS_SITES[key[1]]
    text = failure.text or ''
    top = CAUSE.split(text, maxsplit=1)[0]
    stack = [s.strip() for s in top.splitlines() if s.strip().startswith('at ')]
    junit = r'at org\.junit\.Assert\.assertThrows\(Assert\.java:[1-9][0-9]{0,4}\)'
    site = f'at {key[0]}.{key[1]}(TransferPublisherBehaviorTest.java:{line})'
    if (failure.get('type') != 'java.lang.AssertionError' or len(stack)<2
            or not re.fullmatch(junit,stack[0])
            or next((s for s in stack if not re.fullmatch(junit,s)),None)!=site):
        return 'UNKNOWN'
    message = failure.get('message', '').removeprefix('java.lang.AssertionError: ')
    if message == f'expected {expected} to be thrown, but nothing was thrown':
        return 'NOT_THROWN'
    if re.fullmatch(r'unexpected exception type thrown; expected:<'+re.escape(expected)+
                    r'(?:@[0-9a-f]{1,8})?> but was:<[A-Za-z0-9_.$]{1,200}(?:@[0-9a-f]{1,8})?>',message):
        return 'WRONG_TYPE'
    return 'UNKNOWN'


def ui_rows(allowed_methods, results):
    names = {(cls, method) for cls, method in allowed_methods
             if cls.startswith(UI_PREFIX) and cls.removeprefix(UI_PREFIX) in UI_CLASSES and UI_CASE.fullmatch(method)}
    assert {s:sum(cls==UI_PREFIX+s for cls,_ in names) for s in UI_CLASSES}==UI_CLASSES
    for cls, method in sorted(names):
        items = results.get((cls, method), [])
        if not items:
            yield f'B368_JVM_UI_CASE={cls}:{method}:NOT_REPORTED:NONE:-:0:0'
            continue
        for (status, code, file, line), n in sorted(Counter(items).items()):
            yield f'B368_JVM_UI_CASE={cls}:{method}:{status}:{code}:{file}:{line}:{n}'


def summarize(p):
    repo=p/'receiver'
    reports=repo/'app/build/test-results/testStandardDebugUnitTest'
    plan=json.loads((p/'unit-plan.json').read_bytes())
    # Derive the only publishable class names from the frozen source plan.
    assert plan['kind']=='dsha-unit-plan' and plan['mode']=='full'
    allowed={cls for row in plan['sources'] for cls in row['classes']}
    methods={(t['classname'],t['method']) for row in plan['sources'] for t in row['tests']}
    assert allowed and methods
    assert reports.resolve()==reports
    digest=hashlib.sha256(); counts=dict(files=0,cases=0,failed=0,skipped=0,unreadable=0)
    failing={}; named={}; grouped={}; declared_class_failures=declared_method_failures=0
    fixture_cases=(('com.deepseekharness.app.runtime.RuntimeToolsRegistryAndroidTest', 'completeProductionChainAppliesAllSpecializedStagesAndIsRepeatable'), ('com.deepseekharness.app.runtime.RuntimeToolsRegistryAndroidTest', 'previousRuntimeGenerationCannotReceiveCurrentOverlayInPlace'), ('com.deepseekharness.app.runtime.RuntimeToolsRegistryAndroidTest', 'lanRetirementRejectsModuleDriftAndPreservesOriginalBytes'), ('com.deepseekharness.app.runtime.RuntimeToolsRegistryAndroidTest', 'lanHostMirrorContractSupportsRc5AndRc1FamilyOnly'), ('com.deepseekharness.app.runtime.RuntimeToolsRegistryAndroidTest', 'lanRetirementRejectsUnknownVersionAndContractDrift'), ('com.deepseekharness.app.runtime.RuntimeToolsRegistryAndroidTest', 'oldLanExactReplacementAndIdempotenceRemainStrict'), ('com.deepseekharness.app.util.ManagedPatchRegistryIntegrationTest', 'everyActiveModuleRepairsAsAWholeAndRetiredUiNeverRuns'))
    assert set(fixture_cases)<=methods
    fixture_results={}
    transfer_cases=sorted(key for key in methods if key[0] in TRANSFER_CLASSES)
    assert len(transfer_cases)==12
    transfer_results={}
    transfer_causes={}
    ui_results={}
    ui_files={n+'.java' for n in UI_CLASSES}|{'DeviceGrantsFragment.java','ScreenOperationFragment.java','DeviceChannelsFragment.java'}
    paths=sorted(reports.glob('TEST-*.xml')) if reports.is_dir() else []
    assert len(paths)<=4096
    for file in paths:
        counts['files']+=1
        assert file.resolve()==file and file.is_file() and file.stat().st_size<=16*2**20
        raw=file.read_bytes(); digest.update(hashlib.sha256(raw).digest())
        try:
            assert not re.search(rb'<!DOCTYPE|<!ENTITY',raw,re.I)
            root=ET.fromstring(raw)
        except (ET.ParseError,AssertionError):
            counts['unreadable']+=1
            continue
        for case in root.iter('testcase'):
            counts['cases']+=1
            result=case.find('failure')
            if result is None:result=case.find('error')
            key=case.get('classname',''),case.get('name','')
            if key in methods and key[0].startswith(UI_PREFIX) and key[0].removeprefix(UI_PREFIX) in UI_CLASSES:
                if result is None:
                    status = 'SKIPPED' if case.find('skipped') is not None else 'PASS'
                    value = status, 'NONE', '-', 0
                else:
                    top = CAUSE.split(result.text or '', maxsplit=1)[0]
                    file,line = next(((f,int(n)) for f,n in FRAME.findall(top) if f in ui_files), ('-',0))
                    value = 'FAIL', EXCEPTION_TYPES.get(result.get('type'), 'OTHER'), file, line
                ui_results.setdefault(key, []).append(value)
            if key in transfer_cases:
                assert key not in transfer_results
                transfer_results[key]=transfer_outcome(case,result)
                if result is not None:
                    transfer_causes[key]=transfer_cause(result)
                    classified=assertion_result(key,result)
                    if classified is not None:
                        print(f'B368_JVM_ASSERT_THROWS={key[0]}:{key[1]}:{classified}')
            if key in fixture_cases:
                assert key not in fixture_results
                fixture_results[key]='FAIL' if result is not None else 'SKIPPED' if case.find('skipped') is not None else 'PASS'
            if result is not None:
                counts['failed']+=1
                cls=case.get('classname','')
                kind=result.get('type','')
                category=('TIMEOUT' if 'Timeout' in kind else 'ASSERTION' if 'Assertion' in kind
                          else 'INITIALIZATION' if case.get('name')=='initializationError' else 'OTHER')
                bound = cls in allowed and re.fullmatch(r'[A-Za-z0-9_.$]{1,140}',cls) is not None
                group = 'UNBOUND' if not bound else next((label for segment,label in GROUP_PACKAGES.items()
                          if cls.startswith(f'com.deepseekharness.app.{segment}.')), 'OTHER_PLANNED')
                grouped[group,category]=grouped.get((group,category),0)+1
                if bound:
                    declared_class_failures+=1
                    failing[cls,category]=failing.get((cls,category),0)+1
                    method=case.get('name','')
                    if (cls,method) in methods and re.fullmatch(r'[A-Za-z0-9_$]{1,90}',method):
                        declared_method_failures+=1
                        key=(cls,method,category)
                        named[key]=named.get(key,0)+1
            elif case.find('skipped') is not None:counts['skipped']+=1
    for cls,method in fixture_cases:
        print(f'B368_JVM_FIXTURE_CASE={cls}:{method}:{fixture_results.get((cls,method),"NOT_REPORTED")}')
    for cls,method in transfer_cases:
        status, kind, file, line = transfer_results.get((cls,method), ('NOT_REPORTED','NONE','-',0))
        print(f'B368_JVM_TRANSFER_CASE={cls}:{method}:{status}:{kind}:{file}:{line}')
        if (cls,method) in transfer_causes:
            inner, inner_file, inner_line = transfer_causes[cls,method]
            print(f'B368_JVM_TRANSFER_CAUSE={cls}:{method}:{inner}:{inner_file}:{inner_line}')
    for row in ui_rows(methods, ui_results):
        print(row)
    assert sum(grouped.values())==counts['failed']
    print('B368_JVM_FAILURE_GROUP_VERSION=1')
    for (group, category), number in sorted(grouped.items()):
        print(f'B368_JVM_FAILURE_GROUP={group}:{category}:{number}')
    print('B368_JVM_XML_COUNTS='+':'.join(str(n) for n in counts.values()))
    print('B368_JVM_XML_CONTENT_SHA256='+digest.hexdigest())
    # b368 census-all: same redaction, rows stay frozen-plan names only; the display
    # cap is raised from 16 to the counted failure total so no bound row is hidden.
    class_rows=sorted(failing.items())
    method_rows=sorted(named.items())
    assert len(class_rows)<=counts['failed']<=181 and len(method_rows)<=181
    for (cls,category),count in class_rows:
        print(f'B368_JVM_FAILED_CLASS={cls}:{category}:{count}')
    for (cls,method,category),_ in method_rows:
        print(f'B368_JVM_FAILED_METHOD={cls}:{method}:{category}')
    for label,rows,total,declared in (
        ('CLASS',class_rows,len(failing),declared_class_failures),
        ('METHOD',method_rows,len(named),declared_method_failures),
    ):
        shown=sum(count for _,count in rows)
        # Row counts deduplicate identifiers; record counts retain testcase multiplicity.
        print(f'B368_JVM_{label}_CENSUS={len(rows)}:{total}:{shown}:{declared-shown}:{counts["failed"]-declared}')
    state=p/'unit-state/tasks'
    names=[f.name for f in state.iterdir()] if state.is_dir() else []
    print(f'B368_JVM_HOOK_RECORDS={sum(n.endswith(".start.json") for n in names)}:{sum(n.endswith(".end.json") for n in names)}')
    log=p/'compile.log'; assert log.stat().st_size<=32*2**20
    text=log.read_text(encoding='utf8',errors='replace')
    for label,pattern in {
        'TEST_ASSERTIONS_REPORTED':r'There were failing tests|\d+ tests? completed, \d+ failed',
        'WORKER_ABNORMAL_EXIT':r"Gradle Test Executor [0-9]+'.*non-zero exit|Could not complete execution for Gradle Test Executor|Test worker process.*exited",
        'TEST_TIMEOUT_EXCEPTION':r'(?:TestTimedOutException|java\.util\.concurrent\.TimeoutException)',
        'CONTRACT_REFUSED':r'(?m)^\s*(?:DSHA_[A-Z_]+|UNIT_CONTRACT_[A-Z_]+|UNIT_TEST_CONTRACT_FAILED)(?=[:\r\n]|$)',
        'OFFLINE_CACHE_MISS':r'available for offline mode',
    }.items():
        if re.search(pattern,text,re.I):print('B368_JVM_TASK_DIAG='+label)
    contract=ast.parse((repo/'tools/unit_test_contract.py').read_bytes())
    codes={n.args[0].value for n in ast.walk(contract) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)
           and n.func.id=='fail' and n.args and isinstance(n.args[0],ast.Constant) and isinstance(n.args[0].value,str)
           and re.fullmatch(r'[A-Z][A-Z_]{2,64}',n.args[0].value)}
    observed=set(re.findall(r'(?m)^\s*(?:> )?([A-Z][A-Z_]{2,64})(?=[:\r\n]|$)',text))
    for code in sorted(codes & observed)[:12]:print('B368_JVM_HOOK_CODE='+code)


if __name__=='__main__':
    assert __debug__ and len(sys.argv)==2
    summarize(Path(sys.argv[1]))
